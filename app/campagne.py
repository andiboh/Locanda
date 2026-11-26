"""Le campagne e i loro salvataggi.

Una campagna e' una cartella dentro campagne/ con quattro file:

    campagna.md        ambientazione, mistero, personaggi, prossima scena
    personaggi.json    le schede iniziali dei personaggi
    riassunti.md       i riassunti delle sessioni passate, scritti dal master
    salvataggio.json   lo stato della partita: scena, tema, diario, punti ferita,
                       conversazione con il master, costi

La cartella campagne/ e' esclusa da Git: le campagne vere restano solo sul
computer che fa da server. Nel repository c'e' solo esempi/campagna-esempio,
che viene copiata ogni volta che si crea una campagna nuova.
"""

import json
import os
import re
import shutil
import unicodedata
from datetime import date
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
CARTELLA_ESEMPIO = RADICE / "esempi" / "campagna-esempio"


def cartella_campagne() -> Path:
    # Si puo' cambiare con una variabile d'ambiente: la usano i test.
    return Path(os.environ.get("LOCANDA_CAMPAGNE", RADICE / "campagne"))


def da_nome_a_id(nome: str) -> str:
    """'Porto Lanterna!' -> 'porto-lanterna': un nome sicuro per una cartella."""
    senza_accenti = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", senza_accenti.lower()).strip("-")[:40]


def cartella(id_campagna: str) -> Path:
    if id_campagna != da_nome_a_id(id_campagna) or not id_campagna:
        raise ValueError("Nome di campagna non valido")
    return cartella_campagne() / id_campagna


def elenca() -> list[dict]:
    """Le campagne esistenti, dalla piu' recente."""
    base = cartella_campagne()
    if not base.exists():
        return []
    campagne = []
    for c in base.iterdir():
        if not (c / "campagna.md").exists():
            continue
        salvataggio = leggi_salvataggio(c.name)
        campagne.append({
            "id": c.name,
            "nome": salvataggio.get("nome", c.name),
            "sessione": salvataggio.get("sessione", 1),
            "modificata": (c / "salvataggio.json").stat().st_mtime if (c / "salvataggio.json").exists() else 0,
        })
    return sorted(campagne, key=lambda c: c["modificata"], reverse=True)


def crea(nome: str) -> str:
    """Crea una campagna nuova copiando quella di esempio. Restituisce il suo id."""
    nome = nome.strip()
    id_campagna = da_nome_a_id(nome)
    if not id_campagna:
        raise ValueError("Scegli un nome per la campagna")
    destinazione = cartella(id_campagna)
    if destinazione.exists():
        raise FileExistsError("Esiste gia' una campagna con questo nome")
    shutil.copytree(CARTELLA_ESEMPIO, destinazione)
    scrivi_salvataggio(id_campagna, {"nome": nome, "sessione": 1})
    return id_campagna


def leggi_testo(id_campagna: str, file: str) -> str:
    percorso = cartella(id_campagna) / file
    return percorso.read_text(encoding="utf-8") if percorso.exists() else ""


def leggi_personaggi(id_campagna: str) -> dict:
    return json.loads(leggi_testo(id_campagna, "personaggi.json"))


def leggi_salvataggio(id_campagna: str) -> dict:
    testo = leggi_testo(id_campagna, "salvataggio.json")
    return json.loads(testo) if testo else {}


def scrivi_salvataggio(id_campagna: str, dati: dict) -> None:
    """Scrive prima su un file temporaneo e poi lo rinomina.

    Cosi', se il computer si spegne a meta' scrittura, il salvataggio
    precedente resta intatto invece di ritrovarsi con un file a meta'.
    """
    percorso = cartella(id_campagna) / "salvataggio.json"
    temporaneo = percorso.with_suffix(".tmp")
    temporaneo.write_text(json.dumps(dati, ensure_ascii=False, indent=1), encoding="utf-8")
    temporaneo.replace(percorso)


def aggiungi_riassunto(id_campagna: str, sessione: int, testo: str) -> None:
    percorso = cartella(id_campagna) / "riassunti.md"
    precedente = leggi_testo(id_campagna, "riassunti.md").rstrip()
    blocco = f"## Sessione {sessione} ({date.today().strftime('%d/%m/%Y')})\n\n{testo.strip()}\n"
    percorso.write_text((precedente + "\n\n" if precedente else "") + blocco, encoding="utf-8")
