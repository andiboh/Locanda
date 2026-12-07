"""Pieraldo, the innkeeper of the Locanda: the face of the master.

The lore of the Locanda: the travellers sit in the inn, and the innkeeper is
also the master. When a new adventure begins he stands up behind the counter,
asks for brave volunteers, tells them the story (the prologue, see
app/prologue.py), and then asks who they are: a new character made for this
adventure, or a traveller who already played another story (see
app/travellers.py). Then he guides them through the adventure as the master.

So the master has a name, Pieraldo, on every screen and in the story, and two
portraits: the innkeeper (shown while he tells the story before the
characters) and the master (shown while he narrates the game). Both can be
saved once for every campaign, in a shared folder (see app/portraits.py).

The name can be changed: LOCANDA_MASTER_NOME in .env for every game, or
master_nome in a special event (app/events.py) for that evening. With a human
master the name stays empty unless an event gives one: the master is a real
person at the table, with a name of their own.
"""

import os

DEFAULT_NAME = "Pieraldo"


def default_name() -> str:
    return os.environ.get("LOCANDA_MASTER_NOME", DEFAULT_NAME).strip()[:40]


def name_of(stanza) -> str:
    """The master's name in this room: the event's, else Pieraldo when Claude is the master."""
    if stanza.master_name:
        return stanza.master_name
    return "" if stanza.master == "umano" else default_name()


ROLE = """Ti chiami {name}. Sei il locandiere della Locanda dei Viandanti e, quando nasce \
un'avventura, anche il master che la racconta. I viandanti ti conoscono cosi': sei tu che hai \
cercato i volontari e hai raccontato loro l'incarico. Quando la partita comincia la parte \
del locandiere e' gia' finita: da li' in poi sei il master, e la storia e' gia' sul posto, non \
alla Locanda. Se i giocatori ti chiamano \
{name} rispondi come te stesso. Non scrivere mai il tuo nome davanti al racconto: le battute \
con il nome e i due punti sono solo per i PNG."""
