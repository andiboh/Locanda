"""A personal Bottega: a portrait shop that belongs to one person and learns their taste.

It does what the Bottega dei Volti does (app/face_shop.py: a photo, a drawing or
nothing, three questions, a portrait), with four differences:

- it has a key: one password for one person, and nothing opens without it;
- it can be redecorated by its owner: name, sign, colours, lettering, frames;
- it remembers what was offered, what was chosen and which portraits were kept,
  and Claude turns that into a few plain sentences about the owner's taste;
- it says so. The owner reads those sentences, corrects them, writes new ones,
  switches the memory off or wipes it. Nothing is recorded before they accept.

What was learned must not become a cage: in every question one choice is outside
the owner's taste on purpose, and the style chosen by the shop is sometimes a
new one. Otherwise the portraits would all end up looking the same.

Files, outside Git: campagne/_personali/<shop>/shop.db (SQLite) and
campagne/_personali/<shop>/ritratti/<portrait>.<png|jpg|webp>. One folder is the
whole shop: copying it to another computer moves everything. An optional
aspetto.css in the same folder restyles that shop alone.

The database is opened, used and closed inside plain functions with no await,
called only from the event loop: two requests never interleave halfway.
"""

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
import shutil
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app import campagne, face_shop, personal_ideas, portraits
from app.face_ideas import Ask, ask_claude
from app.face_shop import FAILED, READY, WAITING
from app.personal_ideas import (DEFAULT_LIMIT, DISCARDED, GARMENTS, KEPT, KINDS, LESSON_EVERY,  # noqa: F401
                                LESSON_INSTRUCTIONS, LESSON_PORTRAITS, LESSON_SCHEMA, LOOK_CHOICES, MAX_LIMIT,
                                MAX_TASTES, MAX_WAITING, MIN_PASSWORD, STYLES, check_kind, check_password,
                                clean_address, describe, first_look, prompt)
from app.portraits import PortraitError

