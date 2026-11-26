"""Le stanze della Locanda.

Una stanza e' una campagna aperta in questo momento. Ha un codice di quattro
lettere, la lista degli schermi collegati (la TV e i telefoni) e lo stato del
gioco. Lo stato viene salvato nella cartella della campagna, quindi se il
server si spegne la partita riprende da dove era rimasta.
"""

import asyncio
import random
from dataclasses import dataclass, field

from app import campagne

# Lettere senza ambiguita' (niente I, O, L, che si confondono con 1 e 0).
ALFABETO_CODICI = "ABCDEFGHJKMNPQRSTUVWXYZ"
MAX_DIARIO = 200

# I temi grafici disponibili: chiave usata nel CSS e nome mostrato sulla TV.
TEMI = {
    "locanda": "La Locanda",
    "pergamena": "Pergamena",
    "luna": "Notte di luna",
    "bosco": "Bosco fatato",
    "marea": "Marea",
}


def costi_vuoti() -> dict:
    return {"input": 0, "scrittura_cache": 0, "lettura_cache": 0, "output": 0, "chiamate": 0, "dollari": 0.0}


@dataclass
class Stanza:
    codice: str
    campagna: str
    nome_campagna: str
    personaggi: dict
    sessione: int = 1
    diario: list = field(default_factory=list)
    scena: str = "La Locanda dei Viandanti"
    tema: str = "locanda"
    connessioni: set = field(default_factory=set)
    # Quale personaggio usa ogni telefono collegato adesso, e chi si e' seduto
    # al tavolo in questa partita (anche se ora ha il telefono spento).
    telefoni: dict = field(default_factory=dict)
    partecipanti: list = field(default_factory=list)
    # Per il master: la conversazione con Claude, le novita' non ancora
    # raccontate, il turno in corso e i costi accumulati.
    storia: list = field(default_factory=list)
    novita: list = field(default_factory=list)
    master_al_lavoro: bool = False
    turno_master: asyncio.Lock = field(default_factory=asyncio.Lock)
    costi: dict = field(default_factory=costi_vuoti)

    @classmethod
    def da_campagna(cls, codice: str, id_campagna: str) -> "Stanza":
        """Apre una campagna: parte dal salvataggio, se c'e', altrimenti dalle schede."""
        s = campagne.leggi_salvataggio(id_campagna)
        stanza = cls(
            codice=codice,
            campagna=id_campagna,
            nome_campagna=s.get("nome", id_campagna),
            personaggi=s.get("personaggi") or campagne.leggi_personaggi(id_campagna),
            sessione=s.get("sessione", 1),
            diario=s.get("diario", []),
            scena=s.get("scena", "La Locanda dei Viandanti"),
            tema=s.get("tema", "locanda"),
            storia=s.get("storia", []),
            novita=s.get("novita", []),
            partecipanti=s.get("partecipanti", []),
            costi={**costi_vuoti(), **s.get("costi", {})},
        )
        if stanza.tema not in TEMI:
            stanza.tema = "locanda"
        return stanza

    def ricarica(self) -> None:
        """Rilegge la partita dalla cartella, tenendo codice e schermi collegati.

        Serve a ricominciare la demo da capo senza cambiare codice: la TV e i
        telefoni restano collegati e ricevono subito lo stato nuovo.
        """
        nuova = Stanza.da_campagna(self.codice, self.campagna)
        for campo in ("nome_campagna", "personaggi", "sessione", "diario", "scena", "tema",
                      "storia", "novita", "partecipanti", "costi"):
            setattr(self, campo, getattr(nuova, campo))
        # Chi ha il telefono acceso resta seduto al tavolo anche nella partita nuova.
        self.partecipanti = sorted(set(self.telefoni.values()))

    def siede(self, personaggio: str) -> bool:
        """Segna che un personaggio gioca. Restituisce True se e' la prima volta."""
        if personaggio in self.partecipanti:
            return False
        self.partecipanti.append(personaggio)
        return True

    def salva(self) -> None:
        campagne.scrivi_salvataggio(self.campagna, {
            "nome": self.nome_campagna,
            "sessione": self.sessione,
            "scena": self.scena,
            "tema": self.tema,
            "personaggi": self.personaggi,
            "diario": self.diario,
            "storia": self.storia,
            "novita": self.novita,
            "partecipanti": self.partecipanti,
            "costi": self.costi,
        })

    def stato(self) -> dict:
        """Quello che ogni schermo deve sapere per disegnarsi da zero."""
        return {
            "codice": self.codice,
            "campagna": self.nome_campagna,
            "sessione": self.sessione,
            "scena": self.scena,
            "personaggi": self.personaggi,
            "al_tavolo": self.partecipanti,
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

    def apri(self, id_campagna: str) -> Stanza:
        """Apre la stanza di una campagna. Se e' gia' aperta, restituisce quella."""
        for stanza in self.stanze.values():
            if stanza.campagna == id_campagna:
                return stanza
        while True:
            codice = "".join(random.choices(ALFABETO_CODICI, k=4))
            if codice not in self.stanze:
                break
        stanza = Stanza.da_campagna(codice, id_campagna)
        self.stanze[codice] = stanza
        return stanza

    def trova(self, codice: str) -> Stanza | None:
        return self.stanze.get(codice.upper())
