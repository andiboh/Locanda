"""The pixel laboratory: pixel art portraits for a video game (Godot), apart from the Locanda.

An image model does not draw real pixels: it paints a large picture that looks
like pixel art, with uneven squares and hundreds of shades. So the work is in
two steps:

1. Gemini paints the character on a flat magenta background. The large original
   is always kept, because it can be reduced again to another size for free.
2. reduce() makes the real pixel art: 64x64, at most 24 colours without
   dithering, and pixels either fully opaque or fully transparent.

A character begins with neutral faces; one of them is chosen as the base. The
other expressions are drawn from the original of the base, and use its palette.
Every version remembers the base it came from, so choosing another base later
does not change the colours of the expressions already made.

Files, outside Git: campagne/_pixel/<character>/character.json and
campagne/_pixel/<character>/originals/<version>.<png|jpg|webp>.
"""

import asyncio
import base64
import io
import json
import logging
import time
from collections import Counter
from functools import lru_cache
from pathlib import Path

from app import campagne, portraits
from app.portraits import PortraitError

log = logging.getLogger("locanda.pixel")

DEFAULT_SIZE = 64
SIZES = (64, 96, 128)
COLOURS = 24
MAX_VARIANTS = 4

NEUTRAL = "neutra"
# What the player chooses -> what Gemini is asked for.
EXPRESSIONS = {
    NEUTRAL: "neutral and calm, mouth closed",
    "sorpresa": "surprised: eyebrows raised, eyes wide, mouth slightly open",
    "triste": "sad: inner eyebrows raised, eyes lowered, mouth turned down",
    "decisa": "determined: eyebrows lowered, a firm steady look, mouth tight",
}

STYLE = (
    "A bust portrait for the dialogue box of a 1990s 16-bit JRPG, drawn as authentic pixel art: a sprite "
    "on a coarse 64 by 64 grid, enlarged so that every pixel is one big square block of a single flat colour."
)
RULES = (
    "Fixed rules, more important than anything above: "
    "1. The background is pure flat magenta #FF00FF, perfectly uniform from edge to edge: no scenery, no "
    "gradient, no glow, no shadow behind the character. Never use magenta or pink on the character. "
    "2. Square image, the same framing for every character: head and shoulders, three-quarter view, head "
    "centred, a small space above the hair, the shoulders cut by the bottom edge. "
    "3. A limited palette of at most 24 colours, crisp dark outlines, hard-edged shading in two or three "
    "steps, no anti-aliasing, no dithering, no gradients, no blur. "
    "4. The eyes and the mouth are large and simple enough to be read at 64 by 64 pixels. "
    "5. No text, no letters, no signature, no frame, no border, no visible grid lines."
)


def prompt(description: str, expression: str) -> str:
    return f"{STYLE}\nThe character: {description}\nExpression: {EXPRESSIONS[expression]}.\n{RULES}"


def expression_prompt(expression: str) -> str:
    return (f"{STYLE}\nThe attached image is the base portrait of this character. Draw exactly the same portrait: "
            "same person, hair, clothes, colours, pose, framing and position in the image. Change only the "
            f"eyebrows, the eyes and the mouth. New expression: {EXPRESSIONS[expression]}.\n{RULES}")


# Files ----------------------------------------------------------------------

def root() -> Path:
    # The underscore keeps it apart: no campaign folder ever starts with one.
    return campagne.cartella_campagne() / "_pixel"


def folder(key: str) -> Path:
    """Only keys that are already safe names: no paths from outside."""
    if not key or portraits.slug(key) != key:
        raise PortraitError("Personaggio non trovato.")
    return root() / key


