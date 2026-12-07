"""Scene pictures: the place where the story is, painted by Google Gemini.

When the master moves the group to a new place (the cambia_scena tool), the TV
shows a picture of it behind the dialogue box. Pictures cost a few cents and
take some seconds to make, so each one is made once and kept for ever:

- the SHARED LIBRARY, campagne/_locanda/scene/, holds every picture ever made,
  by any campaign. Each one is labelled with a few fixed tags (the kind of
  place, the drawn setting, the time of day, the weather, the season), and the
  code, not the model, finds the picture that fits a new scene: matching tags
  is free. The library grows evening after evening, and making a new picture
  becomes rarer and rarer;
- a campaign can have its OWN pictures in campagne/<id>/scene/, named after the
  scene title or the kind of place ("la-bottega-del-giocattolaio.png",
  "taverna.png"). They are the key pictures of a written story (the Christmas
  event keeps its own there) and always win over the library.

Pictures show places only, never people: the same tavern can then serve every
story, and the characters are the portraits in the dialogue box.

While a new picture is being painted, the TV keeps the drawn SVG background:
if Google is slow, fails or the credit is over, the game goes on the same.
"""

import asyncio
import json
import logging
import os
import time
from pathlib import Path

from app import campagne, evening_comic, portraits

log = logging.getLogger("locanda.scene")

SEASONS = ("primavera", "estate", "autunno", "inverno")
# Inside there is no sky: the time of day changes nothing (the same set as static/sfondi.js).
INTERIORS = frozenset({"locanda", "tempio", "grotta", "sotterraneo"})
# Outside, a picture painted in daylight serves every hour: the TV tints it
# for sunset and night (style.css, data-tinta). One picture instead of three.
DAYLIGHT = "giorno"
# How many places of the library the master sees in his instructions.
CATALOGUE_LIMIT = 40
IMAGE_TYPES = portraits.PORTRAIT_TYPES
INDEX = "indice.json"
# The model can change from .env, apart from the portraits' one.
DEFAULT_MODEL = portraits.DEFAULT_MODEL
DESCRIPTION_LIMIT = 600

STYLE = (
    "A wide 16:9 comic book illustration of a place, to be the background of a storytelling game "
    "on a TV. Style: a classic American comic, bold black ink outlines, rich flat colours with cel "
    "shading and a fine halftone dot texture, warm lantern-lit palette, the same style as the "
    "portraits of the game. The world is medieval fantasy, like a storybook middle ages."
)
RULES = (
    "Fixed rules, more important than anything above: "
    "1. Only the place: no people, no characters, no animals in the foreground, no faces. "
    "2. The lower third of the picture is calm and simple (floor, ground, water, a table top), "
    "because the game lays its own text over it; the interesting things are in the middle and the top. "
    "Do not draw any empty box, panel, label or blank area for that text. "
    "3. Friendly and warm, suitable for a family game night with small children: nothing scary "
    "or gory, even at night. 4. No text, no letters, no signs with writing, no frame, no border. "
    "5. The whole picture fills the 16:9 frame edge to edge."
)
IMAGE_OPTIONS = ({"imageConfig": {"aspectRatio": "16:9"}}, {})


class SceneError(Exception):
    """The picture could not be made: the message says why, in Italian."""


def model() -> str:
    return os.environ.get("LOCANDA_MODELLO_SCENE", DEFAULT_MODEL)


def price() -> float:
    return portraits.PRICE_PER_IMAGE.get(model(), 0.07)


def can_generate() -> bool:
    return portraits.api_key() is not None


# The tags ----------------------------------------------------------------

def tags_of(data: dict, ambiente: str, momento: str, weather: str) -> dict:
    """The fixed labels of a scene, from what the master gave to cambia_scena."""
    place = campagne.da_nome_a_id(str(data.get("luogo") or "")) or ambiente
    season = data.get("stagione") if data.get("stagione") in SEASONS else ""
    return {"luogo": place, "ambiente": ambiente, "momento": momento, "meteo": weather, "stagione": season}


# Where the pictures are --------------------------------------------------

def library_folder() -> Path:
    """The shared library. The underscore keeps it apart from the campaigns."""
    return campagne.cartella_campagne() / "_locanda" / "scene"


def campaign_folder(id_campagna: str) -> Path:
    return campagne.cartella(id_campagna) / "scene"


def load_index() -> list[dict]:
    path = library_folder() / INDEX
    if not path.exists():
        return []
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log.warning("L'indice della libreria delle scene non si legge: riparto da zero.")
        return []
    # A picture deleted by hand simply disappears from the choice.
    return [e for e in entries if isinstance(e, dict) and (library_folder() / str(e.get("file", ""))).is_file()]


