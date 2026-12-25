"""The archive: every subject, every version, every style, and what they cost.

Files, outside Git, under campagne/_viandante/:

    factory.json                        the styles, the monthly limit, the spending
    subjects/<key>/subject.json         one character, enemy or place
    subjects/<key>/originals/<v>.<ext>  what Google (or an upload) gave, untouched
    subjects/<key>/ready/<v>.webp       the same picture as the game wants it
    catalogue.json                      the pictures in use, for programs

catalogue.json is written again at every change. It is made for whoever comes
later without knowing this code, an agent above all: it explains itself, says
in words what every picture shows, and points at the files.

A version is never deleted, only set aside: each one was paid for.

Every function that changes a file reads it, changes it and writes it with no
await in between, and runs only in the event loop: two requests at the same
moment cannot overwrite each other, nor pass the limit together.
"""

import io
import json
import logging
import time
import zipfile
from datetime import date
from pathlib import Path

from app.viandante import bridge, rules
from app.viandante.bridge import FactoryError

log = logging.getLogger("locanda.viandante")

# We count one dollar as one euro and add a margin, for taxes and for the words
# and pictures that travel with a request: the real bill should stay below.
MARGIN = 1.2
DEFAULT_LIMIT, MAX_LIMIT = 3.0, 50.0
WAITING, READY, FAILED = "waiting", "ready", "failed"
STARTERS = Path(__file__).resolve().parent / "starters.json"

ABOUT = (
    "Pictures of the game 'Le avventure del viandante', made by the image factory in app/viandante. Each subject is a "
    "character (personaggio), an enemy (nemico) or a place (ambiente); 'description' and 'tags' say what it is. "
    "'pictures' lists the version in use of each part. Figures: transparent WebP cropped to the figure, feet on the "
    "lower edge at 'anchor' (0 left, 1 right); all the poses of a figure share the same scale, so draw them at the same "
    "ratio of pixels. Places: 16:9 layers to lay exactly one over the other, in the order sfondo, terreno, (figures), "
    "primo-piano, fogliame; 'insieme' is the whole place in one picture; feet go at 'ground_line' of the height. "
    "'marks' are points someone marked on a picture: centre x and y and radius r, as shares of the width (x, r) and "
    "of the height (y). 'style' is the key of a style in 'styles'."
)


