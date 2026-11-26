"""Piccoli aiuti condivisi dai test."""

import app.main as server


def partita_iniziata(codice: str, *personaggi: str) -> None:
    """Salta l'attesa iniziale: i personaggi sono seduti e la sessione e' cominciata.

    Serve ai test che riguardano altro (il master, i salvataggi) e non vogliono
    ripetere ogni volta la scelta del numero di giocatori e i pulsanti Inizia.
    """
    stanza = server.locanda.trova(codice)
    stanza.partecipanti = list(personaggi)
    stanza.iniziata = True
