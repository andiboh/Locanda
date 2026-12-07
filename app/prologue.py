"""The story told before the characters: the prologue, told by the innkeeper.

The basic rule of every adventure at the Locanda: first the master tells the
travellers the story they are about to live, and only then do they choose or
create their characters. That way everybody knows what kind of tale it is (a
fairy tale, a mystery, a dungeon) before deciding who to be in it.

The prologue is a short text in the campaign folder, presentazione.md. The
ready settings ship one written by hand. For the others (custom, imported)
the master writes it once, the first time the TV opens the room, and it is
saved: from then on it costs nothing.

Who tells it is the innkeeper of the Locanda (see app/innkeeper.py): he stands
up behind the counter, asks for volunteers and tells them the adventure, in his
own voice. On the TV it is shown with his innkeeper portrait.

It is told only in the first session, before the game starts, once the TV
has said how many are playing (count_chosen). Then the master's opening
knows that the table has already heard it.
"""

from app import campagne

FILE = "presentazione.md"

INSTRUCTIONS = """Sei il locandiere della Locanda dei Viandanti, e anche il master delle sue \
avventure. Una nuova avventura sta per cominciare: ti alzi dietro il bancone, chiedi silenzio e \
cerchi volontari tra i viandanti seduti nella sala. Scrivi quello che dici. Verra' letto ad alta \
voce sulla TV da una sintesi vocale, prima che i giocatori scelgano o creino i loro personaggi.

Come lo scrivi:
- Tutto in prima persona, con la tua voce di locandiere che parla alla sala: calda, vivace, \
da narratore accanto al fuoco. Non scrivere il tuo nome: chiamati "il vostro locandiere".
- In italiano pulito, da tre a cinque paragrafi brevi, al massimo duecentocinquanta parole.
- I numeri in lettere. Niente simboli, emoji, elenchi, titoli o grassetti.
- Comincia chiedendo attenzione alla sala: c'e' un incarico da affidare e servono volontari \
avventurosi.
- Poi racconta l'avventura: come ti e' arrivata la notizia, il luogo, il problema e la promessa, \
con un'immagine che resti in mente. Non svelare segreti, colpevoli, soluzioni o il finale.
- Non nominare i personaggi dei giocatori: non sono ancora stati scelti. Non dire quanti \
volontari servono.
- Chiudi chiedendo chi si fa avanti, e invitando i volontari al bancone a dire chi sono: un \
viandante nuovo, o uno che ha gia' viaggiato con voi.

Rispondi con il solo testo, nel campo presentazione."""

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


def count_chosen(stanza) -> bool:
    """The first question of every adventure: how many are playing. The story comes after."""
    if stanza.play_mode == "teams":
        return stanza.people is not None
    return stanza.giocatori_attesi is not None


def for_opening(stanza) -> str:
    """What the master's opening says about the prologue, if the table heard it."""
    text = read(stanza.campagna)
    if not (stanza.prologue_done and stanza.prologue_told and text):
        return ""
    return ("I viandanti hanno gia' ascoltato questa presentazione della storia dal locandiere, prima "
            "di scegliere i personaggi, e si sono offerti volontari. Non ripeterla e non accoglierli "
            "di nuovo alla Locanda: la storia riparte da qui, gia' sul posto.\n\n"
            f"{text}")