def save_index(entries: list[dict]) -> None:
    folder = library_folder()
    folder.mkdir(parents=True, exist_ok=True)
    temporary = folder / (INDEX + ".tmp")
    temporary.write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")
    temporary.replace(folder / INDEX)  # all or nothing: never half an index


def own_names(id_campagna: str) -> list[str]:
    """The names of the campaign's own pictures, for the master."""
    try:
        folder = campaign_folder(id_campagna)
    except ValueError:
        return []
    if not folder.is_dir():
        return []
    return sorted({f.stem.lower() for f in folder.iterdir() if f.is_file() and f.suffix.lower() in IMAGE_TYPES})


def own_picture(id_campagna: str, title: str, place: str) -> str | None:
    """A picture of the campaign itself: named after the title, or the kind of place."""
    try:
        folder = campaign_folder(id_campagna)
    except ValueError:
        return None
    if not folder.is_dir():
        return None
    files = {f.stem.lower(): f.name for f in sorted(folder.iterdir())
             if f.is_file() and f.suffix.lower() in IMAGE_TYPES}
    for wanted in (campagne.da_nome_a_id(title) if title else "", place):
        if wanted and wanted in files:
            return files[wanted]
    return None


def is_inside(tags: dict) -> bool:
    return tags.get("ambiente") in INTERIORS


def hour_fits(entry: dict, tags: dict) -> bool:
    """Can this picture be shown at the hour of the scene?

    Inside, always: a crypt is the same at noon and at midnight. Outside, a
    picture of the same hour, or one painted in daylight, which the TV tints.
    Before 6/12 the hour had to be the same, so one place cost three pictures.
    """
    if is_inside(tags) or entry.get("momento") == tags["momento"]:
        return True
    return entry.get("momento") == DAYLIGHT


def score(entry: dict, tags: dict) -> int | None:
    """How well a picture of the library fits: None if it does not fit at all.

    The kind of place must be the same, the hour must fit (hour_fits), and the
    season too when both say it (snow!). The rest only adds points: the same
    hour (a real night beats a tinted one), the weather, the drawn setting.
    The particles on the TV already draw rain and snow over any picture.
    """
    if entry.get("luogo") != tags["luogo"] or not hour_fits(entry, tags):
        return None
    if tags["stagione"] and entry.get("stagione") and entry["stagione"] != tags["stagione"]:
        return None
    return 3 * (entry.get("momento") == tags["momento"]) + 2 * (entry.get("meteo") == tags["meteo"]) \
        + (entry.get("ambiente") == tags["ambiente"]) + (entry.get("stagione") == tags["stagione"])


def tint(choice: dict | None, tags: dict | None) -> str | None:
    """The colour the TV lays over the picture: "tramonto", "notte" or None.

    Only on a daylight picture of the library shown outside at another hour.
    A campaign's own pictures are painted on purpose, as the story wants them.
    """
    if not choice or not tags or choice.get("source") != "libreria" or is_inside(tags):
        return None
    if choice.get("momento") == DAYLIGHT and tags.get("momento") in ("tramonto", "notte"):
        return tags["momento"]
    return None


def catalogue(limit: int = CATALOGUE_LIMIT) -> list[tuple[str, str]]:
    """The kinds of place already painted, each with one line about it.

    It goes in the master's instructions: the master chooses an existing
    kind when the new place looks like it, and the picture is free and
    ready at once. Before 6/12 the master made up the word ("sotterraneo"
    instead of "cripta") and the code, which matches words exactly, found
    nothing and painted again. The most used places come first.
    """
    places: dict[str, dict] = {}
    for entry in load_index():
        place = str(entry.get("luogo") or "")
        if not place:
            continue
        known = places.setdefault(place, {"count": 0, "line": ""})
        known["count"] += 1
        if not known["line"]:
            known["line"] = " ".join(str(entry.get("descrizione") or "").split())[:90]
    ranked = sorted(places.items(), key=lambda item: (-item[1]["count"], item[0]))
    return [(place, data["line"]) for place, data in ranked[:limit]]


def catalogue_for_master() -> str:
    """The catalogue, written for the master's instructions; empty if the library is empty."""
    lines = []
    for place, line in catalogue():
        lines.append(f"- {place.replace('-', ' ')}: {line}" if line else f"- {place.replace('-', ' ')}")
    if not lines:
        return ""
    return ("Nella libreria della Locanda ci sono gia' immagini dipinte di questi tipi di luogo. "
            "Quando il gruppo arriva in un posto che somiglia a uno di questi, in cambia_scena usa "
            "come luogo esattamente quel nome: l'immagine e' pronta subito e non costa niente. "
            "Inventa un tipo di luogo nuovo solo se nessuno va bene. Vale per l'ora del giorno: "
            "un'immagine di giorno si usa anche al tramonto e di notte.\n" + "\n".join(lines))


