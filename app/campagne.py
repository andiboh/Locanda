"""Le campagne e i loro salvataggi.

Una campagna e' una cartella dentro campagne/ con questi file:

    campagna.md        ambientazione, mistero, personaggi, prossima scena
    personaggi.json    le schede iniziali dei personaggi
    riassunti.md       i riassunti delle sessioni passate, scritti dal master
    costi.md           quanto e' costata la serata, una riga ciascuna: master, ritratti, ascolto, voce
    salvataggio.json   lo stato della partita: scena, tema, diario, punti ferita,
                       conversazione con il master, costi

La cartella campagne/ e' esclusa da Git: le campagne vere restano solo sul
computer che fa da server. Nel repository ci sono solo gli esempi:

    esempi/ambientazioni/*    il catalogo delle ambientazioni: una campagna nuova
                              parte copiando quella scelta
    esempi/demo               l'avventura dimostrativa di mezz'ora, che riparte
                              sempre pulita quando il server si riaccende

Una campagna puo' anche nascere da un campagna.md scritto dal master: su misura
dagli spunti dei giocatori, o importando un'avventura (vedi app/su_misura.py).

Ogni ambientazione ha un ambientazione.json (nome e descrizione per la pagina
iniziale), campagna.md, riassunti.md e, se vuole, personaggi.json. Se non ha
personaggi suoi, usa i cinque personaggi pronti della demo.

Le campagne fissate in cima all'elenco sono scritte in campagne/fissate.json.
"""

import json
import os
import re
import shutil
import unicodedata
from datetime import date
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
CARTELLA_AMBIENTAZIONI = RADICE / "esempi" / "ambientazioni"
AMBIENTAZIONE_PREDEFINITA = "guado-delle-lucciole"
CARTELLA_DEMO = RADICE / "esempi" / "demo"
ID_DEMO = "demo"
NOME_DEMO = "Demo: La Campana di Valfonda"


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
    """Le campagne esistenti: prima le fissate, poi le altre, dalla piu' recente.

    La demo non compare: ha un posto tutto suo in cima alla pagina iniziale.
    """
    base = cartella_campagne()
    if not base.exists():
        return []
    fissate = leggi_fissate()
    campagne = []
    for c in base.iterdir():
        if c.name == ID_DEMO or not (c / "campagna.md").exists() or (c / FILE_PROVA).exists():
            continue  # the demo has its own place, and the copies for the bots are not campaigns
        salvataggio = leggi_salvataggio(c.name)
        campagne.append({
            "id": c.name,
            "nome": salvataggio.get("nome", c.name),
            "sessione": salvataggio.get("sessione", 1),
            "conclusa": salvataggio.get("conclusa", False),
            "fissata": c.name in fissate,
            "modificata": (c / "salvataggio.json").stat().st_mtime if (c / "salvataggio.json").exists() else 0,
        })
    # Ordiniamo per due criteri: prima le fissate (True viene dopo False, da qui il reverse),
    # poi a parita' la piu' recente.
    return sorted(campagne, key=lambda c: (c["fissata"], c["modificata"]), reverse=True)


def leggi_fissate() -> set[str]:
    percorso = cartella_campagne() / "fissate.json"
    return set(json.loads(percorso.read_text(encoding="utf-8"))) if percorso.exists() else set()


def fissa(id_campagna: str, fissata: bool) -> None:
    """Fissa o sgancia una campagna dalla cima dell'elenco."""
    if not cartella(id_campagna).exists():
        raise FileNotFoundError("Campagna non trovata")
    fissate = leggi_fissate()
    if fissata:
        fissate.add(id_campagna)
    else:
        fissate.discard(id_campagna)
    (cartella_campagne() / "fissate.json").write_text(json.dumps(sorted(fissate)), encoding="utf-8")


def elenca_ambientazioni() -> list[dict]:
    """Il catalogo per la pagina iniziale: id, nome, descrizione, per chi e' adatta."""
    elenco = []
    for c in sorted(CARTELLA_AMBIENTAZIONI.iterdir()):
        scheda = c / "ambientazione.json"
        if c.is_dir() and scheda.exists():
            elenco.append({"id": c.name, **json.loads(scheda.read_text(encoding="utf-8"))})
    # Quella predefinita per prima: e' la piu' semplice per cominciare.
    elenco.sort(key=lambda a: a["id"] != AMBIENTAZIONE_PREDEFINITA)
    return elenco


