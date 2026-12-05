"""Piccoli aiuti condivisi dai test."""

import re
from types import SimpleNamespace

import app.main as server


def partita_iniziata(codice: str, *personaggi: str) -> None:
    """Salta l'attesa iniziale: i personaggi sono seduti e la sessione e' cominciata.

    Serve ai test che riguardano altro (il master, i salvataggi) e non vogliono
    ripetere ogni volta la scelta del numero di giocatori e i pulsanti Inizia.
    """
    stanza = server.locanda.trova(codice)
    stanza.partecipanti = list(personaggi)
    stanza.iniziata = True


class FintoClient:
    """Imita client.beta.messages.create e ricorda le richieste ricevute."""

    def __init__(self, risposte):
        self.risposte = list(risposte)
        self.richieste = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create, stream=self._stream))

    def _stream(self, **parametri):
        # Imita "async with client.beta.messages.stream(...) as flusso".
        finto = self

        class Flusso:
            risposta = None

            async def __aenter__(self):
                return self

            async def __aexit__(self, *errore):
                return False

            async def __aiter__(self):
                # Like the real stream: each text block starts, then arrives a few words at a time.
                self.risposta = await finto._create(**parametri)
                for blocco in self.risposta.content:
                    yield SimpleNamespace(type="content_block_start", content_block=SimpleNamespace(type=blocco.type))
                    if blocco.type != "text":
                        continue
                    for parola in re.findall(r"\S+\s*", blocco.text):
                        yield SimpleNamespace(type="content_block_delta",
                                              delta=SimpleNamespace(type="text_delta", text=parola))

            async def get_final_message(self):
                if self.risposta is None:
                    self.risposta = await finto._create(**parametri)
                return self.risposta
        return Flusso()

    async def _create(self, **parametri):
        # Copiamo la lista: la storia vera continua a crescere dopo la chiamata.
        self.richieste.append({**parametri, "messages": list(parametri["messages"])})
        esito = self.risposte.pop(0)
        if isinstance(esito, Exception):
            raise esito
        return esito
