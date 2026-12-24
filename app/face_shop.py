"""The Bottega dei Volti: a portrait for everyone, made from a phone or a tablet.

A person starts from a photo, from a drawing or from nothing, answers three
short questions by touching a choice, and Gemini draws the portrait in the
style of the Locanda (app/portraits.py). Claude does the small creative work:
it suggests the choices of the second and third question from the answer to the
first, and turns the answers into the description of the picture. If Claude is
missing, slow or refuses, the lists in this file take its place: the shop never
stops for it.

Each evening is a session with its own secret code and one spending limit for
everybody. The code opens the shop and nothing else of the Locanda (see LIBERI in
app/accesso.py). Every portrait belongs to a person (app/face_people.py), who
finds all of theirs on their own wall, whatever the session; the host sees all
the portraits of a session.

Files, outside Git: campagne/_bottega/<code>/session.json and
campagne/_bottega/<code>/<portrait>.<png|jpg|webp>. The photos people give are
never written on disk: they stay in memory until the portrait is done.

Every function that changes a session reads the file, changes it and writes it
with no await in between, and is called only from the event loop: so two phones
at the same moment cannot overwrite each other, nor pass the limit together.
"""

import asyncio
import base64
import json
import logging
import re
import secrets
import time
from pathlib import Path

import httpx

from app import campagne, portraits
from app.face_ideas import (AGES, COLOURS, DESCRIPTION_SCHEMA, DETAILS, FROM_PHOTO, LOOKS, MOODS,  # noqa: F401
                            QUESTION_SCHEMA, ROLES, SOURCES, TOUCHES, Ask, ask_claude, describe, first_question,
                            next_questions, pick, DEFAULT_LIMIT, MAX_LIMIT, MAX_WAITING)
from app.portrait_words import MARGIN
from app.portraits import PortraitError

log = logging.getLogger("locanda.bottega")

MAX_AT_ONCE = 3     # portraits Google draws at the same time
WAITING, READY, FAILED = "waiting", "ready", "failed"


# Sessions ---------------------------------------------------------------------

def root() -> Path:
    # The underscore keeps it apart: no campaign folder ever starts with one.
    return campagne.cartella_campagne() / "_bottega"


def folder(code: str) -> Path:
    """Only codes made by create(): no paths from outside."""
    if not re.fullmatch(r"[0-9a-f]{16}", code):
        raise LookupError("Bottega non trovata.")
    return root() / code


