"""From a painting on a flat colour to a transparent picture.

Image models do not paint transparency, but they do paint a flat colour. Here
that colour is taken away: fully where the background is, and in part on the
outline, where the brush mixed the two. On the outline the background is also
taken out of the colour itself, or every figure would have a pink border.
"""

import io
from dataclasses import dataclass, field

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageMath, ImageStat

from app.viandante.bridge import FactoryError

# Every figure is measured on a canvas of this size, whatever Google or an upload
# gives back: so the poses of one figure keep the same scale.
FIGURE_CANVAS = 1024
# Phones show a nearly square piece of a place, on screens with three points per pixel.
PLACE_SIZE = (2134, 1200)
# How heavy a file may be: a game opened on a phone loads many of them.
FIGURE_BYTES, LAYER_BYTES = 150_000, 200_000


@dataclass
class Cut:
    webp: bytes
    width: int
    height: int
    anchor: float = 0.5   # where the feet are, from the left (0) to the right (1)
    warnings: list[str] = field(default_factory=list)


def _open(data: bytes) -> Image.Image:
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise FactoryError("L'immagine non si legge.") from error
    return image


def _webp(image: Image.Image, limit: int) -> bytes:
    """The best quality that stays below the limit, or the lowest one that still looks good."""
    for quality in (88, 80, 72, 62):
        out = io.BytesIO()
        image.save(out, "WEBP", quality=quality, method=4)
        if out.tell() <= limit:
            break
    return out.getvalue()


def _keyness(image: Image.Image, key: str) -> Image.Image:
    """How much of the background colour each point has."""
    red, green, blue = image.split()
    if key == "green":
        return ImageChops.subtract(green, ImageChops.lighter(red, blue))
    return ImageChops.subtract(ImageChops.darker(red, blue), green)


def _above(image: Image.Image, limit: float) -> Image.Image:
    return image.point(lambda v: 255 if v > limit else 0)


def _share(mask: Image.Image) -> float:
    return mask.histogram()[255] / (mask.width * mask.height)


def _border(mask: Image.Image) -> float:
    """How much of the border of the picture is background."""
    w, h = mask.size
    sides = [mask.crop(box) for box in ((0, 0, w, 2), (0, h - 2, w, h), (0, 0, 2, h), (w - 2, 0, w, h))]
    return sum(s.histogram()[255] for s in sides) / sum(s.width * s.height for s in sides)


