"""The character sheet that goes with the request of a pose.

A model given a picture and asked for "the same in another pose" retouches that
picture. The chosen figure therefore travels as a sheet, of another shape than
the answer: it says who the character is and cannot be retouched into a pose.
"""

import io

from PIL import Image

PAPER = (243, 241, 236)


def character_sheet(ready: bytes) -> bytes:
    """The whole figure on the left, its upper half larger on the right."""
    figure = Image.open(io.BytesIO(ready)).convert("RGBA")
    image = Image.new("RGB", (1536, 1024), PAPER)
    for part, left, width in ((figure, 40, 660), (figure.crop((0, 0, figure.width, round(figure.height * 0.45))), 760, 736)):
        scale = min(width / part.width, 944 / part.height)
        part = part.resize((max(1, round(part.width * scale)), max(1, round(part.height * scale))), Image.LANCZOS)
        image.paste(part, (left + (width - part.width) // 2, (1024 - part.height) // 2), part)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()
