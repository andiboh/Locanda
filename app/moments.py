"""Key moments: the full screen pages of a story, like a splash page in a comic.

A written story (the Christmas one, for example) can have its key moments
ready as images in the campaign folder, in momenti/, named after the moment:
momenti/stella-spezzata.png. When the master writes [momento: stella-spezzata]
(see app/cues.py) the TV shows that image full screen, with the paragraph
that follows as the caption.

A moment without an image (the master chose the name himself, in a free game)
is painted by Google Gemini, like the scenes (app/scenes.py): as soon as its
paragraph is complete in the story being written, so that the picture is often
ready when the voice gets there. Until it arrives the TV uses the scene, very
close, with the caption and the sound word on top, and then the picture fades
in. The new image is saved in momenti/ like a ready one: the same moment never
costs twice. Before the 5/12 fix a moment without an image only zoomed on the
scene, and a free game never had a page of its own.

Like the portraits, the room state says which moments have an image, with
the time of the last change, so a new image shows up at once.
"""

import asyncio
import logging
from pathlib import Path

from app import campagne, portraits, scenes, shots
from app.cues import slug

log = logging.getLogger("locanda.momenti")

IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp"}


def folder(id_campagna: str) -> Path:
    return campagne.cartella(id_campagna) / "momenti"


def paths(id_campagna: str) -> dict[str, Path]:
    """Slug -> image file. Only names that are already slugs: no paths from outside.

    The moments prepared in the story's list (app/shots.py) come from its store,
    shared by every copy of the story; the campaign's own momenti/ win.
    """
    found = shots.moment_paths(id_campagna)
    where = folder(id_campagna)
    if not where.is_dir():
        return found
    for path in sorted(where.iterdir()):
        if path.is_file() and path.suffix.lower() in IMAGE_TYPES and slug(path.stem) == path.stem:
            found[path.stem] = path
    return found


def versions(id_campagna: str) -> dict[str, int]:
    return {key: int(path.stat().st_mtime) for key, path in paths(id_campagna).items()}


# Painting the missing ones ---------------------------------------------------

STYLE = (
    "A wide 16:9 full page comic book panel, the splash page of a key moment in a storytelling "
    "game shown on a TV. Style: a classic American comic, bold black ink outlines, rich flat colours "
    "with cel shading and a fine halftone dot texture, dramatic light, the same style as the scenes "
    "and the portraits of the game. The world is medieval fantasy, like a storybook middle ages."
)
RULES = (
    "Fixed rules, more important than anything above: "
    "1. Show the event and the things in it, big and clear. People may appear only small, from "
    "behind or as silhouettes: never a face in close-up (the characters have their own portraits). "
    "2. Friendly and wonderful, suitable for a family game night with small children: tension is "
    "fine, nothing scary or gory. 3. No text, no letters, no sound words, no speech balloons, no "
    "frame, no border: the TV writes the caption itself. "
    "4. The whole picture fills the 16:9 frame edge to edge."
)
CAPTION_LIMIT = 600

# (campaign, moment) asked already: one picture per moment, even if the text arrives many times.
_asked: set[tuple[str, str]] = set()
_running: set = set()


def prompt(caption: str, place: str) -> str:
    return f"{STYLE}\nThe moment: {caption[:CAPTION_LIMIT]}\nWhere it happens: {place}.\n{RULES}"


def paint_missing(stanza, text: str, cues: list[dict], complete: bool) -> list[str]:
    """Starts painting the key moments of a story that have no image yet.

    complete: the story is all here. While it is being written a moment waits
    until its paragraph is closed, so that the picture shows the whole moment.
    Returns the names whose painting started.
    """
    if not scenes.allowed(stanza):
        return []
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return []  # no event loop (a test, a script): nothing can run in the background
    ready = paths(stanza.campagna)
    started = []
    for cue in cues:
        if cue.get("kind") != "moment" or cue.get("name") in ready:
            continue
        if not complete and cue.get("end", 0) >= len(text):
            continue  # its paragraph is still being written
        listed = shots.start_moment(stanza, cue["name"])
        if listed is not None:
            # A moment of the story's list: painted from its own description, kept for every copy.
            if listed:
                started.append(cue["name"])
            continue
        key = (stanza.campagna, cue["name"])
        if key in _asked:
            continue
        _asked.add(key)
        caption = text[cue["at"]:cue["end"]].strip()
        place = stanza.scene_description or stanza.scena
        task = asyncio.create_task(_paint(stanza, cue["name"], caption, place))
        _running.add(task)
        task.add_done_callback(_running.discard)
        started.append(cue["name"])
    return started


async def _paint(stanza, name: str, caption: str, place: str) -> None:
    try:
        image, mime = await scenes.paint_picture(prompt(caption, place))
    except scenes.SceneError as error:
        log.warning("Momento %s non dipinto: %s", name, error)
        _asked.discard((stanza.campagna, name))  # a failure costs nothing: next time it tries again
        return
    where = folder(stanza.campagna)
    where.mkdir(parents=True, exist_ok=True)
    (where / f"{name}{portraits.EXTENSIONS.get(mime, '.png')}").write_bytes(image)
    scenes.count_cost(stanza)
    log.info("Momento chiave dipinto: %s, circa %.3f dollari.", name, scenes.price())
    stanza.salva()
    # The state carries the moments with an image: the TV swaps the close-up for the picture.
    await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