NOTA_PERSONAGGI_NUOVI = """

## Nota sui personaggi

In questa campagna i giocatori hanno creato i loro personaggi da zero. Se sopra si
parla dei personaggi pronti della Locanda, ignoralo: i personaggi sono quelli delle
schede, con la loro storia. Intreccia le loro storie con l'ambientazione.
"""


def crea(nome: str, ambientazione: str = AMBIENTAZIONE_PREDEFINITA, personaggi_pronti: bool = True) -> str:
    """Crea una campagna nuova copiando l'ambientazione scelta. Restituisce il suo id.

    Con personaggi_pronti=False la campagna parte senza personaggi: ogni giocatore
    crea il suo dal telefono (vedi app/creazione.py).
    """
    origine = CARTELLA_AMBIENTAZIONI / ambientazione
    if ambientazione != da_nome_a_id(ambientazione) or not (origine / "ambientazione.json").exists():
        raise ValueError("Ambientazione sconosciuta")
    nome = nome.strip()
    id_campagna = controlla_nome_nuovo(nome)
    destinazione = cartella(id_campagna)
    # La scheda del catalogo non serve alla campagna: tutto il resto si copia.
    shutil.copytree(origine, destinazione, ignore=shutil.ignore_patterns("ambientazione.json"))
    if not personaggi_pronti:
        (destinazione / "personaggi.json").write_text("{}\n", encoding="utf-8")
        # Le ambientazioni parlano dei personaggi pronti: diciamo al master che
        # qui non ci sono, e che deve guardare le schede create dai giocatori.
        with open(destinazione / "campagna.md", "a", encoding="utf-8") as f:
            f.write(NOTA_PERSONAGGI_NUOVI)
    elif not (destinazione / "personaggi.json").exists():
        shutil.copy(CARTELLA_DEMO / "personaggi.json", destinazione / "personaggi.json")
    scrivi_salvataggio(id_campagna, {"nome": nome, "sessione": 1})
    return id_campagna


def personaggi_demo() -> dict:
    return json.loads((CARTELLA_DEMO / "personaggi.json").read_text(encoding="utf-8"))


def controlla_nome_nuovo(nome: str) -> str:
    """L'id della cartella di una campagna nuova, o un errore se il nome non va."""
    id_campagna = da_nome_a_id(nome.strip())
    if not id_campagna:
        raise ValueError("Scegli un nome per la campagna")
    if id_campagna == ID_DEMO:
        raise ValueError("Questo nome e' riservato alla demo: scegline un altro")
    if cartella(id_campagna).exists():
        raise FileExistsError("Esiste gia' una campagna con questo nome")
    return id_campagna


def crea_scritta(nome: str, campagna_md: str, personaggi: str = "nuovi", fonti: list | None = None,
                 schede: dict | None = None, riassunti: str = "") -> str:
    """Crea una campagna da un campagna.md scritto dal master.

    personaggi: "pronti" (quelli della Locanda), "nuovi" (li creano i giocatori)
    o "propri" (le schede di una campagna gia' in corso, in schede).
    fonti: i file originali (nome e contenuto), tenuti nella cartella per
    rileggerli se serve. riassunti: le serate gia' giocate altrove.
    """
    id_campagna = controlla_nome_nuovo(nome)
    destinazione = cartella(id_campagna)
    destinazione.mkdir(parents=True)
    if personaggi == "pronti":
        elenco = personaggi_demo()
    elif personaggi == "propri" and schede:
        elenco = schede
    else:
        elenco = {}
    testo = campagna_md.strip() + "\n"
    if not elenco or personaggi == "nuovi":
        testo += NOTA_PERSONAGGI_NUOVI
    (destinazione / "campagna.md").write_text(testo, encoding="utf-8")
    (destinazione / "riassunti.md").write_text(riassunti.strip() + "\n" if riassunti.strip() else "",
                                               encoding="utf-8")
    (destinazione / "personaggi.json").write_text(json.dumps(elenco, ensure_ascii=False, indent=2) + "\n",
                                                  encoding="utf-8")
    for nome_fonte, dati in fonti or []:
        (destinazione / nome_fonte).parent.mkdir(exist_ok=True)  # le mappe stanno in mappe/
        (destinazione / nome_fonte).write_bytes(dati)
    scrivi_salvataggio(id_campagna, {"nome": nome.strip(), "sessione": 1})
    return id_campagna