def _read(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Written aside and then swapped in: an interruption never leaves half a file.
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def new_id(taken) -> str:
    """The moment in milliseconds: versions sort from the oldest to the newest."""
    key = str(time.time_ns() // 1_000_000)
    while key in taken:
        key = str(int(key) + 1)
    return key


# The factory: styles and money ------------------------------------------------

def factory() -> dict:
    return _read(bridge.data_folder() / "factory.json") or {
        "limit": DEFAULT_LIMIT, "spent": {}, "style": "1", "styles": {"1": {"text": rules.FIRST_STYLE, "model": None}}}


def save_factory(data: dict) -> None:
    _write(bridge.data_folder() / "factory.json", data)


def set_style(text: str, model: dict | None) -> None:
    """A changed style is a new one: the pictures already made keep the name of theirs."""
    data = factory()
    text = " ".join(text.split())[:2000]
    if not text:
        raise FactoryError("Descrivi lo stile con qualche parola.")
    if model is not None and version(read(model["subject"]), model["version"])["state"] != READY:
        raise FactoryError("Questa immagine non è pronta.")
    wanted = {"text": text, "model": model}
    # Going back to a style already used finds that one again.
    same = next((key for key, style in data["styles"].items() if style == wanted), None)
    data["style"] = same or str(max(map(int, data["styles"])) + 1)
    data["styles"][data["style"]] = wanted
    save_factory(data)
    write_catalogue()


def cost(kind: str) -> float:
    return round(bridge.price(large=kind == rules.PLACE) * MARGIN, 4)


def month() -> str:
    return date.today().strftime("%Y-%m")


def left() -> float:
    data = factory()
    return max(0.0, round(data["limit"] - data["spent"].get(month(), 0.0), 4))


def spend(amount: float, when: str | None = None) -> None:
    data = factory()
    when = when or month()
    data["spent"][when] = round(max(0.0, data["spent"].get(when, 0.0) + amount), 4)
    save_factory(data)


def set_limit(limit: float) -> None:
    data = factory()
    data["limit"] = round(max(0.0, min(limit, MAX_LIMIT)), 2)
    save_factory(data)


# Subjects ---------------------------------------------------------------------

def folder(key: str) -> Path:
    """Only keys that are already safe names: no paths from outside."""
    if not key or bridge.slug(key) != key:
        raise LookupError("Soggetto non trovato.")
    return bridge.data_folder() / "subjects" / key


def read(key: str) -> dict:
    found = _read(folder(key) / "subject.json")
    if found is None:
        raise LookupError("Soggetto non trovato.")
    return found


def save(subject: dict) -> None:
    _write(folder(subject["key"]) / "subject.json", subject)
    write_catalogue()


def subjects() -> list[dict]:
    found = [_read(f) for f in (bridge.data_folder() / "subjects").glob("*/subject.json")]
    return sorted(found, key=lambda s: s["created"])


def _tags(tags: list[str]) -> list[str]:
    return list(dict.fromkeys(t for t in (" ".join(t.lower().split())[:40] for t in tags) if t))[:20]


def _description(text: str) -> str:
    text = " ".join(text.split())[:2000]
    if not text:
        raise FactoryError("Descrivi che cosa si vede: bastano due righe.")
    return text


def create(name: str, kind: str, description: str, tags: list[str], parts: dict | None = None) -> dict:
    name = " ".join(name.split())[:60]
    key = bridge.slug(name)
    if not key or kind not in rules.KINDS:
        raise FactoryError("Servono un nome e un tipo.")
    if (folder(key) / "subject.json").exists():
        raise FactoryError(f"«{name}» c'è già nell'archivio.")
    subject = {"key": key, "name": name, "kind": kind, "description": _description(description), "tags": _tags(tags),
               "created": int(time.time()), "key_colour": rules.key_colour(kind, description),
               "parts": parts or rules.parts_of(kind), "in_use": {}, "versions": {}}
    save(subject)
    return subject


def edit(key: str, name: str, description: str, tags: list[str]) -> dict:
    """The key never changes: files and games refer to it."""
    subject = read(key)
    subject.update(name=" ".join(name.split())[:60] or subject["name"], description=_description(description),
                   tags=_tags(tags), key_colour=rules.key_colour(subject["kind"], description))
    save(subject)
    return subject


def add_part(key: str, label: str, words: str) -> dict:
    """A pose only this subject has."""
    subject = read(key)
    label, words = " ".join(label.split())[:40], " ".join(words.split())[:400]
    part = bridge.slug(label)
    if subject["kind"] == rules.PLACE:
        raise FactoryError("Gli strati di un ambiente sono fissi.")
    if not part or not words:
        raise FactoryError("Servono il nome della posa e che cosa si vede.")
    if part in subject["parts"]:
        raise FactoryError("Questa posa c'è già.")
    subject["parts"][part] = {"label": label, "words": words}
    save(subject)
    return subject


def set_gesture(key: str, part: str, words: str) -> None:
    """How a person wants the body in a pose. It holds for every picture of it from now on."""
    subject = read(key)
    subject["parts"][part]["gesture"] = words
    save(subject)


def remove(key: str) -> None:
    """Only a subject with nothing in it, made by mistake."""
    subject = read(key)
    if subject["versions"]:
        raise FactoryError("Ha già delle immagini: metti da parte quelle che non vuoi.")
    (folder(key) / "subject.json").unlink()
    write_catalogue()


def version(subject: dict, wanted: str) -> dict:
    found = subject["versions"].get(wanted)
    if found is None:
        raise LookupError("Versione non trovata.")
    return found


def base_part(subject: dict) -> str:
    return rules.KINDS[subject["kind"]]["base"]


def add_version(key: str, part: str, **details) -> str:
    subject = read(key)
    if part not in subject["parts"]:
        raise LookupError("Parte non trovata.")
    new = new_id(subject["versions"])
    subject["versions"][new] = {"part": part, "state": WAITING, "error": "", "warnings": [], "note": "", "base": None,
                                "aside": False, "style": factory()["style"], "marks": {}, **details}
    save(subject)
    return new


def change_version(key: str, wanted: str, **changes) -> dict:
    subject = read(key)
    version(subject, wanted).update(changes)
    save(subject)
    return subject


def store(key: str, wanted: str, original: bytes, mime: str) -> None:
    where = folder(key) / "originals"
    where.mkdir(parents=True, exist_ok=True)
    (where / f"{wanted}{bridge.EXTENSIONS.get(mime, '.png')}").write_bytes(original)


def store_ready(key: str, wanted: str, cut) -> None:
    where = folder(key) / "ready"
    where.mkdir(parents=True, exist_ok=True)
    (where / f"{wanted}.webp").write_bytes(cut.webp)
    subject = read(key)
    done = version(subject, wanted)
    done.update(state=READY, width=cut.width, height=cut.height, anchor=cut.anchor, warnings=cut.warnings)
    # The newest picture of a pose goes in use by itself; the one before stays among the
    # versions. The base does not: that is who the subject is, and only a person can say
    # "this is him". Two together may finish in any order: the later request wins.
    if done["part"] != base_part(subject) and wanted > subject["in_use"].get(done["part"], ""):
        subject["in_use"][done["part"]] = wanted
    save(subject)


def original(key: str, wanted: str) -> Path:
    found = next(iter((folder(key) / "originals").glob(f"{wanted}.*")), None) if wanted.isdigit() else None
    if found is None:
        raise LookupError("Versione non trovata.")
    return found


def ready(key: str, wanted: str) -> Path:
    found = folder(key) / "ready" / f"{wanted}.webp"
    if not wanted.isdigit() or not found.exists():
        raise LookupError("Versione non trovata.")
    return found


def use(key: str, wanted: str) -> None:
    subject = read(key)
    chosen = version(subject, wanted)
    if chosen["state"] != READY:
        raise FactoryError("Questa immagine non è pronta.")
    subject["in_use"][chosen["part"]] = wanted
    chosen["aside"] = False
    save(subject)


def set_aside(key: str, wanted: str, aside: bool) -> None:
    subject = read(key)
    chosen = version(subject, wanted)
    if chosen["state"] == WAITING:
        raise FactoryError("È ancora in lavorazione.")
    chosen["aside"] = aside
    if aside and subject["in_use"].get(chosen["part"]) == wanted:
        del subject["in_use"][chosen["part"]]
    save(subject)


def mark(key: str, wanted: str, name: str, point: dict | None) -> None:
    """A named point on a picture, where the game draws something of its own."""
    subject = read(key)
    marks = version(subject, wanted)["marks"]
    name = bridge.slug(name)
    if not name:
        raise FactoryError("Serve un nome per il punto.")
    if point is None:
        marks.pop(name, None)
    else:
        marks[name] = {k: round(max(0.0, min(1.0, point[k])), 4) for k in ("x", "y", "r")}
    save(subject)


def recover() -> None:
    """After a restart nobody is painting any more: what was waiting has failed."""
    for subject in subjects():
        waiting = [v for v in subject["versions"].values() if v["state"] == WAITING]
        for one in waiting:
            one.update(state=FAILED, error="Il server si è riavviato: chiedila di nuovo.")
        if waiting:
            save(subject)


# For the page and for programs --------------------------------------------------

def with_flags(subject: dict) -> dict:
    """A subject for the page: which versions were painted from a base no longer in use."""
    base = subject["in_use"].get(base_part(subject))
    versions = {k: v | {"outdated": v["base"] is not None and v["base"] != base} for k, v in subject["versions"].items()}
    return subject | {"versions": versions, "base_part": base_part(subject), "cost": cost(subject["kind"])}


def catalogue() -> dict:
    listed = []
    for subject in subjects():
        pictures = []
        for part, wanted in subject["in_use"].items():
            info = subject["versions"][wanted]
            pictures.append({
                "part": part, "shows": f"{subject['name']}, {subject['parts'][part]['label'].lower()}",
                "file": f"subjects/{subject['key']}/ready/{wanted}.webp", "version": wanted, "style": info["style"],
                "width": info["width"], "height": info["height"], "marks": info["marks"],
                **({} if subject["kind"] == rules.PLACE else {"anchor": info["anchor"]})})
        listed.append({k: subject[k] for k in ("key", "name", "kind", "description", "tags")} | {
            "facing": rules.KINDS[subject["kind"]]["facing"],
            **({"ground_line": rules.GROUND_LINE} if subject["kind"] == rules.PLACE else {}), "pictures": pictures})
    data = factory()
    return {"about": ABOUT, "current_style": data["style"], "styles": data["styles"], "subjects": listed}


def write_catalogue() -> None:
    _write(bridge.data_folder() / "catalogue.json", catalogue())


def package() -> bytes:
    """The pictures in use and their catalogue, in one ZIP with readable names."""
    data = catalogue()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:  # WebP is already compressed
        for subject in data["subjects"]:
            for picture in subject["pictures"]:
                name = f"{subject['key']}/{picture['part']}.webp"
                archive.write(bridge.data_folder() / picture["file"], name)
                picture["file"] = name
        archive.writestr("catalogue.json", json.dumps(data, ensure_ascii=False, indent=2))
    return out.getvalue()


def starters() -> list[dict]:
    """The first cast of the game, ready to paint, without the ones already there."""
    known = {s["key"] for s in subjects()}
    return [s for s in json.loads(STARTERS.read_text(encoding="utf-8")) if bridge.slug(s["name"]) not in known]


def start_with(name: str) -> dict:
    found = next((s for s in starters() if s["name"] == name), None)
    if found is None:
        raise LookupError("Non è tra i soggetti pronti.")
    return create(found["name"], found["kind"], found["description"], found["tags"], found.get("parts"))
