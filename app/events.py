"""Special events: an evening already prepared, opened with a double click.

A special event is a game prepared in advance for an occasion (a Christmas
lunch with the family): the adventure is written and saved, the characters are
ready, and on the day it must start with no choices to make. So an event has:

- its own home page, /evento/ID: a title, a line of welcome, the names of the
  people at the table, the background and the theme of the occasion, and one
  big button that opens the game on the TV;
- the settings of the game, applied when the room opens: who is the master
  (and his name, "Pieraldo"), a phone each or teams, difficulty, voice, time
  to answer;
- a launcher on the desktop (see lanciatori/): a double click starts the
  server, and the tunnel if wanted, and opens the event page.
- with AI or without ("ai": false): an event without AI is played with a
  human master, the drawn faces and the browser's voice, and costs nothing.
  The event decides it, not the door of the Locanda: its page opens the game
  directly.

An event is a small JSON file. The private ones (with real names) live in
campagne/eventi/, which is outside Git like every real campaign; the examples
in esempi/eventi/. The game of the event is a normal campaign: if it does not
exist yet and the event says "crea_da", it is created from that ready setting,
so an example works at once.

The folder of that campaign (campagne/<campagna>/) is the event's own folder:
everything prepared for the occasion stays there, apart from every other
story. ritratti/ holds the characters' portraits, scene/ the pictures of its
places (app/scenes.py), momenti/ the key moments (app/moments.py).
"""

import json
from pathlib import Path

from app import campagne

DEFAULT_HOME = {
    "titolo": "La Locanda dei Viandanti",
    "sottotitolo": "Stasera si gioca una storia preparata apposta per voi.",
    "benvenuto": "",
    "ambiente": "locanda",
    "momento": "notte",
    "meteo": "sereno",
    "pulsante": "Entrate nella Locanda",
}
# The game settings an event can fix, with the values each one accepts.
GAME_KEYS = ("master", "modo", "difficolta", "voce", "dadi", "tempo_risposta")


def private_folder() -> Path:
    return campagne.cartella_campagne() / "eventi"


def example_folder() -> Path:
    return campagne.RADICE / "esempi" / "eventi"


def path_of(event_id: str) -> Path | None:
    """Where an event is: the private one wins over an example with the same name."""
    if not event_id or event_id != campagne.da_nome_a_id(event_id):
        return None
    for folder in (private_folder(), example_folder()):
        path = folder / f"{event_id}.json"
        if path.exists():
            return path
    return None


def load(event_id: str) -> dict:
    """The event, with every missing field filled in. Raises LookupError if there is none."""
    path = path_of(event_id)
    if path is None:
        raise LookupError("Evento non trovato")
    raw = json.loads(path.read_text(encoding="utf-8"))
    campaign = campagne.da_nome_a_id(str(raw.get("campagna") or event_id))
    table = raw.get("al_tavolo") or {}
    if isinstance(table, list):
        table = {"nomi": table}
    return {
        "id": event_id,
        "nome": str(raw.get("nome") or event_id),
        "campagna": campaign,
        "crea_da": raw.get("crea_da"),
        "tema": raw.get("tema"),
        "master_nome": str(raw.get("master_nome") or "").strip()[:40],
        # With AI (the default) or without: an evening with no paid calls at all.
        "ai": raw.get("ai", True) is not False,
        "home": {**DEFAULT_HOME, **(raw.get("home") or {})},
        "al_tavolo": {"titolo": str(table.get("titolo") or "Oggi al tavolo"),
                      "nomi": [str(n).strip()[:40] for n in table.get("nomi", []) if str(n).strip()][:40]},
        "partita": {k: v for k, v in (raw.get("partita") or {}).items() if k in GAME_KEYS},
    }


def campaign_ready(event: dict) -> bool:
    return (campagne.cartella(event["campagna"]) / "campagna.md").exists()


def make_campaign(event: dict) -> None:
    """Creates the campaign of the event from a ready setting, if it is missing and the event says so."""
    if campaign_ready(event):
        return
    if not event["crea_da"]:
        raise LookupError("La storia di questo evento non c'è ancora: va scritta e salvata prima.")
    created = campagne.crea(event["nome"], event["crea_da"], personaggi_pronti=True)
    if created != event["campagna"]:
        # The name of the event gives a different folder: we rename it as the event says.
        campagne.cartella(created).rename(campagne.cartella(event["campagna"]))