def _remove_key(image: Image.Image, key: str) -> Image.Image | None:
    """The picture without its flat colour, or None if that colour is not there."""
    amount = _keyness(image, key)
    # Models never paint exactly the colour asked for: the strongest points say which one they used.
    histogram, seen, level = amount.histogram(), 0, 0
    for value in range(255, 0, -1):
        seen += histogram[value]
        if seen >= image.width * image.height * 0.02:
            level = value
            break
    if level < 110:
        return None
    background = _above(amount, level * 0.7)
    colour = ImageStat.Stat(image, background).mean
    near = background.filter(ImageFilter.MaxFilter(2 * max(2, max(image.size) // 250) + 1))
    # Next to the background every trace of it is a mix, to undo. Farther in, a faint trace may
    # be the subject's own colour and stays; a strong one is a soft brush stroke, mist or a glow.
    opacity = amount.point(lambda v: max(0, min(255, round(255 * (1 - v / (level * 0.94))))))
    mixed = ImageChops.lighter(near, amount.point(lambda v: max(0, min(255, round(255 * (v / level - 0.12) / 0.13)))))
    alpha = Image.composite(opacity, Image.new("L", image.size, 255), mixed)
    alpha = alpha.point(lambda v: 0 if v < 14 else v)
    channels = []
    for channel, behind in zip(image.split(), colour):
        clean = ImageMath.lambda_eval(
            lambda a: a["convert"](a["min"](a["max"]((a["c"] * 255 - (255 - a["o"]) * round(behind)) / a["max"](a["o"], 1),
                                                    0), 255), "L"),
            c=channel.convert("I"), o=alpha.convert("I"))
        channels.append(clean)
    # What is left of the background colour on the outline (next to an opposite colour the
    # mix is not exact) comes off too: the subject never has that colour, see rules.key_colour.
    left = ImageChops.multiply(_keyness(Image.merge("RGB", channels), key), mixed)
    for i in ((1,) if key == "green" else (0, 2)):
        channels[i] = ImageChops.subtract(channels[i], left)
    return Image.merge("RGBA", (*channels, alpha))


def _remove_plain(image: Image.Image) -> Image.Image | None:
    """For a picture made elsewhere, on white or any plain colour: only what
    touches the border goes away, because the same colour may be in the figure."""
    small = image.resize((max(1, image.width // 4), max(1, image.height // 4)))
    corners = [small.getpixel(p) for p in ((1, 1), (small.width - 2, 1), (1, small.height - 2),
                                           (small.width - 2, small.height - 2))]
    if max(max(c[i] for c in corners) - min(c[i] for c in corners) for i in range(3)) > 24:
        return None
    plain = tuple(sorted(c[i] for c in corners)[1] for i in range(3))
    mark = (1, 254, 3)
    for at in ((0, 0), (small.width - 1, 0), (0, small.height - 1), (small.width - 1, small.height - 1)):
        if small.getpixel(at) != mark:
            ImageDraw.floodfill(small, at, mark, thresh=60)
    red, green, blue = small.split()
    flooded = ImageChops.darker(ImageChops.darker(red.point(lambda v: 255 * (v == 1)), green.point(lambda v: 255 * (v == 254))),
                                blue.point(lambda v: 255 * (v == 3)))
    near = flooded.resize(image.size, Image.Resampling.NEAREST).filter(ImageFilter.MaxFilter(9))
    parts = ImageChops.difference(image, Image.new("RGB", image.size, plain)).split()
    distance = ImageChops.lighter(ImageChops.lighter(parts[0], parts[1]), parts[2])
    opacity = distance.point(lambda v: max(0, min(255, (v - 10) * 6)))
    return Image.merge("RGBA", (*image.split(), Image.composite(opacity, Image.new("L", image.size, 255), near)))


def _transparent(image: Image.Image, key: str) -> Image.Image:
    if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
        ready = image.convert("RGBA")
        if ready.getchannel("A").getextrema()[0] < 128:
            return ready
    flat = image.convert("RGB")
    # The colour asked for, then the other one, for a picture that came from outside.
    for colour in (key, "green" if key == "magenta" else "magenta"):
        done = _remove_key(flat, colour)
        if done is not None:
            return done
    done = _remove_plain(flat)
    if done is None:
        raise FactoryError("Lo sfondo non è di un colore solo: non si riesce a ritagliare. Rifalla, o correggila "
                           "chiedendo uno sfondo uniforme.")
    return done


def figure(data: bytes, key: str) -> Cut:
    """A character or an enemy: transparent, cropped to the figure, feet on the lower edge."""
    image = _open(data)
    if max(image.size) != FIGURE_CANVAS:
        factor = FIGURE_CANVAS / max(image.size)
        whole = image if image.mode in ("RGB", "RGBA") else image.convert("RGBA")
        image = whole.resize((max(1, round(image.width * factor)), max(1, round(image.height * factor))),
                             Image.Resampling.LANCZOS)
    done = _transparent(image, key)
    solid = _above(done.getchannel("A"), 40)
    box = solid.getbbox()
    if box is None or _share(solid) < 0.01:
        raise FactoryError("Nell'immagine non si trova nessuna figura.")
    warnings = []
    if 1 - _border(solid) < 0.985:
        warnings.append("La figura tocca il bordo: forse un pezzo è rimasto fuori.")
    if _share(solid) > 0.8:
        warnings.append("Lo sfondo forse non è stato tolto bene: guardala da vicino.")
    done, solid = done.crop(box), solid.crop(box)
    # The feet: the middle of what touches the ground.
    ground = solid.crop((0, max(0, solid.height - max(2, solid.height // 16)), solid.width, solid.height))
    feet = ground.getbbox()
    anchor = (feet[0] + feet[2]) / 2 / solid.width if feet else 0.5
    return Cut(_webp(done, FIGURE_BYTES), done.width, done.height, round(anchor, 3), warnings)


def layer(data: bytes, key: str, cut: bool) -> Cut:
    """A layer of a place: always the whole picture, so the layers stay aligned."""
    image = _open(data)
    ratio = image.width / image.height
    warnings = [] if 1.6 < ratio < 1.95 else ["Non è larga come le altre (16:9): i lati verranno tagliati."]
    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGBA")
    # 16:9 to the point, from the middle: Google's own sizes are only close to it.
    height = min(image.height, round(image.width * 9 / 16))
    width = min(image.width, round(height * 16 / 9))
    left, top = (image.width - width) // 2, (image.height - height) // 2
    image = image.crop((left, top, left + width, top + height))
    if width > PLACE_SIZE[0]:
        image = image.resize(PLACE_SIZE, Image.Resampling.LANCZOS)
    done = _transparent(image, key) if cut else image.convert("RGB")
    covered = _share(_above(done.getchannel("A"), 40)) if cut else 0.5
    if covered > 0.9:
        warnings.append("Questo strato copre quasi tutto: quelli dietro non si vedrebbero.")
    elif covered < 0.01:
        warnings.append("Questo strato è quasi vuoto.")
    return Cut(_webp(done, LAYER_BYTES), done.width, done.height, warnings=warnings)