def read(code: str) -> dict:
    try:
        return json.loads((folder(code) / "session.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise LookupError("Bottega non trovata.") from None


def write(session: dict) -> None:
    where = folder(session["code"])
    where.mkdir(parents=True, exist_ok=True)
    # Written aside and then swapped in: an interruption never leaves half a file.
    temporary = where / "session.json.tmp"
    temporary.write_text(json.dumps(session, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(where / "session.json")


def create(name: str, limit: float) -> dict:
    # The code is the only key of a session on the internet: long and random. In
    # hexadecimal, because Windows does not tell capital letters apart in folders.
    session = {"code": secrets.token_hex(8), "name": name.strip()[:60] or "La Bottega dei Volti",
               "created": int(time.time()), "open": True, "limit": max(0.5, min(limit, MAX_LIMIT)),
               "spent": 0.0, "portraits": {}}
    write(session)
    return session


def sessions() -> list[dict]:
    """Every session, newest first."""
    if not root().is_dir():
        return []
    found = [read(f.parent.name) for f in root().glob("*/session.json")]
    return sorted(found, key=lambda s: s["created"], reverse=True)


def set_open(code: str, is_open: bool) -> dict:
    session = read(code)
    session["open"] = is_open
    write(session)
    return session


def portrait_cost() -> float:
    return round(portraits.price() * MARGIN, 4)


def portraits_left(session: dict) -> int:
    # The small addition is for the rounding of decimal numbers.
    return max(0, int((session["limit"] - session["spent"]) / portrait_cost() + 1e-6))


def add_cost(code: str, amount: float) -> None:
    session = read(code)
    session["spent"] = round(max(0.0, session["spent"] + amount), 6)
    write(session)


def _wall(portraits_found: list[tuple[str, dict]]) -> list[dict]:
    """The portraits as the pages need them, newest first."""
    return [{"id": key, **{k: p.get(k, "") for k in ("name", "title", "line", "state", "error")},
             "draft": p.get("draft", False)}
            for key, p in sorted(portraits_found, key=lambda item: int(item[0]), reverse=True)]


def whole_wall(session: dict) -> list[dict]:
    """Every portrait of a session, for the host."""
    return _wall(list(session["portraits"].items()))


def for_guests(session: dict, person: str | None) -> dict:
    """What a device sees: the wall of the person and whether one can still draw, not the bill."""
    mine = [(key, p) for s in sessions() for key, p in s["portraits"].items() if person and p.get("person") == person]
    # Portraits made before people had a wall belong to nobody: whoever recognises theirs takes it.
    unclaimed = [(key, p) for key, p in session["portraits"].items() if "person" not in p and p["state"] == READY]
    return {"name": session["name"], "open": session["open"], "left": portraits_left(session),
            "possible": portraits.api_key() is not None, "portraits": _wall(mine), "unclaimed": _wall(unclaimed)}


def find(code: str, portrait: str, person: str | None) -> str:
    """The session where a portrait is, if this person may see it: their own, or nobody's in this session."""
    here = read(code)
    if "person" not in here["portraits"].get(portrait, {"person": ""}):
        return code
    for session in [here, *sessions()]:
        if person and session["portraits"].get(portrait, {}).get("person") == person:
            return session["code"]
    raise LookupError("Ritratto non trovato.")


def claim(code: str, portrait: str, person: str) -> None:
    session = read(code)
    if "person" in session["portraits"].get(portrait, {"person": ""}):
        raise LookupError("Ritratto non trovato.")
    session["portraits"][portrait]["person"] = person
    write(session)


def change(code: str, portrait: str, person: str, **changes) -> None:
    """A new name, or in and out of the drafts: only for the owner, whatever the session of the portrait."""
    session = read(find(code, portrait, person))
    if session["portraits"][portrait].get("person") != person:
        raise LookupError("Ritratto non trovato.")
    session["portraits"][portrait].update(changes)
    write(session)


def rename_person(person: str, old: str, new: str) -> None:
    """The portraits that carried the old name of the person take the new one.

    The others keep theirs: it is the name of a character, chosen on purpose."""
    for session in sessions():
        theirs = [p for p in session["portraits"].values() if p.get("person") == person and p["name"] == old]
        for portrait in theirs:
            portrait["name"] = new
        if theirs:
            write(session)


def for_host(session: dict) -> dict:
    ready = sum(p["state"] == READY for p in session["portraits"].values())
    return {k: session[k] for k in ("code", "name", "created", "open", "limit", "spent")} | {
        "ready": ready, "left": portraits_left(session)}


def image_file(code: str, portrait: str) -> Path | None:
    if not portrait.isdigit():
        return None
    return next((f for f in folder(code).glob(f"{portrait}.*") if f.suffix in portraits.PORTRAIT_TYPES), None)


def remove(code: str, portrait: str) -> None:
    session = read(code)
    if session["portraits"].pop(portrait, None) is None:
        raise LookupError("Ritratto non trovato.")
    write(session)
    image = image_file(code, portrait)
    if image is not None:
        image.unlink()


def recover() -> None:
    """After a restart nobody is drawing any more: what was waiting has failed."""
    for session in sessions():
        waiting = [p for p in session["portraits"].values() if p["state"] == WAITING]
        for portrait in waiting:
            portrait.update(state=FAILED, error="La Locanda si è riavviata: chiedetelo di nuovo.")
        if waiting:
            write(session)


# Making the portrait ------------------------------------------------------------

_drawing: dict[asyncio.AbstractEventLoop, asyncio.Semaphore] = {}


def _turn() -> asyncio.Semaphore:
    """The queue in front of Google, one for the running server."""
    loop = asyncio.get_running_loop()
    if loop not in _drawing:
        _drawing.clear()  # a new loop means a new server (it happens only in the tests)
        _drawing[loop] = asyncio.Semaphore(MAX_AT_ONCE)
    return _drawing[loop]


def start(code: str, name: str, source: str, person: str, replaces: str = "") -> str:
    """Takes a place on the wall and its cost, before anything is paid for.

    The cost is set aside first and given back if nothing was drawn: this way ten
    phones pressing together cannot pass the limit, and neither can a restart.
    `replaces` is the portrait this one is a new attempt of: see set_aside."""
    session = read(code)
    if not session["open"]:
        raise PortraitError("La bottega è chiusa per stasera.")
    if not portraits.api_key():
        raise PortraitError("Manca la chiave di Google per i ritratti: aggiungi GEMINI_API_KEY nel file .env.")
    if portraits_left(session) < 1:
        raise PortraitError("I colori sono finiti: la bottega ha raggiunto il suo limite di spesa.")
    if sum(p["state"] == WAITING for p in session["portraits"].values()) >= MAX_WAITING:
        raise PortraitError("C'è la fila: aspettate che finisca qualche ritratto e riprovate.")
    key = str(time.time_ns() // 1_000_000)
    while key in session["portraits"]:
        key = str(int(key) + 1)
    session["portraits"][key] = {"name": name, "person": person, "title": "", "line": "", "source": source,
                                 "state": WAITING, "error": "", "replaces": replaces}
    session["spent"] = round(session["spent"] + portrait_cost(), 6)
    write(session)
    return key


def finish(code: str, key: str, changes: dict, refund: bool = False) -> None:
    session = read(code)
    if refund:
        session["spent"] = round(max(0.0, session["spent"] - portrait_cost()), 6)
    if key in session["portraits"]:  # the host may have removed it in the meantime
        session["portraits"][key].update(changes)
    write(session)


def set_aside(code: str, key: str) -> None:
    """The version a new portrait takes the place of goes to the drafts, now that the new one is there.

    Not before: if the new attempt fails, the old one is still in the gallery."""
    portrait = read(code)["portraits"].get(key, {})
    if portrait.get("replaces"):
        try:
            change(code, portrait["replaces"], portrait["person"], draft=True)
        except LookupError:
            pass  # removed by the host, or never theirs


def may_be_billed(error: BaseException) -> bool:
    """Whether Google may have drawn, and charged, although no image arrived.

    True when the line dropped after the request had left: better to count one
    portrait too many than to pass the limit."""
    cause = error.__cause__
    return isinstance(cause, httpx.HTTPError) and not isinstance(cause, (httpx.ConnectError, httpx.ConnectTimeout))


async def draw(code: str, key: str, name: str, source: str, answers: dict[str, str],
               image: bytes | None, image_type: str, ask: Ask | None) -> None:
    """The work behind a portrait. It never raises: the result is on the wall."""
    asked_google = False
    try:
        if source == "disegno":
            # The drawing already says who the character is: no questions, no Claude.
            card = {"title": "Dal disegno alla Locanda", "line": "", "description": ""}
            reference = portraits.REFERENCE_DRAWING
        else:
            card = await describe(answers, source, ask)
            reference = portraits.REFERENCE_FACE if source == "foto" else None
        parts = [{"text": portraits.prompt(name, card["description"], False, reference)}]
        if image is not None:
            parts.append({"inline_data": {"mime_type": image_type, "data": base64.b64encode(image).decode()}})
        async with _turn():
            asked_google = True
            picture, mime = await portraits.request_image(parts)
        if key not in read(code)["portraits"]:
            return  # removed while it was being drawn: paid for, but not wanted
        (folder(code) / f"{key}{portraits.EXTENSIONS.get(mime, '.png')}").write_bytes(picture)
        finish(code, key, {"state": READY, "title": card["title"], "line": card["line"]})
        set_aside(code, key)
    except PortraitError as error:
        finish(code, key, {"state": FAILED, "error": str(error)}, refund=not may_be_billed(error))
    except Exception:
        log.exception("Bottega: ritratto non riuscito")
        finish(code, key, {"state": FAILED, "error": "Qualcosa è andato storto: riprovate."}, refund=not asked_google)
