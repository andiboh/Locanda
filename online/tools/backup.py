"""A copy of the online shops on this PC: the free plan of Supabase makes none.

    python online/tools/backup.py                     a new copy
    python online/tools/backup.py --restore FILE      puts a copy back, into an empty archive

The copies are in campagne/_copie-botteghe/, out of Git: one JSON a day with every row, the
last thirty, and ritratti/ with the images, each downloaded once. An image goes away when
no copy names it any more: who deletes a portrait must not find it here for ever.

They hold names, tastes and faces: keep them on this PC, never on GitHub.
"""

import argparse
import json
import os
from datetime import date
from pathlib import Path

from desk import CAMPAIGNS, Desk

FOLDER = CAMPAIGNS / "_copie-botteghe"
KEEP = 30

# Table -> the order that leaves no ties. Written so that every table comes after the
# ones it refers to: the same order works to put them back. The wrong passwords
# (attempts) last ten minutes and are not worth a copy.
TABLES = {
    "places": "id", "portraits": "place,id", "choices": "id", "tastes": "id", "look_changes": "id", "wishes": "id",
    "costs": "id", "sessions": "code", "people": "id", "devices": "code", "device_people": "device,person",
    "guest_portraits": "session,id",
}
# Here the database gives the number, and nothing refers to it: it is given again.
NUMBERED = ("choices", "tastes", "look_changes", "wishes", "costs")


def images_of(copy: dict) -> set[str]:
    return {row["file"] for table in ("portraits", "guest_portraits") for row in copy[table] if row["file"]}


def write(path: Path, content: bytes) -> None:
    """Aside and then swapped in: an interruption never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(content)
    os.replace(temporary, path)


def copies(folder: Path) -> list[Path]:
    return sorted(folder.glob("botteghe-????-??-??.json"))


def backup(desk: Desk, folder: Path = FOLDER, day: date | None = None) -> tuple[Path, list[str]]:
    """The copy, and the images that could not be downloaded."""
    copy = {table: desk.rows(table, order) for table, order in TABLES.items()}
    images, lost = folder / "ritratti", []
    for file in sorted(images_of(copy)):
        if not (images / file).exists():
            try:
                write(images / file, desk.download(file))
            except RuntimeError:   # deleted a moment ago, for example
                lost.append(file)
    path = folder / f"botteghe-{day or date.today()}.json"
    write(path, json.dumps(copy, ensure_ascii=False, indent=1).encode())
    # Only now that the new copy is whole the oldest ones can go.
    for old in copies(folder)[:-KEEP]:
        old.unlink()
    named = set().union(*(images_of(json.loads(kept.read_text(encoding="utf-8"))) for kept in copies(folder)))
    for image in images.rglob("*"):
        if image.is_file() and image.relative_to(images).as_posix() not in named:
            image.unlink()
    return path, lost


def restore(desk: Desk, path: Path) -> list[str]:
    """Puts a copy back, and gives the images that the copy does not have."""
    if any(desk.rows(table, TABLES[table]) for table in ("places", "sessions", "people")):
        raise SystemExit("L'archivio non è vuoto: una copia si rimette solo in un archivio vuoto.")
    copy = json.loads(path.read_text(encoding="utf-8"))
    missing = []
    for file in sorted(images_of(copy)):
        image = path.parent / "ritratti" / file
        if image.exists():
            desk.upload(file, image.read_bytes())
        else:
            missing.append(file)
    for table in TABLES:
        rows = copy[table]
        if table in NUMBERED:
            rows = [{key: value for key, value in row.items() if key != "id"} for row in rows]
        desk.insert(table, rows)
    return missing


def main() -> None:
    parser = argparse.ArgumentParser(description="La copia di sicurezza delle botteghe online.")
    parser.add_argument("--restore", type=Path, metavar="FILE", help="rimette questa copia in un archivio vuoto")
    file = parser.parse_args().restore
    if file:
        missing = restore(Desk(), file)
        print(f"Rimessa la copia {file.name}.")
    else:
        path, missing = backup(Desk())
        print(f"Copia fatta: {path}")
    if missing:
        raise SystemExit(f"Attenzione, {len(missing)} ritratti non trovati: {', '.join(missing[:5])}")


if __name__ == "__main__":
    main()
