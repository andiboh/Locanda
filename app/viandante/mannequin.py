"""The pictures that help Gemini with a pose: a character sheet and a mannequin.

Google itself suggests a picture of the wanted position for difficult poses.
Ours are drawn here from a few points, so they cost nothing and can be corrected
by moving a number.
"""

import io

from PIL import Image, ImageDraw

SIDE = 1024
PAPER, FAR, NEAR = (243, 241, 236), (176, 178, 184), (112, 115, 124)

# Every mannequin faces right (or "face"). Points on a square of 100: head, neck, hips, then for
# each limb the joint in the middle and the end. "near" is the side towards us.
POSES = {
    "attacco": {"head": (64, 34), "neck": (58, 42), "hips": (43, 60),
                "near_arm": ((68, 46), (80, 38)), "far_arm": ((45, 40), (32, 34)),
                "near_leg": ((61, 68), (63, 90)), "far_leg": ((29, 74), (16, 90))},
    "magia": {"head": (50, 20), "neck": (48, 30), "hips": (48, 54),
              "near_arm": ((36, 42), (24, 52)), "far_arm": ((62, 24), (74, 12)),
              "near_leg": ((36, 70), (28, 90)), "far_leg": ((60, 70), (68, 90))},
    "difesa": {"head": (52, 42), "neck": (48, 50), "hips": (38, 66),
               "near_arm": ((58, 60), (68, 44)), "far_arm": ((60, 52), (66, 34)),
               "near_leg": ((52, 74), (44, 90)), "far_leg": ((62, 72), (66, 90))},
    "colpito": {"head": (28, 28), "neck": (35, 36), "hips": (52, 56),
                "near_arm": ((24, 48), (12, 42)), "far_arm": ((48, 26), (62, 18)),
                "near_leg": ((50, 74), (42, 90)), "far_leg": ((68, 62), (82, 72))},
    # On the back, as someone falls who is hit from the front.
    "a-terra": {"head": (15, 83), "neck": (25, 85), "hips": (51, 86), "face": "up",
                "near_arm": ((35, 91), (46, 92)), "far_arm": ((38, 77), (45, 79)),
                "near_leg": ((66, 71), (73, 89)), "far_leg": ((70, 87), (89, 88))},
    # These two only for gestures asked in words (rules.guide_of).
    "in-ginocchio": {"head": (47, 38), "neck": (45, 48), "hips": (43, 70),
                     "near_arm": ((50, 60), (60, 65)), "far_arm": ((57, 55), (66, 60)),
                     "near_leg": ((61, 70), (62, 90)), "far_leg": ((44, 90), (25, 91))},
    "seduto": {"head": (39, 51), "neck": (36, 61), "hips": (42, 84),
               "near_arm": ((29, 73), (24, 88)), "far_arm": ((48, 72), (58, 72)),
               "near_leg": ((58, 67), (66, 90)), "far_leg": ((62, 81), (80, 90))},
    "vittoria": {"head": (48, 27), "neck": (47, 36), "hips": (46, 58),
                 "near_arm": ((34, 28), (28, 13)), "far_arm": ((62, 40), (76, 32)),
                 "near_leg": ((44, 74), (42, 90)), "far_leg": ((60, 70), (66, 88))},
}


def _png(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def guide(pose: str, background: tuple[int, int, int], size: int = 75) -> bytes:
    """The grey mannequin of a pose, on the flat colour the answer must have.

    `size` is how tall the chosen figure stands, in hundredths of the picture: the
    mannequin grows with it, as far as the picture allows, so the poses keep one scale.
    """
    pose = POSES[pose]
    xs, ys = zip(*(p for value in pose.values() if value != "up"
                   for p in (value if isinstance(value[0], tuple) else (value,))))
    left, right, top, bottom = min(xs) - 7, max(xs) + 7, min(ys) - 7, max(ys) + 3
    # As drawn, a mannequin standing would be 75 tall. It keeps its feet and its centre.
    grow = min(size / 75, 94 / (right - left), 90 / (bottom - top))
    middle = (left + right) / 2

    def placed(point):
        return 50 + (point[0] - middle) * grow, 93 + (point[1] - bottom) * grow

    points = {k: v if v == "up" else tuple(map(placed, v)) if isinstance(v[0], tuple) else placed(v) for k, v in pose.items()}
    image = Image.new("RGB", (SIDE, SIDE), background)
    draw = ImageDraw.Draw(image)

    def at(point):
        return tuple(round(p * SIDE / 100) for p in point)

    def limb(line, width, colour):
        line, width = [at(p) for p in line], round(width * grow / 2) * 2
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
    # A nose, or one could not tell which way it looks.
    head, nose = (62, 70), ((54, -18), (84, 6), (54, 22))
    if points.get("face") == "up":
        head, nose = (70, 62), ((18, -54), (-6, -84), (-22, -54))
    dx, dy = (round(d * grow) for d in head)
    draw.ellipse((x - dx, y - dy, x + dx, y + dy), fill=(142, 145, 153))
    draw.polygon([(x + a * grow, y + b * grow) for a, b in nose], fill=(142, 145, 153))
    return _png(image)


def sheet(ready: bytes, lying: bool = False) -> bytes:
    """The chosen figure as a character sheet: whole on the left, its upper half larger on the right.

    For a pose on the ground the whole figure is laid down too: a standing one would be copied.
    """
    figure = Image.open(io.BytesIO(ready)).convert("RGBA")
    whole = figure.transpose(Image.Transpose.ROTATE_90) if lying else figure
    image = Image.new("RGB", (1536, 1024), PAPER)
    for part, left, width in ((whole, 40, 660), (figure.crop((0, 0, figure.width, round(figure.height * 0.45))), 760, 736)):
        scale = min(width / part.width, 944 / part.height)
        part = part.resize((max(1, round(part.width * scale)), max(1, round(part.height * scale))), Image.LANCZOS)
        image.paste(part, (left + (width - part.width) // 2, (1024 - part.height) // 2), part)
    return _png(image)
