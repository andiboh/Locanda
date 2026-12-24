"""Travellers who come back: a character from another adventure joins this one.

At the Locanda every adventure starts with the innkeeper asking for
volunteers (see app/innkeeper.py). A volunteer can be a new character, made
for this adventure, or a traveller who already lived another story: the
Franco of last month's campaign can step forward again.

Bringing a traveller copies their sheet from the other campaign into this
one, so the two adventures never write on the same sheet. The copy starts
rested (full hit points), forgets which team or person held it there, and
remembers where it comes from, so the master can say "you again!". If the
other campaign has a portrait of them, it comes along too.
"""

import copy
import shutil

from app import campagne, creazione, portraits


def _sheets(id_campagna: str) -> dict:
    """The sheets as they are now: the save if there is one, else the starting ones."""
    saved = campagne.leggi_salvataggio(id_campagna).get("personaggi")
    if isinstance(saved, dict) and saved:
        return saved
    try:
        return campagne.leggi_personaggi(id_campagna)
    except (ValueError, OSError):
        return {}


def known(except_campaign: str) -> list[dict]:
    """Every character of the other campaigns, newest campaign first."""
    found = []
    for campaign in campagne.elenca():
        if campaign["id"] == except_campaign:
            continue
        try:
            sheets = _sheets(campaign["id"])
        except (ValueError, OSError):
            continue
        for key, p in sheets.items():
            if not isinstance(p, dict) or not p.get("nome"):
                continue
            found.append({"id": f"{campaign['id']}/{key}", "nome": p["nome"],
                          "descrizione": p.get("descrizione", ""), "frase": p.get("frase", ""),
                          "campagna": campaign["nome"]})
    return found


def bring(id_campagna: str, characters: dict, traveller: str) -> tuple[str, dict]:
    """Copies the traveller ("campaign/key") into characters. Returns the new key and sheet."""
    source, _, key = traveller.partition("/")
    if source == id_campagna or not source or not key:
        raise LookupError("Viandante non trovato")
    try:
        sheet = _sheets(source).get(key)
    except (ValueError, OSError):
        sheet = None
    if not isinstance(sheet, dict) or not sheet.get("nome"):
        raise LookupError("Viandante non trovato")
    sheet = copy.deepcopy(sheet)
    for field in ("giocatore", "piccolo"):
        sheet.pop(field, None)
    for field in ("slot_usati", "dadi_vita_usati"):  # rested: every slot and hit die is back
        sheet.pop(field, None)
    if "pf_max" in sheet:
        sheet["pf"] = sheet["pf_max"]
    origin = campagne.leggi_salvataggio(source).get("nome", source)
    been = [b for b in sheet.get("viaggi", []) if b != origin]
    sheet["viaggi"] = [*been, origin][-5:]
    new_key = creazione.chiave_libera(sheet["nome"], characters)
    characters[new_key] = sheet
    _copy_portrait(source, id_campagna, sheet["nome"])
    return new_key, sheet


def _copy_portrait(source: str, target: str, name: str) -> None:
    """The traveller's face comes along, unless this campaign already has one for that name."""
    key = portraits.slug(name)
    if key in portraits.SHARED_KEYS or key in portraits.available(target):
        return
    image = portraits.paths(source).get(key)
    if image is None:
        return
    where = portraits.folder(target)
    where.mkdir(parents=True, exist_ok=True)
    shutil.copy2(image, where / f"{key}{image.suffix.lower()}")