def pick(tags: dict, avoid: str | None = None) -> dict | None:
    """The best picture of the library, and among equals the one seen least
    recently: with three variants of a tavern, every evening shows another one.
    avoid: a file not to choose (the picture on screen now)."""
    entries = load_index()
    fitting = [(s, e) for e in entries if (s := score(e, tags)) is not None and e.get("file") != avoid]
    if not fitting:
        return None
    best = max(s for s, _ in fitting)
    chosen = min((e for s, e in fitting if s == best), key=lambda e: e.get("usata", 0))
    chosen["usata"] = time.time()
    save_index(entries)
    return chosen


def variants(tags: dict) -> int:
    return sum(score(e, tags) is not None for e in load_index())


def choose(id_campagna: str, title: str, tags: dict, avoid: dict | None = None) -> dict | None:
    """What to show for a scene: {"source": "campagna" or "libreria", "file": name}.

    avoid: the picture on screen now. A new place must look new: a corridor
    and then another corridor should not be the same painting (bug of 5/12).
    Only a picture named after the title itself may stay, because it is that place.
    """
    avoided = (avoid or {}).get("file")
    by_title = own_picture(id_campagna, title, "")
    if by_title:
        return {"source": "campagna", "file": by_title}
    own = own_picture(id_campagna, "", tags["luogo"])
    if own and not ((avoid or {}).get("source") == "campagna" and own == avoided):
        return {"source": "campagna", "file": own}
    entry = pick(tags, avoid=avoided if (avoid or {}).get("source") == "libreria" else None)
    return library_choice(entry) if entry else None


def library_choice(entry: dict) -> dict:
    """A picture of the library on screen. It keeps its hour, for the tint."""
    return {"source": "libreria", "file": entry["file"], "momento": entry.get("momento", "")}


def file_of(id_campagna: str, choice: dict | None) -> Path | None:
    """The file of a choice, only inside its folder."""
    if not choice:
        return None
    name = str(choice.get("file", ""))
    if not name or name != Path(name).name:
        return None
    try:
        folder = campaign_folder(id_campagna) if choice.get("source") == "campagna" else library_folder()
    except ValueError:
        return None
    path = folder / name
    return path if path.is_file() and path.suffix.lower() in IMAGE_TYPES else None


def add(image: bytes, mime: str, tags: dict, description: str, origin: str) -> dict:
    """A new picture in the library, with its tags."""
    folder = library_folder()
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.time_ns() // 1_000_000
    name = f"{tags['luogo']}-{tags['momento']}-{stamp}{portraits.EXTENSIONS.get(mime, '.png')}"
    (folder / name).write_bytes(image)
    entry = {"file": name, **tags, "descrizione": description, "campagna": origin,
             "modello": model(), "creata": stamp, "usata": time.time()}
    entries = load_index()
    entries.append(entry)
    save_index(entries)
    return entry


# Painting a new picture --------------------------------------------------

def painted_hour(tags: dict) -> str:
    """The hour a new picture is painted at. Outside always daylight, so the same
    picture serves the whole day (the TV tints it); inside the hour does not show."""
    return tags["momento"] if is_inside(tags) else DAYLIGHT


def prompt(description: str, tags: dict) -> str:
    if is_inside(tags):
        when = "lit by warm lanterns, candles or a fire, as the place wants"
    else:
        when = "in clear soft daylight, with even light (the game itself darkens it for dusk and night)"
    weather = {"pioggia": "while it rains", "neve": "while it snows", "nebbia": "in the fog"}.get(tags["meteo"], "")
    season = {"primavera": "in spring", "estate": "in summer", "autunno": "in autumn",
              "inverno": "in winter"}.get(tags["stagione"], "")
    setting = ", ".join(x for x in (when, weather, season) if x)
    place = description.strip() or tags["luogo"].replace("-", " ")
    return f"{STYLE}\nThe place: {place}.\nWhen: {setting or 'any time'}.\n{RULES}"


async def paint_picture(text: str) -> tuple[bytes, str]:
    """Asks Gemini for one 16:9 picture: the scenes and the key moments (app/moments.py)."""
    if not can_generate():
        raise SceneError("Manca la chiave di Google: aggiungi GEMINI_API_KEY nel file .env.")
    parts = [{"text": text}]
    answer = None
    for options in IMAGE_OPTIONS:
        body = {"contents": [{"parts": parts}],
                "generationConfig": {"responseModalities": ["TEXT", "IMAGE"], **options}}
        try:
            answer = await portraits.ask_google(body, model())
        except portraits.PortraitError as error:
            raise SceneError(str(error)) from error
        if not (answer.status_code == 400 and portraits.refuses_options(answer.text)):
            break
    if answer.status_code != 200:
        log.warning("Immagine non creata, Google ha risposto %s: %s", answer.status_code, answer.text[:500])
        raise SceneError(f"Google ha risposto {answer.status_code} ({model()}).")
    image, mime = portraits.first_image(answer.json())
    if image is None:
        raise SceneError("Google non ha restituito un'immagine.")
    return image, mime


