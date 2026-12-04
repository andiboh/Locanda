"""The story told before the characters: the prologue.

The basic rule of every adventure at the Locanda: first the master tells the
travellers the story they are about to live, and only then do they choose or
create their characters. That way everybody knows what kind of tale it is (a
fairy tale, a mystery, a dungeon) before deciding who to be in it.

The prologue is a short text in the campaign folder, presentazione.md. The
ready settings ship one written by hand. For the others (custom, imported)
the master writes it once, the first time the TV opens the room, and it is
saved: from then on it costs nothing.

It is told only in the first session, before the game starts. Then the
master's opening knows that the table has already heard it.
"""

from app import campagne

FILE = "presentazione.md"

INSTRUCTIONS = """Sei il master della Locanda dei Viandanti. Scrivi la presentazione della \
storia che i viandanti stanno per vivere. Verra' letta ad alta voce sulla TV da una sintesi \
vocale, prima che i giocatori scelgano o creino i loro personaggi.

Come la scrivi:
- In italiano pulito, da tre a cinque paragrafi brevi, al massimo duecentocinquanta parole.
- I numeri in lettere. Niente simboli, emoji, elenchi, titoli o grassetti.
- Comincia dalla Locanda dei Viandanti: i viandanti sono seduti accanto al fuoco e il master \
racconta.
- Presenta il luogo, il problema e la promessa dell'avventura, con un'immagine che resti in \
mente. Non svelare segreti, colpevoli, soluzioni o il finale.
- Non nominare i personaggi dei giocatori: non sono ancora stati scelti.
- Chiudi invitando i viandanti a scegliere chi saranno in questa storia.

Rispondi con il solo testo della presentazione, nel campo presentazione."""

SCHEMA = {
    "type": "object",
    "properties": {"presentazione": {"type": "string"}},
    "required": ["presentazione"],
    "additionalProperties": False,
}


def read(id_campagna: str) -> str:
    return campagne.leggi_testo(id_campagna, FILE).strip()


def save(id_campagna: str, text: str) -> None:
    (campagne.cartella(id_campagna) / FILE).write_text(text.strip() + "\n", encoding="utf-8")


def still_to_tell(stanza) -> bool:
    """True while the prologue belongs before the characters: first session, not started."""
    return stanza.sessione == 1 and not stanza.iniziata and not stanza.prologue_done


def for_opening(stanza) -> str:
    """What the master's opening says about the prologue, if the table heard it."""
    text = read(stanza.campagna)
    if not (stanza.prologue_done and stanza.prologue_told and text):
        return ""
    return ("I viandanti hanno gia' ascoltato questa presentazione della storia, prima di scegliere "
            "i personaggi. Non ripeterla: riprendila in una frase e apri la prima scena.\n\n"
            f"{text}")
