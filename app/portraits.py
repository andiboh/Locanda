"""Portraits: the comic-style faces shown on the TV next to who is speaking.

A portrait is an image file in the campaign folder, under ritratti/, named
after the character: "Mastro Oreste" is ritratti/mastro-oreste.png (or .jpg,
.webp). The master's portrait is ritratti/master.png. Images are made once,
before the evening, and reused every turn: nothing is generated while playing.

When a character has no image, the TV draws a simple comic face by itself
(static/comic.js), so a portrait is never missing.
"""

from pathlib import Path

from app import campagne

PORTRAIT_TYPES = {".png", ".jpg", ".jpeg", ".webp"}
MASTER = "master"


def slug(name: str) -> str:
    """'Mastro Oreste' -> 'mastro-oreste': the same rule as the campaign folders."""
    return campagne.da_nome_a_id(name)


def folder(id_campagna: str) -> Path:
    return campagne.cartella(id_campagna) / "ritratti"


def available(id_campagna: str) -> dict[str, str]:
    """The portraits of a campaign: from the slug of the name to the file name."""
    try:
        where = folder(id_campagna)
    except ValueError:
        return {}
    if not where.is_dir():
        return {}
    found = {}
    for f in sorted(where.iterdir()):
        if f.is_file() and f.suffix.lower() in PORTRAIT_TYPES:
            found.setdefault(f.stem.lower(), f.name)
    return found


def versions(id_campagna: str) -> dict[str, int]:
    """Slug -> when the file last changed. The TV adds it to the address, so a
    portrait made again shows up at once instead of the old one kept by the browser."""
    where = None
    found = available(id_campagna)
    if found:
        where = folder(id_campagna)
    return {name: int((where / file).stat().st_mtime) for name, file in found.items()}
