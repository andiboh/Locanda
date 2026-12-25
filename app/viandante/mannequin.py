"""The pictures that help Gemini with a pose: a character sheet and a mannequin.

Google itself suggests a picture of the wanted position for difficult poses.
Ours are drawn here from a few points, so they cost nothing and can be corrected
by moving a number.
"""

import io

from PIL import Image, ImageDraw

SIDE = 1024
PAPER, FAR, NEAR = (243, 241, 236), (176, 178, 184), (112, 115, 124)

# Every mannequin faces right. Points on a square of 100: head, neck, hips, then for
# each limb the joint in the middle and the end. "near" is the side towards us.
POSES = {
    "attacco": {"head": (64, 34), "neck": (58, 42), "hips": (42, 60),
                "near_arm": ((70, 45), (86, 42)), "far_arm": ((44, 40), (30, 34)),
                "near_leg": ((62, 68), (64, 90)), "far_leg": ((26, 74), (10, 90))},
    "magia": {"head": (50, 20), "neck": (48, 30), "hips": (48, 54),
              "near_arm": ((36, 42), (24, 52)), "far_arm": ((62, 24), (74, 12)),
              "near_leg": ((36, 70), (28, 90)), "far_leg": ((60, 70), (68, 90))},
    "difesa": {"head": (52, 42), "neck": (48, 50), "hips": (38, 66),
               "near_arm": ((58, 60), (68, 44)), "far_arm": ((60, 52), (66, 34)),
               "near_leg": ((52, 74), (44, 90)), "far_leg": ((62, 72), (66, 90))},
    "colpito": {"head": (28, 28), "neck": (35, 36), "hips": (52, 56),
                "near_arm": ((24, 48), (12, 42)), "far_arm": ((48, 26), (62, 18)),
                "near_leg": ((50, 74), (42, 90)), "far_leg": ((68, 62), (82, 72))},
    "a-terra": {"head": (76, 82), "neck": (67, 82), "hips": (42, 84),
                "near_arm": ((70, 89), (84, 90)), "far_arm": ((60, 90), (54, 91)),
                "near_leg": ((28, 78), (16, 88)), "far_leg": ((26, 88), (10, 90))},
    "vittoria": {"head": (48, 27), "neck": (47, 36), "hips": (46, 58),
                 "near_arm": ((34, 28), (28, 13)), "far_arm": ((62, 40), (76, 32)),
                 "near_leg": ((44, 74), (42, 90)), "far_leg": ((60, 70), (66, 88))},
}


def _png(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def guide(pose: str) -> bytes:
    """The grey mannequin of a pose."""
    points = POSES[pose]
    image = Image.new("RGB", (SIDE, SIDE), PAPER)
    draw = ImageDraw.Draw(image)

    def at(point):
        return tuple(round(p * SIDE / 100) for p in point)

    def limb(line, width, colour):
        line = [at(p) for p in line]
        draw.line(line, fill=colour, width=width, joint="curve")
        for x, y in line:
            draw.ellipse((x - width // 2, y - width // 2, x + width // 2, y + width // 2), fill=colour)

    neck, hips = points["neck"], points["hips"]
    limb((neck, *points["far_arm"]), 44, FAR)
    limb((hips, *points["far_leg"]), 58, FAR)
    limb((neck, hips), 118, (142, 145, 153))
    limb((hips, *points["near_leg"]), 62, NEAR)
    limb((neck, *points["near_arm"]), 48, NEAR)
    x, y = at(points["head"])
    draw.ellipse((x - 62, y - 70, x + 62, y + 70), fill=(142, 145, 153))
    # A nose, or one could not tell which way it looks.
    draw.polygon(((x + 54, y - 18), (x + 84, y + 6), (x + 54, y + 22)), fill=(142, 145, 153))
    return _png(image)


def sheet(ready: bytes) -> bytes:
    """The chosen figure as a character sheet: whole on the left, its upper half larger on the right."""
    figure = Image.open(io.BytesIO(ready)).convert("RGBA")
    image = Image.new("RGB", (1536, 1024), PAPER)
    for part, left, width in ((figure, 40, 660), (figure.crop((0, 0, figure.width, round(figure.height * 0.45))), 760, 736)):
        scale = min(width / part.width, 944 / part.height)
        part = part.resize((max(1, round(part.width * scale)), max(1, round(part.height * scale))), Image.LANCZOS)
        image.paste(part, (left + (width - part.width) // 2, (1024 - part.height) // 2), part)
    return _png(image)
