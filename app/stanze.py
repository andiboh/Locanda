"""Le stanze della Locanda.

Una stanza e' una partita in corso. Ha un codice di quattro lettere, la
lista degli schermi collegati (la TV e i telefoni) e lo stato del gioco.
Per ora lo stato vive solo in memoria: se il server si spegne, si perde.
Il salvataggio su file arrivera' in un passo successivo.
"""

import asyncio
import json
import random
from dataclasses import dataclass, field
from pathlib import Path

# Lettere senza ambiguita' (niente I, O, L, che si confondono con 1 e 0).
ALFABETO_CODICI = "ABCDEFGHJKMNPQRSTUVWXYZ"
FILE_PERSONAGGI = Path(__file__).resolve().parent.parent / "data" / "personaggi.json"
MAX_DIARIO = 200

# I temi grafici disponibili: chiave usata nel CSS e nome mostrato sulla TV.
TEMI = {
    "locanda": "La Locanda",
    "pergamena": "Pergamena",
    "luna": "Notte di luna",
    "bosco": "Bosco fatato",
    "marea": "Marea",
}


def carica_personaggi() -> dict:
    with FILE_PERSONAGGI.open(encoding="utf-8") as f:
        return json.load(f)


@dataclass
class Stanza:
    codice: str
    personaggi: dict = field(default_factory=carica_personaggi)
    diario: list = field(default_factory=list)
    scena: str = "La Locanda dei Viandanti"
    tema: str = "locanda"
    connessioni: set = field(default_factory=set)
    # Per il master: la conversazione con Claude, le novita' non ancora
    # raccontate, il turno in corso e i costi accumulati.
    storia: list = field(default_factory=list)
    novita: list = field(default_factory=list)
    master_al_lavoro: bool = False
    turno_master: asyncio.Lock = field(default_factory=asyncio.Lock)
    costi: dict = field(default_factory=lambda: {
        "input": 0, "scrittura_cache": 0, "lettura_cache": 0, "output": 0, "chiamate": 0, "dollari": 0.0,
    })

    def stato(self) -> dict:
        """Quello che ogni schermo deve sapere per disegnarsi da zero."""
        return {
            "codice": self.codice,
            "scena": self.scena,
            "personaggi": self.personaggi,
            "diario": self.diario,
            "master_al_lavoro": self.master_al_lavoro,
            "tema": self.tema,
            "temi": TEMI,
        }

    def annota(self, voce: dict) -> None:
        self.diario.append(voce)
        del self.diario[:-MAX_DIARIO]

    async def trasmetti(self, messaggio: dict) -> None:
        """Manda un messaggio a tutti gli schermi collegati alla stanza."""
        for ws in list(self.connessioni):
            try:
                await ws.send_json(messaggio)
            except Exception:
                # Lo schermo si e' scollegato nel frattempo: lo togliamo.
                self.connessioni.discard(ws)


class Locanda:
    """L'elenco di tutte le stanze aperte."""

    def __init__(self) -> None:
        self.stanze: dict[str, Stanza] = {}

    def nuova_stanza(self) -> Stanza:
        while True:
            codice = "".join(random.choices(ALFABETO_CODICI, k=4))
            if codice not in self.stanze:
                break
        stanza = Stanza(codice=codice)
        self.stanze[codice] = stanza
        return stanza

    def trova(self, codice: str) -> Stanza | None:
        return self.stanze.get(codice.upper())
