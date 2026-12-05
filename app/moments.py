"""Key moments: the full screen pages of a story, like a splash page in a comic.

A written story (the Christmas one, for example) can have its key moments
ready as images in the campaign folder, in momenti/, named after the moment:
momenti/stella-spezzata.png. When the master writes [momento: stella-spezzata]
(see app/cues.py) the TV shows that image full screen, with the paragraph
that follows as the caption. A moment without an image still works: the TV
uses the scene, very close, with the caption and the sound word on top.

Like the portraits, the room state says which moments have an image, with
the time of the last change, so a new image shows up at once.
"""

from pathlib import Path

from app import campagne
from app.cues import slug

IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp"}


def folder(id_campagna: str) -> Path:
    return campagne.cartella(id_campagna) / "momenti"


def paths(id_campagna: str) -> dict[str, Path]:
    """Slug -> image file. Only names that are already slugs: no paths from outside."""
    where = folder(id_campagna)
    if not where.is_dir():
        return {}
    found = {}
    for path in sorted(where.iterdir()):
        if path.is_file() and path.suffix.lower() in IMAGE_TYPES and slug(path.stem) == path.stem:
            found[path.stem] = path
    return found


def versions(id_campagna: str) -> dict[str, int]:
    return {key: int(path.stat().st_mtime) for key, path in paths(id_campagna).items()}
