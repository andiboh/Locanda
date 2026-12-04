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

STYLE = (
    "A square comic book portrait, bust from the chest up, facing the viewer, in the style of a "
    "classic American superhero comic: bold black ink outlines, flat bright colours with cel "
    "shading, a little halftone dot texture, a simple plain coloured background. Friendly and "
    "warm, suitable for a family game night with small children: nothing scary or violent. "
    "No text, no letters, no speech balloons, no frame."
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


def prompt(name: str, description: str, is_master: bool, with_photo: bool) -> str:
    who = description.strip() or name
    if is_master:
        who = f"{who}. They are the storyteller of the game, the dungeon master"
    text = f"{STYLE}\nThe character: {name}. {who}."
    if with_photo:
        text += ("\nUse the attached photo only as a reference for the face: keep the person "
                 "recognisable, but draw them as the comic character described.")
    return text


async def generate(id_campagna: str, name: str, description: str = "", photo: bytes | None = None,
                   photo_type: str = "image/jpeg") -> str:
    """Asks Gemini for a portrait and saves it in ritratti/. Returns the slug."""
    if not api_key():
        raise PortraitError("Manca la chiave di Google per i ritratti: aggiungi GEMINI_API_KEY nel file .env.")
    key = MASTER if name == MASTER else slug(name)
    if not key:
        raise PortraitError("Serve un nome.")
    if photo is not None and len(photo) > MAX_PHOTO_BYTES:
        raise PortraitError("La foto è troppo grande: al massimo sei megabyte.")
    parts = [{"text": prompt(name if key != MASTER else "the master", description, key == MASTER, photo is not None)}]
    if photo is not None:
        parts.append({"inline_data": {"mime_type": photo_type, "data": base64.b64encode(photo).decode()}})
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
    image, mime = None, None
    for candidate in answer.json().get("candidates", []):
        for part in candidate.get("content", {}).get("parts", []):
            if part.get("thought"):
                continue  # a draft the model made while thinking, not the final image
            data = part.get("inlineData") or part.get("inline_data")
            if data and data.get("data"):
                image = base64.b64decode(data["data"])
                mime = data.get("mimeType") or data.get("mime_type") or "image/png"
                break
        if image:
            break
    if image is None:
        # For example the safety filters refused the photo or the description.
        raise PortraitError("Google non ha restituito un'immagine: prova a cambiare la descrizione o la foto.")
    save(id_campagna, key, image, mime)
    log.info("Ritratto creato per %s (%s), circa %.3f dollari.", name, model(), price())
    return key


async def ask_google(body: dict) -> httpx.Response:
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            return await client.post(GEMINI_URL.format(model=model()), json=body,
                                     headers={"x-goog-api-key": api_key() or ""})
    except httpx.HTTPError as error:
        raise PortraitError(f"Google non risponde: {error}") from error


def save(id_campagna: str, key: str, image: bytes, mime: str) -> None:
    """Saves the image as ritratti/<key>.<ext>, removing the old one with another extension."""
    where = folder(id_campagna)
    where.mkdir(parents=True, exist_ok=True)
    for old in where.glob(f"{key}.*"):
        if old.suffix.lower() in PORTRAIT_TYPES:
            old.unlink()
    (where / f"{key}{EXTENSIONS.get(mime, '.png')}").write_bytes(image)