def prepara_demo() -> None:
    """Rimette la demo come nuova: cancella la partita precedente e ricopia l'esempio."""
    destinazione = cartella(ID_DEMO)
    if destinazione.exists():
        shutil.rmtree(destinazione)
    shutil.copytree(CARTELLA_DEMO, destinazione)
    scrivi_salvataggio(ID_DEMO, {"nome": NOME_DEMO, "sessione": 1})


# Le mappe caricate dal gruppo per i combattimenti: immagini nella sottocartella mappe.
TIPI_MAPPA = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


def mappe_caricate(id_campagna: str) -> list[str]:
    cartella_mappe = cartella(id_campagna) / "mappe"
    if not cartella_mappe.is_dir():
        return []
    return sorted(f.name for f in cartella_mappe.iterdir() if f.suffix.lower() in TIPI_MAPPA)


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


COSTS_HEADER = ("| Data | Sessione | Master | Chiamate | Dollari master | Ritratti | Dollari ritratti "
                "| Ascolti | Dollari ascolto | Scene | Dollari scene | Caratteri voce | Dollari voce | Totale |\n"
                "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n")
OLD_COSTS_HEADER = "| Data | Sessione | Master | Chiamate | Dollari |"
# The table of the 5/12 (PR 50), before the pictures of the places.
PREVIOUS_COSTS_HEADER = "| Data | Sessione | Master | Chiamate | Dollari master | Ritratti | Dollari ritratti | Ascolti | Dollari ascolto | Caratteri voce | Totale |"
# The table with the pictures of the places, before the Gemini voice (7/12).
SCENES_COSTS_HEADER = ("| Data | Sessione | Master | Chiamate | Dollari master | Ritratti | Dollari ritratti "
                       "| Ascolti | Dollari ascolto | Scene | Dollari scene | Caratteri voce | Totale |")


def registra_costo_serata(id_campagna: str, sessione: int, master: str, costi: dict) -> None:
    """Aggiunge una riga a costi.md: il master e ogni altro servizio, ognuno nella sua colonna.

    Fino al 5/12 la tabella aveva una sola colonna di dollari, con dentro anche
    i ritratti: le righe vecchie restano com'erano, con le colonne nuove vuote.
    """
    percorso = cartella(id_campagna) / "costi.md"
    testo = leggi_testo(id_campagna, "costi.md")
    if not testo:
        testo = "# Quanto costa una serata\n\n" + COSTS_HEADER
    elif any(header in testo for header in (OLD_COSTS_HEADER, PREVIOUS_COSTS_HEADER, SCENES_COSTS_HEADER)):
        testo = upgrade_costs_table(testo)
    master_dollars = costi.get("dollari", 0)
    portraits_dollars = costi.get("dollari_ritratti", 0)
    listening_dollars = costi.get("dollari_ascolto", 0)
    scenes_dollars = costi.get("dollari_scene", 0)
    voice_dollars = costi.get("dollari_voce", 0)
    total = master_dollars + portraits_dollars + listening_dollars + scenes_dollars + voice_dollars
    riga = (f"| {date.today().strftime('%d/%m/%Y')} | {sessione} | {master} | "
            f"{costi.get('chiamate', 0)} | {master_dollars:.4f} | {costi.get('ritratti', 0)} | "
            f"{portraits_dollars:.4f} | {costi.get('ascolti', 0)} | {listening_dollars:.4f} | "
            f"{costi.get('scene', 0)} | {scenes_dollars:.4f} | "
            f"{costi.get('caratteri_voce', 0)} | {voice_dollars:.4f} | {total:.4f} |\n")
    percorso.write_text(testo + riga, encoding="utf-8")


