"""Portraits: the comic-style faces shown on the TV next to who is speaking.

A portrait is an image file in the campaign folder, under ritratti/, named
after the character: "Mastro Oreste" is ritratti/mastro-oreste.png (or .jpg,
.webp). The master's portrait is ritratti/master.png. Images are made once,
before the evening, and reused every turn: nothing is generated while playing.

When a character has no image, the TV draws a simple comic face by itself
(static/comic.js), so a portrait is never missing.
"""

import base64
import logging
import os
import time
from pathlib import Path

import httpx

from app import campagne

log = logging.getLogger("locanda.ritratti")

PORTRAIT_TYPES = {".png", ".jpg", ".jpeg", ".webp"}
MASTER = "master"
# Pieraldo has two faces (see app/innkeeper.py): the innkeeper, who tells the
# story before the characters, and the master, who narrates the game.
INNKEEPER = "master-locandiere"
# Those two have default images in the repository (esempi/pieraldo/: Pieraldo,
# the young blackbird wizard who is the mascot of the Locanda). They can be
# replaced for every campaign in campagne/_locanda/ritratti/ (outside Git), or
# for one campaign in its own ritratti/ folder. The nearest one wins.
SHARED_KEYS = (MASTER, INNKEEPER)
DEFAULT_FOLDER = campagne.RADICE / "esempi" / "pieraldo"


def slug(name: str) -> str:
    """'Mastro Oreste' -> 'mastro-oreste': the same rule as the campaign folders."""
    return campagne.da_nome_a_id(name)


def folder(id_campagna: str) -> Path:
    return campagne.cartella(id_campagna) / "ritratti"


def shared_folder() -> Path:
    """Pieraldo's portraits for every campaign. The underscore keeps it apart:
    no campaign name ever becomes a folder that starts with one."""
    return campagne.cartella_campagne() / "_locanda" / "ritratti"


def _images(where: Path) -> dict[str, Path]:
    if not where.is_dir():
        return {}
    found = {}
    for f in sorted(where.iterdir()):
        if f.is_file() and f.suffix.lower() in PORTRAIT_TYPES:
            found.setdefault(f.stem.lower(), f)
    return found


def paths(id_campagna: str) -> dict[str, Path]:
    """The portraits a campaign can show: its own, plus Pieraldo's faces it lacks
    (first the ones chosen for every campaign, then the defaults of the repository)."""
    try:
        own = _images(folder(id_campagna))
    except ValueError:
        return {}
    pieraldo = {**_images(DEFAULT_FOLDER), **_images(shared_folder())}
    return {**{k: pieraldo[k] for k in SHARED_KEYS if k in pieraldo}, **own}


def available(id_campagna: str) -> dict[str, str]:
    """The portraits of a campaign: from the slug of the name to the file name."""
    return {key: path.name for key, path in paths(id_campagna).items()}


def versions(id_campagna: str) -> dict[str, int]:
    """Slug -> when the file last changed. The TV adds it to the address, so a
    portrait made again shows up at once instead of the old one kept by the browser."""
    return {key: int(path.stat().st_mtime) for key, path in paths(id_campagna).items()}


# Making a portrait with Google Gemini -------------------------------------
#
# A portrait is made once, before the evening, from a short description (and,
# if given, a photo to resemble). It costs a few cents, so it is never made by
# itself during the game: someone presses "Crea" on the TV settings.
#
# The key is GEMINI_API_KEY in the .env file (Google AI Studio). Like the other
# keys it stays on the server and never reaches the browser.

GEMINI_URL = "https://generativelanguage.googleapis.com/v1/models/{model}:generateContent"
# The model can be changed from .env: Google renames its image models often.
DEFAULT_MODEL = "gemini-3.1-flash-image"
# Dollars per image, only to show an estimate (Google prices, December 2026).
PRICE_PER_IMAGE = {"gemini-3.1-flash-image": 0.067, "gemini-3.1-flash-lite-image": 0.034,
                   "gemini-nano-banana-2.1": 0.034, "gemini-3-pro-image": 0.134}
MAX_PHOTO_BYTES = 6 * 1024 * 1024
EXTENSIONS = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}

# How long a description may be: room for a detailed one, without letting
# anyone send a novel (Google charges for the words too, a tiny amount).
DESCRIPTION_LIMIT = 2000

# The house style, in two pieces. STYLE opens the request; RULES closes it, after
# the description, because image models give most weight to what they read last:
# a description can change who the character is, never how the portrait is made.
# The frame is not asked for: the app draws it (see .ritratto in style.css), so it
# is the same for everyone to the pixel. And the background is one plain colour,
# the same as the drawn faces (PARCHMENT in comic.js): models do not reliably make
# transparent images, but they do make a flat colour.
BACKGROUND_COLOUR = "#EADBC0"

STYLE = (
    "A square comic book character portrait, bust from the chest up, facing the viewer. Style: "
    "a classic American comic, bold black ink outlines, rich flat colours with cel shading and "
    "a fine halftone dot texture, warm lantern-lit palette. The world is medieval fantasy: "
    "clothes, armour and tools belong to a storybook middle ages. Iconic character design, "
    "instantly recognisable even as a small icon: a strong simple silhouette, a confident pose "
    "and expression, and one or two signature details (a hat, a staff, a lantern, a scar) that "
    "say at a glance who this is."
)

