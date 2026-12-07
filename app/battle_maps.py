"""Painted battle maps: the squares of a fight, painted by Gemini and kept for ever.

Until now the map of a fight was a grid drawn by the program: grey walls, green
dots, blue water. It worked, but next to the painted scene of the story it
looked like a spreadsheet, and it had nothing to do with the place on screen.

Now, when a fight starts:

1. the program makes the grid as before (app/mappa.py): walls, obstacles, water
   and rough ground, where the rules of movement live;
2. it draws that grid as a simple sketch, a PNG of coloured blocks;
3. it gives the sketch to Gemini with the place of the story ("the cellar of
   the mill") and asks for the same plan painted from above, every element in
   its square. The rules stay in the grid: the picture is only how it looks.

While Gemini paints, the innkeeper tells the start of the fight over the scene;
the map appears only when he has finished (app/stanze.py, map_hidden). If the
picture is late, the drawn grid comes first and the painting replaces it.

SPENT ONCE, USED MANY TIMES (Andrea, 7/12). Every painted map goes into a
shared library, campagne/_locanda/mappe/, with its grid. A fight in a cave looks
first for a cave map of the same place, then for any cave map this evening has
not used yet; only when there is none does Gemini paint a new one. So the
library grows with the evenings and fights soon cost nothing.

A CAP. At most LOCANDA_TETTO_MAPPE new maps per evening (three by default).
"""

import asyncio
import base64
import json
import logging
import os
import struct
import uuid
import zlib
from pathlib import Path

from app import campagne, mappa as grids, portraits, scenes
from app.cues import slug

log = logging.getLogger("locanda.mappe")

INDEX = "indice.json"
DEFAULT_CAP = 3
CONTEXT_LIMIT = 600

# The sketch is 16:9 like every picture Gemini makes for us. The grid (20 x 12
# squares, 5:3) sits in the middle at full height; the TV shows the picture with
# "slice", which cuts the two side strips away, so square and painting meet.
SKETCH_W, SKETCH_H = 1280, 720
CELL = SKETCH_H // grids.ALTEZZA                       # 60 pixels
MARGIN = (SKETCH_W - CELL * grids.LARGHEZZA) // 2      # 40 pixels each side

# The colours of the sketch, the same that the prompt explains to Gemini.
COLOURS = {
    ".": (232, 220, 190),   # open floor or ground: light beige
    ",": (150, 110, 60),    # rough ground: brown
    "~": (70, 140, 210),    # shallow water: blue
    "#": (60, 60, 64),      # wall or rock: dark grey
    "T": (40, 140, 60),     # tree, column, furniture: green
}

# Painted maps per (campaign, evening): the cap.
_painted: dict[tuple[str, int], int] = {}
_running: set = set()


def cap() -> int:
    try:
        return max(0, int(os.environ.get("LOCANDA_TETTO_MAPPE", DEFAULT_CAP)))
    except ValueError:
        return DEFAULT_CAP


# The library ----------------------------------------------------------------

def folder() -> Path:
    return campagne.cartella_campagne() / "_locanda" / "mappe"