def upgrade_costs_table(testo: str) -> str:
    """An older table becomes the new one: old rows get empty cells in the new columns.

    Three older tables exist: the first with one column of dollars (until the
    5/12), the one without the pictures of the places (5/12, PR 50), and the
    one without the Gemini voice (until the 7/12).
    """
    lines = testo.splitlines(keepends=True)
    result, kind = [], None
    for line in lines:
        if line.startswith(SCENES_COSTS_HEADER):
            kind = "scenes"
        elif line.startswith(PREVIOUS_COSTS_HEADER):
            kind = "previous"
        elif line.startswith(OLD_COSTS_HEADER):
            kind = "old"
        elif kind and line.startswith("|---"):
            continue  # the new header already has its separator
        elif kind and line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if kind == "old":
                # Data, sessione, master, chiamate, dollari (all of it) | -- | ... | dollari as total
                dollars = cells[4] if len(cells) > 4 else ""
                cells = cells[:4] + [dollars, "", "", "", "", "", "", ""] + [dollars]
            elif kind == "previous":
                # Everything as it was, with two empty cells for the scenes.
                cells = cells[:9] + ["", ""] + cells[9:]
            # And one empty cell for the Gemini voice, before the total.
            cells = cells[:-1] + [""] + cells[-1:]
            result.append("| " + " | ".join(cells) + " |\n")
            continue
        else:
            kind = None
            result.append(line)
            continue
        result.append(COSTS_HEADER)
    return "".join(result)


# Tests with the bots (see app/bots.py) --------------------------------------
# A test never plays the real adventure: it plays a copy, made again at every
# test, marked by a file prova.json so that it does not appear among the
# campaigns. The history of the tests, with their bills, is in prove.json.

FILE_PROVA = "prova.json"
MAX_PROVE = 100


def sorgenti_prova() -> list[dict]:
    """What can be tried with the bots: the campaigns, the demo and the ready settings."""
    elenco = [{"id": f"campagna:{c['id']}", "nome": c["nome"], "gruppo": "Le vostre campagne"} for c in elenca()]
    elenco.append({"id": f"demo:{ID_DEMO}", "nome": NOME_DEMO, "gruppo": "La demo"})
    elenco += [{"id": f"ambientazione:{a['id']}", "nome": a["nome"], "gruppo": "Ambientazioni pronte"}
               for a in elenca_ambientazioni()]
    return elenco


def crea_prova(sorgente: str) -> tuple[str, str]:
    """Copies an adventure for a test with the bots. Returns the id of the copy and its name.

    sorgente is "campagna:ID", "demo:demo" or "ambientazione:ID". The copy
    takes the story, the characters, the portraits and the maps, but not the
    save: the test starts from the beginning, as a new evening would.
    A previous copy of the same adventure is replaced.
    """
    tipo, _, ident = sorgente.partition(":")
    if ident != da_nome_a_id(ident) or not ident:
        raise ValueError("Avventura da provare non valida")
    if tipo == "campagna":
        origine = cartella(ident)
        nome = leggi_salvataggio(ident).get("nome", ident) if origine.exists() else ident
    elif tipo == "demo":
        origine, nome = CARTELLA_DEMO, NOME_DEMO
    elif tipo == "ambientazione":
        origine = CARTELLA_AMBIENTAZIONI / ident
        scheda = origine / "ambientazione.json"
        nome = json.loads(scheda.read_text(encoding="utf-8"))["nome"] if scheda.exists() else ident
    else:
        raise ValueError("Avventura da provare non valida")
    if not (origine / "campagna.md").exists():
        raise ValueError("Avventura da provare non trovata")
    id_prova = da_nome_a_id(f"prova bot {tipo} {ident}")
    destinazione = cartella(id_prova)
    if destinazione.exists():
        shutil.rmtree(destinazione)
    shutil.copytree(origine, destinazione, ignore=shutil.ignore_patterns(
        "salvataggio.json", "salvataggio.tmp", "costi.md", "ambientazione.json", "evento.json"))
    if not (destinazione / "personaggi.json").exists():
        shutil.copy(CARTELLA_DEMO / "personaggi.json", destinazione / "personaggi.json")
    (destinazione / FILE_PROVA).write_text(json.dumps({"sorgente": sorgente, "nome": nome}), encoding="utf-8")
    nome_prova = f"Prova con i bot: {nome}"
    scrivi_salvataggio(id_prova, {"nome": nome_prova, "sessione": 1})
    return id_prova, nome


def storico_prove() -> list[dict]:
    percorso = cartella_campagne() / "prove.json"
    return json.loads(percorso.read_text(encoding="utf-8")) if percorso.exists() else []


def registra_prova(riga: dict) -> None:
    """Adds the bill of a test to the history, newest first."""
    cartella_campagne().mkdir(parents=True, exist_ok=True)
    elenco = [riga, *storico_prove()][:MAX_PROVE]
    (cartella_campagne() / "prove.json").write_text(json.dumps(elenco, ensure_ascii=False, indent=1),
                                                    encoding="utf-8")