RULES = (
    "Fixed rules, more important than anything above: "
    f"1. The background is one plain flat colour, warm parchment {BACKGROUND_COLOUR}, perfectly "
    "uniform from edge to edge: no scenery, no room, no furniture, no objects, no gradient, no "
    "cast shadow behind the character. "
    "2. No frame, no border, no rounded corners, no vignette: the artwork fills the whole square "
    "edge to edge, and the head and shoulders are centred with a little space above the head. "
    "3. The same comic style as described above, whatever the character or the reference image. "
    "4. Friendly and warm, suitable for a family game night with small children: nothing scary "
    "or violent. 5. No text, no letters, no signatures, no speech balloons. "
    "6. Never draw a frame, a border, a panel outline or a card edge, even if an attached "
    "image has one: the app adds its own frame."
)


# The ways to ask for a square image, tried in order (see generate).
IMAGE_OPTIONS = (
    {"imageConfig": {"aspectRatio": "1:1"}},
    {},
)


def refuses_options(text: str) -> bool:
    """An error 400 about the image options, not about the key or the prompt."""
    return any(word in text for word in ("image_config", "imageConfig", "response_format", "responseFormat",
                                         "aspect_ratio", "aspectRatio", "image_size", "imageSize"))


class PortraitError(Exception):
    """The portrait could not be made: the message says why, in Italian, for the TV."""


def api_key() -> str | None:
    return os.environ.get("GEMINI_API_KEY") or None


def model() -> str:
    return os.environ.get("LOCANDA_MODELLO_RITRATTI", DEFAULT_MODEL)


def price() -> float:
    return PRICE_PER_IMAGE.get(model(), 0.07)


# What to do with an image given with the request.
REFERENCE_FACE = "volto"       # a photo: the portrait must resemble that person
REFERENCE_DRAWING = "disegno"  # a drawing: redraw it in the house style, keeping it


def prompt(name: str, description: str, is_master: bool, reference: str | None,
           innkeeper: bool = False) -> str:
    who = description.strip() or name
    if innkeeper:
        who = f"{who}. They are the innkeeper of the inn, who greets the travellers and gives them their quests"
    elif is_master:
        who = f"{who}. They are the storyteller of the game, the dungeon master"
    text = f"{STYLE}\nThe character: {name}. {who}."
    if reference == REFERENCE_FACE:
        text += ("\nUse the attached photo only as a reference for the face: keep the person "
                 "recognisable, but draw them as the comic character described.")
    elif reference == REFERENCE_DRAWING:
        text += ("\nThe attached image is a drawing of this character made by a player. Redraw it "
                 "in the style above, keeping the same character: face, hair, clothes, colours, "
                 "pose and the details that make it theirs. Change the style, not the character.")
    return f"{text}\n{RULES}"


async def generate(id_campagna: str, name: str, description: str = "", photo: bytes | None = None,
                   photo_type: str = "image/jpeg", reference: str = REFERENCE_FACE) -> tuple[str, str]:
    """Asks Gemini for a portrait and saves it as a new version (see keep).

    Returns the slug of the name and the version."""
    if not api_key():
        raise PortraitError("Manca la chiave di Google per i ritratti: aggiungi GEMINI_API_KEY nel file .env.")
    key = key_for(name)
    if photo is not None and len(photo) > MAX_PHOTO_BYTES:
        raise PortraitError("La foto è troppo grande: al massimo sei megabyte.")
    who = {MASTER: "the master", INNKEEPER: "the innkeeper"}.get(key, name)
    parts = [{"text": prompt(who, description, key == MASTER,
                    reference if photo is not None else None, innkeeper=key == INNKEEPER)}]
    if photo is not None:
        parts.append({"inline_data": {"mime_type": photo_type, "data": base64.b64encode(photo).decode()}})
    image, mime = await request_image(parts)
    version = save(id_campagna, key, image, mime, draft=True)
    log.info("Ritratto creato per %s (%s), circa %.3f dollari.", name, model(), price())
    return key, version


async def request_image(parts: list[dict]) -> tuple[bytes, str]:
    """Sends a request to Gemini and returns the square image with its type.

    Shared with the pixel laboratory (app/pixel_lab.py), which has its own style."""
    # How to ask for a square image changes from model to model and from one API
    # version to the next, and a wrong option is refused with an error 400. So
    # we try the known ways in order, and as a last resort ask with no options
    # at all: the prompt already asks for a square, and the TV crops anyway.
    answer = None
    for options in IMAGE_OPTIONS:
        body = {"contents": [{"parts": parts}],
                "generationConfig": {"responseModalities": ["TEXT", "IMAGE"], **options}}
        answer = await ask_google(body)
        if not (answer.status_code == 400 and refuses_options(answer.text)):
            break
        log.info("Google non accetta queste opzioni dell'immagine, riprovo: %s", answer.text[:300])
    if answer.status_code != 200:
        log.warning("Ritratto non creato, Google ha risposto %s: %s", answer.status_code, answer.text[:500])
        raise PortraitError(f"Google ha risposto {answer.status_code}. Controlla la chiave e il nome del modello "
                            f"({model()}) nel file .env.")
    image, mime = first_image(answer.json())
    if image is None:
        # For example the safety filters refused the photo or the description.
        raise PortraitError("Google non ha restituito un'immagine: prova a cambiare la descrizione o la foto.")
    return image, mime