def load_index() -> list[dict]:
    try:
        data = json.loads((folder() / INDEX).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [e for e in data if isinstance(e, dict) and e.get("file") and e.get("griglia")] \
        if isinstance(data, list) else []


def save_index(entries: list[dict]) -> None:
    folder().mkdir(parents=True, exist_ok=True)
    (folder() / INDEX).write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")


def file_path(name: str) -> Path | None:
    """The picture of a library map, only for names the index knows: no paths from outside."""
    if any(e["file"] == name for e in load_index()):
        path = folder() / name
        return path if path.is_file() else None
    return None


def place_of(stanza) -> str:
    return slug(stanza.scene_title or stanza.scena or "") or "luogo"


def choose(stanza) -> tuple[dict | None, bool]:
    """A library map for this fight, and whether it was painted for this very place.

    Only maps of the same kind of place (cave, forest...) that this room has
    not used yet: the same fight twice in one evening would look lazy.
    """
    used = set(stanza.used_maps)
    fitting = [e for e in load_index() if e.get("ambiente") == stanza.ambiente and e["file"] not in used
               and (folder() / e["file"]).is_file()]
    place = place_of(stanza)
    same = next((e for e in fitting if e.get("luogo") == place), None)
    if same is not None:
        return same, True
    return (fitting[0] if fitting else None), False


def use(stanza, entry: dict) -> None:
    """Opens the fight on a map of the library: its grid and its picture."""
    stanza.mappa = {"griglia": list(entry["griglia"]), "ambiente": entry.get("ambiente", stanza.ambiente),
                    "immagine": None, "dipinta": entry["file"], "pedine": {}}
    stanza.used_maps.append(entry["file"])
    stanza.allinea_mappa()


def can_paint(stanza) -> bool:
    if stanza.master == "umano" or not scenes.allowed(stanza):
        return False
    if _painted.get((stanza.campagna, stanza.sessione), 0) >= cap():
        return False
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False  # no event loop (a test, a script): nothing runs in the background
    return True


def open_for_fight(stanza) -> None:
    """The map of a new fight: the same place from the library, else a new painting,
    else another map of the same kind, else the drawn grid alone."""
    entry, same_place = choose(stanza)
    if entry is not None and same_place:
        use(stanza, entry)
        return
    if can_paint(stanza):
        stanza.apri_mappa()
        start_painting(stanza)
        return
    if entry is not None:
        use(stanza, entry)
        return
    stanza.apri_mappa()


# The sketch -----------------------------------------------------------------

def _png(width: int, height: int, rows: list[bytes]) -> bytes:
    """A PNG file by hand: a signature and three chunks. No image library needed."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    raw = b"".join(b"\x00" + row for row in rows)  # every row starts with filter 0: none
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)  # 8 bits, RGB
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")


def sketch(griglia: list[str]) -> bytes:
    """The grid as coloured blocks, 1280 x 720, for Gemini to paint over."""
    rows = []
    for riga in griglia:
        colours = [COLOURS.get(c, COLOURS["."]) for c in riga]
        left, right = bytes(colours[0]) * MARGIN, bytes(colours[-1]) * MARGIN
        row = left + b"".join(bytes(c) * CELL for c in colours) + right
        rows.extend([row] * CELL)
    return _png(SKETCH_W, SKETCH_H, rows)


def prompt(stanza) -> str:
    inside = stanza.ambiente in scenes.INTERIORS
    place = (stanza.scene_title or stanza.scena or stanza.ambiente).strip()
    details = (stanza.scene_description or "").strip()[:CONTEXT_LIMIT]
    return (
        "Repaint the attached layout sketch as a battle map for a fantasy tabletop game, seen straight "
        "from above (bird's eye view, no perspective, no horizon).\n"
        f"The place: {place}. {details}\n"
        f"It is {'an interior: floor, walls and furniture seen from above' if inside else 'outdoors: ground, plants and rocks seen from above'}.\n"
        "The sketch is the exact plan of the map: keep every element in the same position, size and "
        "shape. Legend of the sketch: dark grey = walls or solid rock; green = obstacles that give "
        "cover (trees, columns, furniture, barrels, big rocks, as fits the place); blue = shallow "
        "water; brown = rough ground (mud, rubble, tall grass, as fits the place); light beige = "
        "open floor or ground where one walks.\n"
        "Style: a hand-painted comic book map, bold black ink outlines, rich flat colours with cel "
        "shading and a light halftone texture, warm palette, medieval fantasy, the same style as the "
        "rest of the game.\n"
        "Fixed rules, more important than anything above: 1. Straight top-down view only. 2. No grid "
        "lines, no squares drawn. 3. No people, no creatures, no tokens. 4. No text, no letters, no "
        "frame, no border, no compass. 5. Friendly and warm, for a family game night with small "
        "children. 6. The picture fills the 16:9 frame edge to edge."
    )


# Painting -------------------------------------------------------------------

async def paint(griglia: list[str], text: str) -> tuple[bytes, str]:
    """Asks Gemini for the painted plan: the sketch goes in as an image."""
    if not scenes.can_generate():
        raise scenes.SceneError("Manca la chiave di Google: aggiungi GEMINI_API_KEY nel file .env.")
    parts = [{"inline_data": {"mime_type": "image/png", "data": base64.b64encode(sketch(griglia)).decode()}},
             {"text": text}]
    answer = None
    for options in scenes.IMAGE_OPTIONS:
        body = {"contents": [{"parts": parts}],
                "generationConfig": {"responseModalities": ["TEXT", "IMAGE"], **options}}
        try:
            answer = await portraits.ask_google(body, scenes.model())
        except portraits.PortraitError as error:
            raise scenes.SceneError(str(error)) from error
        if not (answer.status_code == 400 and portraits.refuses_options(answer.text)):
            break
    if answer.status_code != 200:
        log.warning("Mappa non dipinta, Google ha risposto %s: %s", answer.status_code, answer.text[:500])
        raise scenes.SceneError(f"Google ha risposto {answer.status_code} ({scenes.model()}).")
    image, mime = portraits.first_image(answer.json())
    if image is None:
        raise scenes.SceneError("Google non ha restituito un'immagine.")
    return image, mime


def add(image: bytes, mime: str, stanza, griglia: list[str]) -> dict:
    """Saves a painted map in the library, with the grid it was painted from."""
    name = f"{place_of(stanza)}-{uuid.uuid4().hex[:6]}{portraits.EXTENSIONS.get(mime, '.png')}"
    folder().mkdir(parents=True, exist_ok=True)
    (folder() / name).write_bytes(image)
    entry = {"file": name, "ambiente": stanza.ambiente, "luogo": place_of(stanza),
             "titolo": stanza.scene_title or stanza.scena or "", "griglia": list(griglia),
             "origine": stanza.campagna}
    entries = load_index()
    entries.append(entry)
    save_index(entries)
    return entry


def start_painting(stanza) -> None:
    evening = (stanza.campagna, stanza.sessione)
    _painted[evening] = _painted.get(evening, 0) + 1
    task = asyncio.create_task(_paint(stanza, stanza.mappa))
    _running.add(task)
    task.add_done_callback(_running.discard)


async def _paint(stanza, the_map: dict) -> None:
    try:
        image, mime = await paint(the_map["griglia"], prompt(stanza))
    except scenes.SceneError as error:
        log.warning("Mappa non dipinta: %s", error)
        return  # the drawn grid stays: the fight goes on just the same
    entry = add(image, mime, stanza, the_map["griglia"])
    scenes.count_cost(stanza)
    log.info("Mappa dipinta: %s, circa %.3f dollari.", entry["file"], scenes.price())
    if stanza.mappa is the_map:
        # Still the same fight: the painting goes under the pawns at once.
        the_map["dipinta"] = entry["file"]
        stanza.used_maps.append(entry["file"])
        stanza.salva()
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