async def generate(description: str, tags: dict, origin: str) -> dict:
    """Asks Gemini for the picture of a place and puts it in the library."""
    image, mime = await paint_picture(prompt(description[:DESCRIPTION_LIMIT], tags))
    # Saved with the hour it was really painted at: outside that is daylight.
    entry = add(image, mime, {**tags, "momento": painted_hour(tags)}, description[:DESCRIPTION_LIMIT], origin)
    log.info("Scena dipinta: %s (%s), circa %.3f dollari.", entry["file"], model(), price())
    return entry


def count_cost(stanza) -> None:
    """One more picture in the bill of the evening, in the scenes' line."""
    stanza.costi["scene"] = stanza.costi.get("scene", 0) + 1
    stanza.costi["dollari_scene"] = round(stanza.costi.get("dollari_scene", 0.0) + price(), 4)


# The room ----------------------------------------------------------------

# The paintings running now, so that they are not collected while they wait.
_running: set = set()


def allowed(stanza) -> bool:
    """May Google paint for this room? Not without AI (chosen at the door of the
    Locanda), not with the painted scenes off, not without the key."""
    return bool(getattr(stanza, "ai", True) and stanza.scene_ai and can_generate())


async def show(stanza, title: str, data: dict, paint_new: bool = True) -> bool:
    """A new place: a picture at once if there is one, else one is painted in the
    background and arrives on the TV when ready. Nothing waits for it.

    paint_new False: the story of this turn already has a shot for the place
    (app/shots.py), or it may still get one, so the library may lend a picture
    but nothing is painted now. Returns True if the place still needs a
    picture of its own: the caller may paint it later (master.py, end of turn).
    """
    tags = tags_of(data, stanza.ambiente, stanza.momento, stanza.weather)
    if tags == stanza.scene_tags and title == stanza.scene_title and stanza.scene_image is not None:
        return False  # the same place again: the picture stays, no flicker
    before = stanza.scene_image
    stanza.scene_tags = tags
    stanza.scene_title = title
    stanza.scene_description = str(data.get("descrizione") or "")[:DESCRIPTION_LIMIT]
    fresh = choose(stanza.campagna, title, tags, avoid=before)
    if fresh is not None:
        stanza.scene_image = fresh
        stanza.scene_queued = False  # a picture painting for an older place is not needed now
        return False
    # Nothing new fits. The picture of before, if it fits this place too,
    # stays on screen while Google paints a new one; without Google it stays
    # for good (better than the drawn background).
    stanza.scene_image = choose(stanza.campagna, title, tags)
    if paint_new:
        paint(stanza, force=True)
        return False
    return True


def paint(stanza, force: bool = False) -> bool:
    """Starts painting the current scene, if allowed. False if it does not start."""
    if not (allowed(stanza) and stanza.scene_tags):
        return False
    if not force and stanza.scene_image is not None:
        return False
    if stanza.scene_pending:
        # Google is still painting the place before: this one comes right after.
        stanza.scene_queued = True
        return False
    # Pending at once, not when the task starts: two calls in a row paint one picture.
    stanza.scene_pending = True
    task = asyncio.create_task(_paint(stanza, dict(stanza.scene_tags), stanza.scene_title, stanza.scene_description))
    _running.add(task)
    task.add_done_callback(_running.discard)
    return True


async def _paint(stanza, tags: dict, title: str, description: str) -> None:
    await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    try:
        entry = await generate(description, tags, stanza.campagna)
    except SceneError as error:
        log.warning("Scena non dipinta: %s", error)
        stanza.scene_pending = stanza.scene_queued = False
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
        return
    count_cost(stanza)
    stanza.scene_pending = False
    queued, stanza.scene_queued = stanza.scene_queued, False
    # The group may have moved on while Google was painting: the picture stays
    # in the library for next time, but the TV shows it only if it is still here.
    if stanza.scene_tags == tags and stanza.scene_title == title:
        stanza.scene_image = library_choice(entry)
        # The comic of the evening gets the picture too.
        evening_comic.picture_arrived(stanza)
    elif queued:
        # The new place asked for its picture while this one was being painted.
        paint(stanza, force=True)
    stanza.salva()
    await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