def first_image(payload: dict) -> tuple[bytes | None, str | None]:
    """The final image in Google's answer, skipping the drafts made while thinking."""
    for candidate in payload.get("candidates", []):
        for part in candidate.get("content", {}).get("parts", []):
            if part.get("thought"):
                continue  # a draft the model made while thinking, not the final image
            data = part.get("inlineData") or part.get("inline_data")
            if data and data.get("data"):
                return base64.b64decode(data["data"]), data.get("mimeType") or data.get("mime_type") or "image/png"
    return None, None


async def ask_google(body: dict, model_name: str | None = None) -> httpx.Response:
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            return await client.post(GEMINI_URL.format(model=model_name or model()), json=body,
                                     headers={"x-goog-api-key": api_key() or ""})
    except httpx.HTTPError as error:
        raise PortraitError(f"Google non risponde: {error}") from error


def key_for(name: str) -> str:
    key = MASTER if name == MASTER else slug(name)
    if not key:
        raise PortraitError("Serve un nome.")
    return key


def drafts_folder(id_campagna: str, key: str | None = None) -> Path:
    """Every image made for a character is kept here, one file per version.

    ritratti/bozze/<name>/<version>.png: the version is the moment it was made,
    in milliseconds, so the names sort from the oldest to the newest. Nothing
    is ever lost: each image was paid for, and the first one may be the best.
    The TV does not look for portraits here; a version becomes the portrait
    only when someone presses "Tieni questo".
    """
    where = folder(id_campagna) / "bozze"
    return where / key if key else where


def _migrate(id_campagna: str, key: str) -> None:
    """The drafts of the first version were one file per name: make it a version."""
    where = drafts_folder(id_campagna)
    if not where.is_dir():
        return
    for old in where.glob(f"{key}.*"):
        if old.is_file() and old.suffix.lower() in PORTRAIT_TYPES:
            target = drafts_folder(id_campagna, key)
            target.mkdir(parents=True, exist_ok=True)
            old.replace(target / f"{int(old.stat().st_mtime * 1000)}{old.suffix.lower()}")


def history(id_campagna: str, key: str) -> list[str]:
    """The versions of a character, newest first."""
    _migrate(id_campagna, key)
    where = drafts_folder(id_campagna, key)
    if not where.is_dir():
        return []
    found = [f.stem for f in where.iterdir() if f.is_file() and f.suffix.lower() in PORTRAIT_TYPES and f.stem.isdigit()]
    return sorted(found, key=int, reverse=True)


def version_file(id_campagna: str, key: str, version: str) -> Path | None:
    if not version.isdigit():
        return None
    where = drafts_folder(id_campagna, key)
    if not where.is_dir():
        return None
    return next((f for f in where.iterdir() if f.is_file() and f.stem == version
                 and f.suffix.lower() in PORTRAIT_TYPES), None)


def save(id_campagna: str, key: str, image: bytes, mime: str, draft: bool = False) -> str:
    """Saves an image. A draft is a new version in the history; returns its name.

    Without draft it becomes the portrait at once, replacing the old one.
    """
    extension = EXTENSIONS.get(mime, ".png")
    if draft:
        where = drafts_folder(id_campagna, key)
        where.mkdir(parents=True, exist_ok=True)
        version = str(time.time_ns() // 1_000_000)
        while (where / f"{version}{extension}").exists():
            version = str(int(version) + 1)
        (where / f"{version}{extension}").write_bytes(image)
        return version
    _replace_portrait(id_campagna, key, image, extension)
    return ""


def _replace_portrait(id_campagna: str, key: str, image: bytes, extension: str) -> None:
    final = folder(id_campagna)
    final.mkdir(parents=True, exist_ok=True)
    for old in final.glob(f"{key}.*"):
        if old.is_file() and old.suffix.lower() in PORTRAIT_TYPES:
            old.unlink()
    (final / f"{key}{extension}").write_bytes(image)


def keep(id_campagna: str, key: str, version: str | None = None) -> str:
    """A version becomes the portrait (the newest if none is named). It stays in
    the history too, so one can always go back to it. Returns the version kept."""
    chosen = version or next(iter(history(id_campagna, key)), None)
    source = version_file(id_campagna, key, chosen) if chosen else None
    if source is None:
        raise PortraitError("Non c'è nessuna versione da tenere: create prima il ritratto.")
    _replace_portrait(id_campagna, key, source.read_bytes(), source.suffix.lower())
    return chosen


def discard(id_campagna: str, key: str, version: str) -> None:
    """Throws away one version, only when someone asks for it."""
    source = version_file(id_campagna, key, version)
    if source is not None:
        source.unlink()
