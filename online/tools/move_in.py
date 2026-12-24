"""Moves a personal shop from this PC (campagne/_personali/NAME) to the online archive.

    python online/tools/move_in.py NAME

Portraits, tastes, choices, decoration, wishes and costs go; the shop on the PC is only
read, and stays as it was. The secret word cannot travel: here it is kept in a form that
the other archive does not read, so a word is asked, and may be the same as before.

Close the Locanda first: what is made here during the move would stay behind. If
something goes wrong halfway, the online place is taken away again and one can retry.
"""

import argparse
import getpass
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from desk import CAMPAIGNS, TYPES, Desk

INTERRUPTED = "Il pittore è stato interrotto: chiedilo di nuovo."


def moment(seconds: int) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def read(folder: Path) -> tuple[dict, dict[str, list[dict]]]:
    """The settings and the tables, without ever writing in the file."""
    db = sqlite3.connect(f"{(folder / 'shop.db').resolve().as_uri()}?mode=ro", uri=True)
    try:
        db.row_factory = sqlite3.Row
        settings = {row["key"]: json.loads(row["value"]) for row in db.execute("SELECT * FROM settings")}
        tables = {name: [dict(row) for row in db.execute(f"SELECT * FROM {name} ORDER BY rowid")]
                  for name in ("portraits", "choices", "tastes", "look_changes", "wishes", "costs")}
    finally:
        db.close()
    return settings, tables


def move(desk: Desk, folder: Path, password: str) -> dict[str, int]:
    """How many rows of each kind and how many images are now online."""
    shop = folder.name
    settings, tables = read(folder)
    if desk.rows("places", "id", id=f"eq.{shop}"):
        raise SystemExit("Online c'è già un posto con questo nome: non lo tocco. Se è un trasloco rimasto a metà, toglilo dalla gestione online e riprova.")
    images = {path.stem: path for path in (folder / "ritratti").glob("*") if path.suffix in TYPES}
    for portrait in tables["portraits"]:
        path = images.get(str(portrait["id"]))
        portrait["file"] = f"places/{shop}/{path.name}" if path and portrait["state"] == "ready" else ""
        if portrait["state"] == "waiting":
            portrait.update(state="failed", error=INTERRUPTED)
    for choice in tables["choices"]:
        choice["offered"] = json.loads(choice["offered"])
    for change in tables["look_changes"]:
        change.update(look=json.loads(change["look"]), created=moment(change["created"]))
    for wish in tables["wishes"]:
        wish.update(done=bool(wish["done"]), created=moment(wish["created"]))
    for cost in tables["costs"]:
        # "ritratto 1798...": online the number has a column of its own.
        drawn = re.fullmatch(r"ritratto (\d+)", cost["what"])
        cost.update(what="ritratto" if drawn else cost["what"], portrait=int(drawn[1]) if drawn else None)
    files = [p["file"] for p in tables["portraits"] if p["file"]]
    desk.call("create_place", place_id=shop, owner=settings["owner"], keeper=settings["keeper"],
              kind=settings.get("kind", "bottega"), look=settings["look"], password=password,
              monthly_limit=settings["limit"], address=settings.get("address") or None)
    try:
        css = folder / "aspetto.css"
        desk.send("PATCH", "/rest/v1/places", params={"id": f"eq.{shop}"}, json={
            **{key: settings[key] for key in ("welcomed", "learning", "memory", "judged")},
            "ideas": settings.get("ideas", []), "custom_css": css.read_text(encoding="utf-8") if css.exists() else ""})
        for file in files:
            desk.upload(file, images[Path(file).stem].read_bytes())
        for table, rows in tables.items():
            if table != "portraits":   # the others get a new number, nothing refers to it
                rows = [{key: value for key, value in row.items() if key != "id"} for row in rows]
            desk.insert(table, [{"place": shop, **row} for row in rows])
        moved = {table: len(desk.rows(table, "place,id", place=f"eq.{shop}")) for table in tables}
        if moved != {table: len(rows) for table, rows in tables.items()}:
            raise RuntimeError(f"I conti non tornano: {moved}")
    except BaseException:
        try:
            desk.delete_images(files)
        finally:
            desk.send("DELETE", "/rest/v1/places", params={"id": f"eq.{shop}"})
        raise
    return {**moved, "images": len(files)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Porta online una bottega personale che vive su questo PC.")
    parser.add_argument("name", help="il nome della cartella in campagne/_personali")
    folder = CAMPAIGNS / "_personali" / parser.parse_args().name
    if not (folder / "shop.db").is_file():
        raise SystemExit(f"Non trovo {folder / 'shop.db'}.")
    password = getpass.getpass("Parola segreta per la bottega online (non si vede mentre scrivi): ")
    if len(password) < 8 or password != getpass.getpass("Ancora una volta: "):
        raise SystemExit("Servono almeno 8 caratteri, uguali tutte e due le volte.")
    moved = move(Desk(), folder, password)
    print(f"Fatto: {moved['images']} ritratti e {moved['tastes']} gusti sono online. La bottega su questo PC non è cambiata.")


if __name__ == "__main__":
    main()
