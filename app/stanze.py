"""Le stanze della Locanda.

Una stanza e' una partita in corso. Ha un codice di quattro lettere, la
lista degli schermi collegati (la TV e i telefoni) e lo stato del gioco.
Per ora lo stato vive solo in memoria: se il server si spegne, si perde.
Il salvataggio su file arrivera' in un passo successivo.
"""

import json
import random
from dataclasses import dataclass, field
from pathlib import Path

# Lettere senza ambiguita' (niente I, O, L, che si confondono con 1 e 0).
ALFABETO_CODICI = "ABCDEFGHJKMNPQRSTUVWXYZ"
FILE_PERSONAGGI = Path(__file__).resolve().parent.parent / "data" / "personaggi.json"
MAX_DIARIO = 200


def carica_personaggi() -> dict:
    with FILE_PERSONAGGI.open(encoding="utf-8") as f:
        return json.load(f)


@dataclass
class Stanza:
    codice: str
    personaggi: dict = field(default_factory=carica_personaggi)
    diario: list = field(default_factory=list)
    scena: str = "La Locanda dei Viandanti"
    connessioni: set = field(default_factory=set)

    def stato(self) -> dict:
        """Quello che ogni schermo deve sapere per disegnarsi da zero."""
        return {
            "codice": self.codice,
            "scena": self.scena,
            "personaggi": self.personaggi,
            "diario": self.diario,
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
