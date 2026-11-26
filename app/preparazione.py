"""La storia preparata per il master umano: scene, brani da leggere, nemici pronti.

Il master umano non deve scrivere durante la partita: avrebbe le mani occupate e
il gioco rallenterebbe. Per questo la storia gli arriva gia' divisa:

- **scene**, ognuna con i **brani** da leggere ai giocatori (testi brevi, senza
  segreti, pronti da mandare sulla TV con un tocco), e le **note** che vede solo
  lui (segreti, prove con le classi difficolta', cosa succede se...);
- **nemici** gia' pronti, con punti ferita, classe armatura e attacchi, da mettere
  in campo quando servono.

La preparazione sta nel file master.json della campagna. Le ambientazioni del
catalogo possono averla gia' scritta; per le altre la scrive Claude una volta,
leggendo campagna.md e i riassunti: e' la "sessione dedicata alla storia".
"""

import json

from app import campagne
from app.master import AMBIENTI, MOMENTI, TIPI_NEMICO

FILE = "master.json"

SCHEMA = {
    "type": "object",
    "properties": {
        "scene": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "titolo": {"type": "string"},
                    "ambiente": {"type": "string", "enum": list(AMBIENTI)},
                    "momento": {"type": "string", "enum": list(MOMENTI)},
                    "brani": {"type": "array", "items": {"type": "string"}},
                    "note": {"type": "string"},
                    "nemici": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["titolo", "ambiente", "momento", "brani", "note", "nemici"],
                "additionalProperties": False,
            },
        },
        "nemici": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "nome": {"type": "string"},
                    "tipo": {"type": "string", "enum": sorted(TIPI_NEMICO)},
                    "pf": {"type": "integer"},
                    "ca": {"type": "integer"},
                    "attacco": {"type": "string"},
                },
                "required": ["nome", "tipo", "pf", "ca", "attacco"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["scene", "nemici"],
    "additionalProperties": False,
}

ISTRUZIONI = """Sei il master della Locanda dei Viandanti, una webapp per giocare a Dungeons and \
Dragons quinta edizione in italiano attorno a una TV. Stasera il master e' una persona, non tu: tu \
prepari la storia perche' possa condurla senza scrivere niente durante la partita. Ricevi il \
campagna.md e i riassunti delle serate passate. Rispondi in JSON con:

- scene: le scene della parte da giocare adesso, a partire dalla Prossima scena, nell'ordine in cui \
probabilmente arriveranno. Per ogni scena:
  - titolo: breve, come "Scena uno, la Locanda del Mulino";
  - ambiente e momento: lo sfondo disegnato piu' vicino al luogo e il momento del giorno, per \
l'immagine sulla TV;
  - brani: da tre a sei testi da leggere ai giocatori, che il master manda sulla TV uno alla volta. \
Il primo apre la scena. Gli altri coprono i momenti probabili e le scelte principali: cosa vedono \
entrando, cosa dice un personaggio non giocante, cosa succede se riescono o falliscono una prova, \
l'arrivo dei nemici. Da due a cinque frasi ciascuno, evocativi, al presente, rivolti ai personaggi \
con il voi. Mai segreti che i giocatori non devono ancora sapere;
  - note: solo per il master, in poche righe: segreti, prove con la classe difficolta' in parole, \
cosa succede se i giocatori fanno qualcosa di inatteso, come si chiude la scena;
  - nemici: i nomi dei nemici di questa scena, uguali a quelli dell'elenco nemici.
- nemici: tutti i nemici della parte da giocare, uno per tipo: nome, tipo, punti ferita, classe \
armatura, attacco (per esempio "morso, piu' tre a colpire, 1d6+1 perforanti").

Scrivi in italiano pulito, pensato per una voce che legge: niente simboli, numeri in parole nei \
brani. Usa i nomi dei personaggi giocanti solo se la storia li richiede."""


def leggi(id_campagna: str) -> dict | None:
    testo = campagne.leggi_testo(id_campagna, FILE)
    return json.loads(testo) if testo else None


def pulisci(dal_master: dict) -> dict:
    """Il codice controlla quello che arriva: lunghezze, numeri, tipi."""
    nemici = []
    for n in (dal_master.get("nemici") or [])[:20]:
        nemici.append({
            "nome": str(n.get("nome", "")).strip()[:40] or "Nemico",
            "tipo": n.get("tipo") if n.get("tipo") in TIPI_NEMICO else "mostro",
            "pf": max(1, min(int(n.get("pf") or 1), 500)),
            "ca": max(5, min(int(n.get("ca") or 10), 30)),
            "attacco": str(n.get("attacco", "")).strip()[:160],
        })
    scene = []
    for s in (dal_master.get("scene") or [])[:20]:
        scene.append({
            "titolo": str(s.get("titolo", "")).strip()[:80] or "Scena",
            "ambiente": s.get("ambiente") if s.get("ambiente") in AMBIENTI else "locanda",
            "momento": s.get("momento") if s.get("momento") in MOMENTI else "notte",
            "brani": [str(b).strip()[:1200] for b in (s.get("brani") or [])[:10] if str(b).strip()],
            "note": str(s.get("note", "")).strip()[:2000],
            "nemici": [str(x)[:40] for x in (s.get("nemici") or [])[:10]],
        })
    return {"scene": scene, "nemici": nemici}


def salva(id_campagna: str, preparazione: dict) -> None:
    (campagne.cartella(id_campagna) / FILE).write_text(
        json.dumps(preparazione, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def contenuto(id_campagna: str) -> str:
    storia = campagne.leggi_testo(id_campagna, "campagna.md")
    riassunti = campagne.leggi_testo(id_campagna, "riassunti.md")
    return (f"<campagna>\n{storia}\n</campagna>\n\n<riassunti>\n{riassunti or 'Nessuna serata giocata.'}\n"
            "</riassunti>\n\nPrepara la storia per il master umano.")