def read(key: str) -> dict:
    try:
        return json.loads((folder(key) / "character.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"name": key, "description": "", "base": None, "versions": {}}


def write(key: str, character: dict) -> None:
    where = folder(key)
    where.mkdir(parents=True, exist_ok=True)
    # Written aside and then swapped in: an interruption never leaves half a file.
    temporary = where / "character.json.tmp"
    temporary.write_text(json.dumps(character, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(where / "character.json")


def characters() -> list[dict]:
    if not root().is_dir():
        return []
    return [{"key": f.parent.name, **read(f.parent.name)} for f in sorted(root().glob("*/character.json"))]


def original(key: str, version: str) -> Path | None:
    try:
        where = folder(key) / "originals"
    except PortraitError:
        return None
    if not version.isdigit():
        return None
    return next(iter(where.glob(f"{version}.*")), None)


def original_or_error(key: str, version: str) -> Path:
    found = original(key, version)
    if found is None:
        raise PortraitError("Versione non trovata.")
    return found


# Making the images ------------------------------------------------------------

async def generate(name: str, description: str, expression: str, count: int) -> tuple[str, list[str], list[str]]:
    """Asks Gemini for some variants, all at once. Returns the key of the
    character, the versions made and the errors: if one variant fails, the
    others (already paid for) are kept."""
    if not portraits.api_key():
        raise PortraitError("Manca la chiave di Google: aggiungi GEMINI_API_KEY nel file .env.")
    pillow()  # before spending anything
    if expression not in EXPRESSIONS:
        raise PortraitError("Espressione sconosciuta.")
    key = portraits.slug(name)
    if not key:
        raise PortraitError("Serve un nome.")
    character = read(key)
    description = description.strip()[:portraits.DESCRIPTION_LIMIT] or character["description"]
    base = None
    if expression == NEUTRAL:
        if not description:
            raise PortraitError("Serve la descrizione del personaggio.")
        parts = [{"text": prompt(description, expression)}]
    else:
        base = character["base"]
        if base is None:
            raise PortraitError("Scegliete prima il volto base: le altre espressioni partono da quello.")
        source = original_or_error(key, base)
        mime = next(m for m, extension in portraits.EXTENSIONS.items() if extension == source.suffix)
        parts = [{"text": expression_prompt(expression)},
                 {"inline_data": {"mime_type": mime, "data": base64.b64encode(source.read_bytes()).decode()}}]

    count = max(1, min(count, MAX_VARIANTS))
    answers = await asyncio.gather(*(portraits.request_image(parts) for _ in range(count)), return_exceptions=True)
    made, errors = [], []
    # Read again: another request may have finished while Google was painting.
    character = read(key)
    if expression == NEUTRAL:
        character.update(name=name, description=description)
    originals = folder(key) / "originals"
    originals.mkdir(parents=True, exist_ok=True)
    for answer in answers:
        if isinstance(answer, PortraitError):
            errors.append(str(answer))
            continue
        if isinstance(answer, BaseException):
            log.error("Variante non creata", exc_info=answer)
            errors.append("Una variante non è riuscita: i dettagli sono nella finestra del server.")
            continue
        image, mime = answer
        version = str(time.time_ns() // 1_000_000)
        while version in character["versions"]:
            version = str(int(version) + 1)
        (originals / f"{version}{portraits.EXTENSIONS.get(mime, '.png')}").write_bytes(image)
        character["versions"][version] = {"expression": expression, "base": base}
        made.append(version)
    if not made:
        raise PortraitError(errors[0])
    write(key, character)
    return key, made, errors


def choose_base(key: str, version: str) -> None:
    character = read(key)
    if character["versions"].get(version, {}).get("expression") != NEUTRAL:
        raise PortraitError("Il volto base deve essere un'espressione neutra.")
    palette_of(original_or_error(key, version))  # it must be usable
    character["base"] = version
    write(key, character)


def sprite_file(key: str, version: str, size: int) -> tuple[str, bytes]:
    """The PNG for Godot and its file name."""
    if size not in SIZES:
        raise PortraitError(f"Misure possibili: {', '.join(map(str, SIZES))}.")
    info = read(key)["versions"].get(version)
    if info is None:
        raise PortraitError("Versione non trovata.")
    palette = palette_of(original_or_error(key, info["base"] or version))
    image = reduce(original_or_error(key, version), palette, size)
    out = io.BytesIO()
    image.save(out, "PNG")
    return f"{key}-{info['expression']}-{size}.png", out.getvalue()


# The reduction ------------------------------------------------------------------

BACKGROUND, FRINGE = 255, 254   # marks in the map of colours, beyond the palette


def pillow():
    """Pillow is loaded only here: without it the Locanda still starts and plays."""
    try:
        import PIL.Image
    except ImportError as error:
        raise PortraitError("Manca la libreria Pillow: con l'ambiente attivo, "
                            "scrivete pip install -r requirements.txt e riavviate.") from error
    return PIL.Image


def _open(path: Path):
    """The original as a square RGB image, with two masks: where the background
    is, and where the outline is tinted by the background next to it."""
    Image = pillow()
    from PIL import ImageChops, ImageFilter

    try:
        image = Image.open(path).convert("RGB")
    except OSError as error:
        raise PortraitError("L'immagine originale non si legge.") from error
    side = min(image.size)
    left, top = (image.width - side) // 2, (image.height - side) // 2
    image = image.crop((left, top, left + side, top + side))

    # How magenta each point is: a lot of red and blue, little green.
    red, green, blue = image.split()
    magenta = ImageChops.subtract(ImageChops.darker(red, blue), green)
    # Models never paint exactly #FF00FF: the two top corners say what they used.
    patch = max(1, side // 32)
    corners = sorted(magenta.crop((0, 0, patch, patch)).tobytes()
                     + magenta.crop((side - patch, 0, side, patch)).tobytes())
    level = corners[len(corners) // 2]
    if level < 120:
        raise PortraitError("Lo sfondo di questa immagine non è magenta pieno: non si può ritagliare. Rifatela.")
    background = magenta.point(lambda v: 255 if v > level * 0.6 else 0)
    near = background.filter(ImageFilter.MaxFilter(2 * max(2, side // 170) + 1))
    tinted = magenta.point(lambda v: 255 if v > level * 0.12 else 0)
    fringe = ImageChops.subtract(ImageChops.darker(near, tinted), background)
    return image, background, fringe


@lru_cache(maxsize=32)
def palette_of(path: Path) -> tuple[tuple[int, int, int], ...]:
    """The colours of a base portrait, from the points of the character only.

    Taken from the large original, so it is the same at every size."""
    Image = pillow()
    image, background, fringe = _open(path)
    skip = zip(background.tobytes(), fringe.tobytes())
    data = image.tobytes()
    kept = b"".join(data[i * 3:i * 3 + 3] for i, (b, f) in enumerate(skip) if not b and not f)
    if len(kept) < 3 * COLOURS:
        raise PortraitError("In questa immagine non c'è nessun personaggio.")
    strip = Image.frombytes("RGB", (len(kept) // 3, 1), kept)
    reduced = strip.quantize(COLOURS, method=Image.Quantize.MEDIANCUT, kmeans=3, dither=Image.Dither.NONE)
    values = reduced.getpalette()
    used = sorted(set(reduced.tobytes()))
    return tuple(dict.fromkeys(tuple(values[i * 3:i * 3 + 3]) for i in used))


def reduce(path: Path, palette: tuple[tuple[int, int, int], ...], size: int):
    """The large painting becomes a real sprite.

    Each final pixel covers a square of the original and takes the colour that
    is most common in it. An average would invent new shades, and a single point
    could fall on the edge between two squares, which models never align well."""
    Image = pillow()
    image, background, fringe = _open(path)
    colours = Image.new("P", (1, 1))
    # The unused places repeat the first colour, or Pillow would fill them with black.
    colours.putpalette([v for c in palette + palette[:1] * (256 - len(palette)) for v in c])
    indexed = image.quantize(palette=colours, dither=Image.Dither.NONE)
    # Repeated colours can come back under any of their numbers: keep the first.
    indexed = Image.frombytes("L", image.size, indexed.tobytes()).point(
        lambda i: i if i < len(palette) else 0)
    indexed.paste(FRINGE, mask=fringe)
    indexed.paste(BACKGROUND, mask=background)

    side = image.width
    edges = [round(i * side / size) for i in range(size + 1)]
    result = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    for y in range(size):
        for x in range(size):
            cell = Counter(indexed.crop((edges[x], edges[y], edges[x + 1], edges[y + 1])).tobytes())
            total = cell.total()
            empty = cell.pop(BACKGROUND, 0)
            cell.pop(FRINGE, None)
            if cell and empty * 2 < total:
                result.putpixel((x, y), (*palette[cell.most_common(1)[0][0]], 255))
    return result