log = logging.getLogger("locanda.personale")

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS portraits (
    id INTEGER PRIMARY KEY,            -- the moment it was asked for, in milliseconds
    name TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    line TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL,               -- waiting, ready, failed
    error TEXT NOT NULL DEFAULT '',
    verdict TEXT NOT NULL DEFAULT '',  -- kept, discarded, or empty: not judged yet
    -- What the shop learns from. Empty when the memory is off or was wiped.
    source TEXT NOT NULL DEFAULT '',
    style TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT ''    -- why it was discarded
);
CREATE TABLE IF NOT EXISTS choices (
    id INTEGER PRIMARY KEY,
    portrait INTEGER NOT NULL REFERENCES portraits(id) ON DELETE CASCADE,
    question TEXT NOT NULL,            -- role, mood, detail, style
    offered TEXT NOT NULL,             -- JSON list of the choices on screen
    chosen TEXT NOT NULL,              -- empty: "show me yourself"
    how TEXT NOT NULL                  -- choice, outside, own, surprise
);
CREATE TABLE IF NOT EXISTS tastes (
    id INTEGER PRIMARY KEY,
    text TEXT NOT NULL,
    state TEXT NOT NULL                -- learned, mine (written by the owner), refused
);
CREATE TABLE IF NOT EXISTS look_changes (created INTEGER NOT NULL, look TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS wishes (
    id INTEGER PRIMARY KEY, created INTEGER NOT NULL, text TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0, reply TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS costs (
    id INTEGER PRIMARY KEY, month TEXT NOT NULL, what TEXT NOT NULL, amount REAL NOT NULL
);
"""

def kind_of(shop: str) -> str:
    with database(shop) as db:
        return get(db, "kind", "bottega")


# The folder and the database --------------------------------------------------

def root() -> Path:
    # The underscore keeps it apart: no campaign folder ever starts with one.
    return campagne.cartella_campagne() / "_personali"


_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")


def folder(shop: str) -> Path:
    """Only names that slug() could have made: no paths from outside."""
    if not _NAME.fullmatch(shop):
        raise LookupError("Bottega non trovata.")
    return root() / shop


@contextmanager
def database(shop: str) -> Iterator[sqlite3.Connection]:
    """The shop's database, saved at the end or left untouched after an error."""
    path = folder(shop) / "shop.db"
    if not path.is_file():  # sqlite3 would happily create an empty one
        raise LookupError("Bottega non trovata.")
    db = sqlite3.connect(path)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        # Without this, SQLite only marks deleted rows as free space and the words
        # stay readable in the file. "Forget everything" must mean it.
        db.execute("PRAGMA secure_delete = ON")
        with db:
            yield db
    finally:
        db.close()


def get(db: sqlite3.Connection, key: str, default=None):
    row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return default if row is None else json.loads(row["value"])


def put(db: sqlite3.Connection, key: str, value) -> None:
    db.execute("INSERT INTO settings VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
               (key, json.dumps(value, ensure_ascii=False)))


def shops() -> list[str]:
    if not root().is_dir():
        return []
    return sorted(f.parent.name for f in root().glob("*/shop.db") if _NAME.fullmatch(f.parent.name))


# Internet address -> shop, for the door in app/personal_routes.py. Kept in memory
# because it is looked at for every single request of the server.
addresses: dict[str, str] = {}


def load_addresses() -> None:
    addresses.clear()
    for shop in shops():
        with database(shop) as db:
            if address := get(db, "address", ""):
                addresses[address] = shop


def create(owner: str, keeper: str, password: str, limit: float, address: str = "",
           kind: str = "bottega") -> str:
    owner = " ".join(owner.split())[:40]
    shop = campagne.da_nome_a_id(owner)
    if not shop:
        raise ValueError("Serve il nome di chi avrà la bottega.")
    check_password(password)
    check_kind(kind)
    address = clean_address(address)
    where = folder(shop)
    if (where / "shop.db").exists():
        raise ValueError(f"{KINDS[kind]['name'].format(owner=owner)}: c'è già un posto con questo nome.")
    (where / "ritratti").mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(where / "shop.db")
    try:
        db.executescript(SCHEMA)
    finally:
        db.close()
    with database(shop) as db:
        put(db, "owner", owner)
        put(db, "keeper", " ".join(keeper.split())[:40] or "chi l'ha costruita")
        put(db, "kind", kind)
        put(db, "look", first_look(kind, owner))
        put(db, "learning", False)   # until the owner has read what it means
        put(db, "welcomed", False)
        put(db, "memory", 0)         # grows every time the memory is wiped
        put(db, "judged", 0)         # judgements since the last lesson
    update(shop, password=password, limit=limit, address=address)
    return shop


def update(shop: str, password: str | None = None, limit: float | None = None, address: str | None = None,
           kind: str | None = None) -> None:
    """What the keeper can change from outside."""
    if password is not None:
        check_password(password)
    if kind is not None:
        check_kind(kind)
    if address is not None:
        address = clean_address(address)
        if address and addresses.get(address, shop) != shop:
            raise ValueError("Questo indirizzo è già di un'altra bottega.")
    with database(shop) as db:
        if password is not None:
            salt = secrets.token_bytes(16)
            put(db, "password", {"salt": salt.hex(), "hash": _hash(password, salt)})
            put(db, "token", secrets.token_hex(32))  # a new password closes every open door
        if kind is not None and kind != (before := get(db, "kind", "bottega")):
            owner, look = get(db, "owner"), get(db, "look")
            # Only what is still as it was at the start: the owner's own choices stay.
            old, new = first_look(before, owner), first_look(kind, owner)
            put(db, "look", {key: new[key] if value == old[key] else value for key, value in look.items()})
            put(db, "kind", kind)
        if limit is not None:
            put(db, "limit", max(0.5, min(limit, MAX_LIMIT)))
        if address is not None:
            put(db, "address", address)
    if address is not None:
        load_addresses()


def delete(shop: str, owner: str) -> None:
    """The whole place, for good: portraits, memory, wishes, costs.

    The name must be written by hand: here a wrong touch cannot be undone."""
    with database(shop) as db:
        real = get(db, "owner")
    if " ".join(owner.split()).casefold() != real.casefold():
        raise ValueError(f"Per eliminarlo scrivi il nome giusto: {real}.")
    # First aside, in one step, then away. Windows refuses to move a folder with a
    # file in use: then nothing has been touched yet, and it can be tried again.
    aside = root() / f".eliminata-{secrets.token_hex(4)}"
    try:
        folder(shop).rename(aside)
    except OSError as error:
        raise ValueError("Un file è in uso: riprova tra un momento.") from error
    load_addresses()
    _wrong.pop(shop, None)
    shutil.rmtree(aside, ignore_errors=True)
    if aside.exists():
        log.warning("Bottega personale: restano dei file da cancellare a mano in %s", aside)


def recover() -> None:
    """At start: the addresses, and portraits nobody is drawing any more."""
    load_addresses()
    for shop in shops():
        with database(shop) as db:
            db.execute("UPDATE portraits SET state = ?, error = ? WHERE state = ?",
                       (FAILED, "Il pittore è stato interrotto: chiedilo di nuovo.", WAITING))


# The key ------------------------------------------------------------------------

def _hash(password: str, salt: bytes) -> str:
    # scrypt is slow on purpose: whoever steals the file cannot try millions of words.
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1).hex()


MAX_ATTEMPTS, ATTEMPTS_SECONDS = 10, 600
_wrong: dict[str, list[float]] = {}


def enter(shop: str, password: str) -> str | None:
    """The token for the cookie, or None if the password is wrong.

    Too many mistakes close the door for a while to everyone who is still
    outside. Whoever already has the cookie does not notice."""
    recent = [t for t in _wrong.get(shop, []) if time.monotonic() - t < ATTEMPTS_SECONDS]
    _wrong[shop] = recent
    if len(recent) >= MAX_ATTEMPTS:
        raise PermissionError("Troppi tentativi: riprova tra dieci minuti.")
    with database(shop) as db:
        saved, token = get(db, "password"), get(db, "token")
    if hmac.compare_digest(_hash(password, bytes.fromhex(saved["salt"])), saved["hash"]):
        _wrong.pop(shop, None)
        return token
    recent.append(time.monotonic())
    return None


def has_key(shop: str, token: str | None) -> bool:
    with database(shop) as db:
        return token is not None and hmac.compare_digest(token.encode(), get(db, "token").encode())


# Money --------------------------------------------------------------------------

def _month() -> str:
    return time.strftime("%Y-%m")


def spent(db: sqlite3.Connection) -> float:
    return db.execute("SELECT COALESCE(SUM(amount), 0) FROM costs WHERE month = ?", (_month(),)).fetchone()[0]


def _left(db: sqlite3.Connection) -> int:
    # The small addition is for the rounding of decimal numbers.
    return max(0, int((get(db, "limit") - spent(db)) / face_shop.portrait_cost() + 1e-6))


def portraits_left(shop: str) -> int:
    with database(shop) as db:
        return _left(db)


def add_cost(shop: str, what: str, amount: float) -> None:
    if amount > 0:
        with database(shop) as db:
            db.execute("INSERT INTO costs (month, what, amount) VALUES (?, ?, ?)", (_month(), what, amount))


# What the pages see ---------------------------------------------------------------

def for_owner(shop: str) -> dict:
    with database(shop) as db:
        rows = db.execute("SELECT id, name, title, line, state, error, verdict FROM portraits ORDER BY id DESC")
        return {"owner": get(db, "owner"), "kind": get(db, "kind", "bottega"), "keeper": get(db, "keeper"), "look": get(db, "look"),
                "welcomed": get(db, "welcomed"), "learning": get(db, "learning"),
                "left": _left(db), "possible": portraits.api_key() is not None,
                # As text: the numbers are too long to be trusted to every reader of JSON.
                "portraits": [{**dict(row), "id": str(row["id"])} for row in rows]}


def for_keeper(shop: str) -> dict:
    """The practical side only: the portraits and the taste are the owner's business."""
    with database(shop) as db:
        ready = db.execute("SELECT COUNT(*) FROM portraits WHERE state = ?", (READY,)).fetchone()[0]
        return {"shop": shop, "owner": get(db, "owner"), "kind": get(db, "kind", "bottega"),
                "title": get(db, "look")["name"], "address": get(db, "address", ""), "limit": get(db, "limit"),
                "spent": round(spent(db), 4), "ready": ready, "wishes": _wishes(db)}


def set_look(shop: str, wanted: dict) -> dict:
    """The new decoration. What is missing or unknown stays as it was."""
    with database(shop) as db:
        look = personal_ideas.redecorated(get(db, "look"), wanted)
        put(db, "look", look)
        if get(db, "learning"):  # colours and shapes say something about taste too
            db.execute("INSERT INTO look_changes VALUES (?, ?)", (int(time.time()), json.dumps(look, ensure_ascii=False)))
        return look


def custom_css(shop: str) -> str:
    """A restyling made for this shop alone, kept in its folder and out of Git."""
    try:
        return (folder(shop) / "aspetto.css").read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def _wishes(db: sqlite3.Connection) -> list[dict]:
    return [{**dict(row), "done": bool(row["done"])} for row in db.execute("SELECT * FROM wishes ORDER BY id DESC")]


def wishes(shop: str) -> list[dict]:
    with database(shop) as db:
        return _wishes(db)


def add_wish(shop: str, text: str) -> None:
    text = text.strip()[:1000]
    if not text:
        raise ValueError("Scrivi prima che cosa vorresti.")
    with database(shop) as db:
        db.execute("INSERT INTO wishes (created, text) VALUES (?, ?)", (int(time.time()), text))


def answer_wish(shop: str, wish: int, done: bool, reply: str) -> None:
    with database(shop) as db:
        if not db.execute("UPDATE wishes SET done = ?, reply = ? WHERE id = ?",
                          (done, reply.strip()[:500], wish)).rowcount:
            raise LookupError("Richiesta non trovata.")


def image_file(shop: str, portrait: str) -> Path | None:
    if not re.fullmatch(r"[0-9]+", portrait):
        return None
    return next((f for f in (folder(shop) / "ritratti").glob(f"{portrait}.*")
                 if f.suffix in portraits.PORTRAIT_TYPES), None)


def remove(shop: str, portrait: str) -> None:
    """The portrait, its image and what was learned from it directly."""
    with database(shop) as db:
        if not re.fullmatch(r"[0-9]{1,18}", portrait) or not db.execute(
                "DELETE FROM portraits WHERE id = ?", (int(portrait),)).rowcount:
            raise LookupError("Ritratto non trovato.")
    image = image_file(shop, portrait)
    if image is not None:
        image.unlink()


# The memory -----------------------------------------------------------------------

def welcome(shop: str, learning: bool) -> None:
    with database(shop) as db:
        put(db, "welcomed", True)
        put(db, "learning", learning)


def set_learning(shop: str, on: bool) -> None:
    with database(shop) as db:
        put(db, "learning", on)


def tastes(shop: str) -> dict:
    """What the owner reads on the page of the memory."""
    with database(shop) as db:
        rows = db.execute("SELECT id, text, state FROM tastes WHERE state != 'refused' ORDER BY state DESC, id")
        styles = db.execute("SELECT style, SUM(verdict = 'kept') AS kept, SUM(verdict = 'discarded') AS discarded "
                            "FROM portraits WHERE style != '' AND verdict != '' GROUP BY style "
                            "ORDER BY kept DESC, discarded")
        return {"learning": get(db, "learning"),
                "tastes": [dict(row) for row in rows],
                "styles": [{"text": STYLES[row["style"]][1], "kept": row["kept"], "discarded": row["discarded"]}
                           for row in styles if row["style"] in STYLES],
                "choices": db.execute("SELECT COUNT(*) FROM choices").fetchone()[0],
                "judged": db.execute("SELECT COUNT(*) FROM portraits WHERE verdict != '' AND style != ''").fetchone()[0]}


def add_taste(shop: str, text: str) -> None:
    text = " ".join(text.split())[:160]
    if not text:
        raise ValueError("Scrivi prima un tuo gusto.")
    with database(shop) as db:
        if db.execute("SELECT COUNT(*) FROM tastes WHERE state = 'mine'").fetchone()[0] >= MAX_TASTES:
            raise ValueError("Sono già tanti: cancellane uno prima di aggiungerne un altro.")
        db.execute("INSERT INTO tastes (text, state) VALUES (?, 'mine')", (text,))


def remove_taste(shop: str, taste: int) -> None:
    """A sentence of the owner goes away. One learned by Claude is remembered as
    wrong, or the next lesson would learn it again from the same portraits."""
    with database(shop) as db:
        db.execute("DELETE FROM tastes WHERE id = ? AND state = 'mine'", (taste,))
        db.execute("UPDATE tastes SET state = 'refused' WHERE id = ? AND state = 'learned'", (taste,))
        put(db, "ideas", [])  # they were written with that taste in mind


def forget(shop: str) -> None:
    """Wipes the memory. The portraits stay on the wall, without what they taught."""
    with database(shop) as db:
        for table in ("choices", "tastes", "look_changes"):
            db.execute(f"DELETE FROM {table}")
        db.execute("UPDATE portraits SET source = '', style = '', description = '', reason = ''")
        put(db, "ideas", [])
        put(db, "judged", 0)
        # Work already on its way (a portrait, a lesson) carries the old number:
        # when it comes back it finds a new one and leaves nothing behind.
        put(db, "memory", get(db, "memory") + 1)


def export(shop: str) -> dict:
    """Everything the shop knows, for its owner to download."""
    with database(shop) as db:
        tables = {name: [dict(row) for row in db.execute(f"SELECT * FROM {name}")]
                  for name in ("portraits", "choices", "tastes", "look_changes", "wishes", "costs")}
        return {"owner": get(db, "owner"), "look": get(db, "look"), "ideas": get(db, "ideas", []), **tables}


def _known_tastes(shop: str) -> list[str]:
    """The taste to use now: none while the memory is off."""
    with database(shop) as db:
        if not get(db, "learning"):
            return []
        return [row["text"] for row in db.execute("SELECT text FROM tastes WHERE state != 'refused' ORDER BY state DESC, id")]


def judge(shop: str, portrait: str, verdict: str, reason: str = "") -> bool:
    """Kept or discarded. Returns whether it is time for a lesson."""
    if verdict not in (KEPT, DISCARDED):
        raise ValueError("Giudizio sconosciuto.")
    with database(shop) as db:
        learning = get(db, "learning")
        if not re.fullmatch(r"[0-9]{1,18}", portrait) or not db.execute(
                "UPDATE portraits SET verdict = ?, reason = ? WHERE id = ? AND state = ?",
                (verdict, reason.strip()[:120] if learning and verdict == DISCARDED else "", int(portrait), READY)).rowcount:
            raise LookupError("Ritratto non trovato.")
        if not learning:
            return False
        judged = get(db, "judged") + 1
        put(db, "judged", 0 if judged >= LESSON_EVERY else judged)
        return judged >= LESSON_EVERY


async def learn(shop: str, ask: Ask | None) -> None:
    """Claude reads the judged portraits and writes the taste again from the start.

    From the start, and not as additions: a taste that no longer shows in the
    choices disappears by itself."""
    try:
        with database(shop) as db:
            memory = get(db, "memory")
            judged = db.execute("SELECT * FROM portraits WHERE verdict != '' AND style != '' ORDER BY id DESC LIMIT ?",
                                (LESSON_PORTRAITS,)).fetchall()
            request = personal_ideas.lesson_request(
                [{**dict(row), "choices": [{**dict(c), "offered": json.loads(c["offered"])} for c in db.execute(
                    "SELECT * FROM choices WHERE portrait = ? ORDER BY id", (row["id"],))]} for row in judged],
                [dict(row) for row in db.execute("SELECT text, state FROM tastes")])
        if not judged:
            return
        answer = await ask_claude(ask, LESSON_INSTRUCTIONS, request, LESSON_SCHEMA)
        if answer is None:
            return
        with database(shop) as db:
            if get(db, "memory") != memory or not get(db, "learning"):
                return  # wiped or switched off while Claude was reading
            known = {r["text"].casefold() for r in db.execute("SELECT text FROM tastes WHERE state != 'learned'")}
            db.execute("DELETE FROM tastes WHERE state = 'learned'")
            tastes, ideas = personal_ideas.lesson_learned(answer)
            for text in tastes:
                if text.casefold() not in known:
                    db.execute("INSERT INTO tastes (text, state) VALUES (?, 'learned')", (text,))
            put(db, "ideas", ideas)
    except Exception:
        log.exception("Bottega personale: lezione non riuscita")


# The questions ----------------------------------------------------------------------

def first_question(shop: str) -> dict:
    with database(shop) as db:
        return personal_ideas.first_question(get(db, "ideas", []) if get(db, "learning") else [])


async def next_questions(shop: str, role: str, ask: Ask | None) -> list[dict]:
    return await personal_ideas.next_questions(role, _known_tastes(shop), kind_of(shop) == "atelier", ask)


def _style_scores(shop: str) -> dict[str, int]:
    with database(shop) as db:
        if not get(db, "learning"):
            return {}
        return {row["style"]: row["score"] for row in db.execute(
            "SELECT style, SUM(CASE verdict WHEN 'kept' THEN 1 WHEN 'discarded' THEN -1 ELSE 0 END) AS score "
            "FROM portraits WHERE style != '' GROUP BY style")}


def style_question(shop: str) -> dict:
    return personal_ideas.style_question(_style_scores(shop))


def choose_style(shop: str) -> str:
    return personal_ideas.choose_style(_style_scores(shop))


# The portrait ------------------------------------------------------------------------

def start(shop: str, name: str, source: str, style: str, trail: list[dict]) -> str:
    """Takes a place on the wall and its cost, before anything is paid for (see face_shop.start)."""
    if not portraits.api_key():
        raise PortraitError("Il pittore non è ancora arrivato: manca la chiave di Google sul server.")
    with database(shop) as db:
        if _left(db) < 1:
            raise PortraitError("I colori di questo mese sono finiti: tornano il primo del mese prossimo.")
        if db.execute("SELECT COUNT(*) FROM portraits WHERE state = ?", (WAITING,)).fetchone()[0] >= MAX_WAITING:
            raise PortraitError("Il pittore ha già le mani piene: aspetta che finisca un ritratto e riprova.")
        newest = db.execute("SELECT COALESCE(MAX(id), 0) FROM portraits").fetchone()[0]
        key = max(time.time_ns() // 1_000_000, newest + 1)
        learning = get(db, "learning")
        db.execute("INSERT INTO portraits (id, name, state, source, style) VALUES (?, ?, ?, ?, ?)",
                   (key, name, WAITING, source if learning else "", style if learning else ""))
        db.execute("INSERT INTO costs (month, what, amount) VALUES (?, ?, ?)",
                   (_month(), f"ritratto {key}", face_shop.portrait_cost()))
        if learning:
            db.executemany("INSERT INTO choices (portrait, question, offered, chosen, how) VALUES (?, ?, ?, ?, ?)",
                           [(key, c["question"], json.dumps(c["offered"], ensure_ascii=False), c["chosen"], c["how"])
                            for c in trail])
    return str(key)


def finish(shop: str, key: str, state: str, error: str = "", card: dict | None = None,
           memory: int | None = None, refund: bool = False) -> None:
    if not (folder(shop) / "shop.db").is_file():
        return  # deleted while the portrait was being drawn
    card = card or {}
    with database(shop) as db:
        if refund:
            db.execute("DELETE FROM costs WHERE what = ?", (f"ritratto {key}",))
        db.execute("UPDATE portraits SET state = ?, error = ?, title = ?, line = ? WHERE id = ?",
                   (state, error, card.get("title", ""), card.get("line", ""), int(key)))
        if card and get(db, "learning") and get(db, "memory") == memory:
            db.execute("UPDATE portraits SET description = ? WHERE id = ? AND style != ''", (card["description"], int(key)))


def _exists(shop: str, key: str) -> bool:
    if not (folder(shop) / "shop.db").is_file():
        return False
    with database(shop) as db:
        return db.execute("SELECT 1 FROM portraits WHERE id = ?", (int(key),)).fetchone() is not None


async def draw(shop: str, key: str, name: str, source: str, style: str, answers: dict[str, str],
               image: bytes | None, image_type: str, ask: Ask | None) -> None:
    """The work behind a portrait. It never raises: the result is on the wall."""
    asked_google = False
    try:
        with database(shop) as db:
            memory = get(db, "memory")
        if source == "disegno":
            # The drawing already says who the character is: no questions, no Claude.
            card = {"title": "Dal tuo disegno", "line": "", "description": ""}
        else:
            card = await describe(answers, source, style, _known_tastes(shop), ask, kind_of(shop) == "atelier")
        parts = [{"text": prompt(name, card["description"], source, style)}]
        if image is not None:
            parts.append({"inline_data": {"mime_type": image_type, "data": base64.b64encode(image).decode()}})
        async with face_shop._turn():  # one queue in front of Google for the whole server
            asked_google = True
            picture, mime = await portraits.request_image(parts)
        if not _exists(shop, key):
            return  # removed while it was being drawn: paid for, but not wanted
        (folder(shop) / "ritratti" / f"{key}{portraits.EXTENSIONS.get(mime, '.png')}").write_bytes(picture)
        finish(shop, key, READY, card=card, memory=memory)
    except PortraitError as error:
        finish(shop, key, FAILED, str(error), refund=not face_shop.may_be_billed(error))
    except asyncio.CancelledError:
        raise  # the server is closing: recover() tidies up at the next start
    except Exception:
        log.exception("Bottega personale: ritratto non riuscito")
        finish(shop, key, FAILED, "Qualcosa è andato storto: riprova.", refund=not asked_google)
