"""Who is who in the Bottega dei Volti: a name, a device, a wall of one's own.

No accounts and no passwords. A browser never tells a page which phone it runs
on, so the shop gives each device a long random code of its own, kept in a
cookie. The code stands for the device; behind it, here on the server, are the
people who said their name on it. A phone usually has one person, the tablet on
the table has many: one of them is the current one, and portraits go on that
person's wall.

People belong to the shop and not to a session: the wall is the same at the next
evening, from the same device.

File, outside Git: campagne/_bottega/people.json. As in app/face_shop.py, every
function reads, changes and writes with no await in between, and is called only
from the event loop.
"""

import json
import secrets
import time
from pathlib import Path

from app import campagne

MAX_NAME = 40
MAX_PEOPLE = 60   # on one device: a tablet at a big party


def path() -> Path:
    return campagne.cartella_campagne() / "_bottega" / "people.json"


def read() -> dict:
    try:
        return json.loads(path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"people": {}, "devices": {}}


def write(book: dict) -> None:
    path().parent.mkdir(parents=True, exist_ok=True)
    # Written aside and then swapped in: an interruption never leaves half a file.
    temporary = path().with_suffix(".tmp")
    temporary.write_text(json.dumps(book, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path())


def clean(name: str) -> str:
    return " ".join(name.split())[:MAX_NAME]


def _person(book: dict, key: str) -> dict:
    return {"id": key, "name": book["people"][key]["name"]}


def current(device: str | None) -> dict | None:
    """The person using this device now, or None if it never said a name."""
    book = read()
    known = book["devices"].get(device or "")
    return _person(book, known["current"]) if known else None


def on_device(device: str | None) -> list[dict]:
    """Everybody who said their name on this device."""
    book = read()
    known = book["devices"].get(device or "")
    return [_person(book, key) for key in known["people"]] if known else []


def enter(device: str | None, name: str) -> str:
    """Somebody says their name. Gives back the code of the device, new if it had none.

    The same name on the same device is the same person: whoever comes back to the
    tablet and writes it again finds their wall."""
    name = clean(name)
    if not name:
        raise ValueError("Scrivete un nome.")
    book = read()
    if device not in book["devices"]:
        # Only codes made here: a cookie with something else in it starts afresh.
        device = secrets.token_hex(16)
        book["devices"][device] = {"current": "", "people": []}
    known = book["devices"][device]
    same = next((k for k in known["people"] if book["people"][k]["name"].casefold() == name.casefold()), None)
    if same is None:
        if len(known["people"]) >= MAX_PEOPLE:
            raise ValueError("Su questo dispositivo ci sono già troppi nomi.")
        same = secrets.token_hex(8)
        book["people"][same] = {"name": name, "created": int(time.time())}
        known["people"].append(same)
    known["current"] = same
    write(book)
    return device


def choose(device: str | None, person: str) -> None:
    """The device passes to somebody who already used it."""
    book = read()
    known = book["devices"].get(device or "")
    if known is None or person not in known["people"]:
        raise LookupError("Persona non trovata su questo dispositivo.")
    known["current"] = person
    write(book)


def rename(person: str, name: str) -> str:
    """Changes the name and keeps the wall. Gives back the old name."""
    name = clean(name)
    if not name:
        raise ValueError("Scrivete un nome.")
    book = read()
    old = book["people"][person]["name"]
    book["people"][person]["name"] = name
    write(book)
    return old
