"""Inventing a subject by answering questions.

The page asks one question at a time, with an answer already written: one likes
it, asks for another or writes one's own. The first questions come from
static/questions.json, so there is never a wait; meanwhile Claude, if there is
one, prepares others that fit what was already decided. At the end the answers
become the description the pictures are painted from.

Without Claude everything still works, only less to the point. Claude arrives
from outside (routes.build) as a function: ask(instructions, request, schema).
"""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path

from app.viandante import archive, rules
from app.viandante.bridge import FactoryError

log = logging.getLogger("locanda.viandante")

Ask = Callable[[str, str, dict], Awaitable[dict]]

SECONDS = 15
MAX_ANSWERS = 12
BANK = json.loads((Path(__file__).resolve().parent / "static" / "questions.json").read_text(encoding="utf-8"))
WHAT = {rules.CHARACTER: "un personaggio", rules.ENEMY: "un nemico", rules.PLACE: "un ambiente"}

_WORLD = (
    "Lavori alle immagini de \"Le avventure del viandante\", un gioco di ruolo fiabesco, poetico e un po' misterioso, "
    "illustrato come un libro per ragazzi e adatto anche ai bambini: niente sangue, niente orrore. Scrivi in italiano, "
    "con parole semplici e concrete. Conta solo ciò che si può DISEGNARE: niente passato, nomi o pensieri che non si "
    "vedono. Un nemico può fare paura e insieme tenerezza. In un ambiente non ci sono persone né animali. "
    "Non parlare mai di stile del disegno, inquadratura o sfondo della figura. "
)
_ASK_MORE = _WORLD + (
    "Stiamo inventando {what} una domanda alla volta. Prepara 5 domande sorprendenti ma utili a disegnarlo, ognuna su "
    "un argomento diverso tra quelli elencati e non ancora decisi; con \"altro\" puoi fare una domanda tua, nata dalle "
    "risposte. Ogni domanda ha al massimo 12 parole e 4 proposte di risposta molto diverse tra loro, ognuna di 4-18 "
    "parole, pronte da accettare così come sono. Le proposte devono stare bene con tutto ciò che è già deciso e non "
    "contraddirlo. Non ripetere le proposte già viste."
)
_ASK_AGAIN = _WORLD + (
    "Stiamo inventando {what} una domanda alla volta. Le proposte già viste non convincono: per la domanda indicata "
    "dai una sola domanda, identica, con 6 proposte nuove, molto diverse tra loro e da quelle già viste, di 4-18 parole "
    "ognuna, coerenti con ciò che è già deciso."
)
_DESCRIBE = _WORLD + (
    "Da queste risposte scrivi la descrizione di {what} per chi lo dipingerà: da 3 a 6 frasi, al massimo 90 parole, "
    "in ordine dal più importante al dettaglio. Tieni TUTTO ciò che è stato deciso, senza cambiarlo; aggiungi solo il "
    "poco che serve a legarlo (per esempio colori precisi). Se tiene qualcosa, di' in quale mano. Proponi anche un nome "
    "breve e originale, di fantasia, diverso da quelli già usati, e da 3 a 5 etichette di una parola per ritrovarlo."
)

_TEXT = {"type": "string"}
_TEXTS = {"type": "array", "items": _TEXT}


def _schema(**properties) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def topics(kind: str) -> list[str]:
    if kind not in BANK:
        raise FactoryError("Serve un tipo: personaggio, nemico o ambiente.")
    return [q["topic"] for q in BANK[kind]] + ["altro"]


async def _claude(ask: Ask | None, instructions: str, request: dict, schema: dict) -> dict | None:
    """Claude's answer, or None for any reason: the page goes on without it."""
    if ask is None or archive.left() <= 0:
        return None
    try:
        return await asyncio.wait_for(ask(instructions, json.dumps(request, ensure_ascii=False), schema), SECONDS)
    except Exception as error:  # expired key, network, refusal, time: always the same way out
        log.warning("Fabbrica del viandante: Claude non risponde (%s: %s)", type(error).__name__, error)
        return None


def _short(text: str, longest: int) -> str:
    return " ".join(text.split())[:longest]


def _decided(answers: list[dict]) -> list[dict]:
    return [{"domanda": _short(a["question"], 160), "risposta": _short(a["answer"], 300)} for a in answers[:MAX_ANSWERS]]


async def more(kind: str, answers: list[dict], seen: list[str], again: dict | None, ask: Ask | None) -> list[dict]:
    """New questions with their ideas, or new ideas for the question `again`. Empty without Claude."""
    known = topics(kind)
    done = {a["topic"] for a in answers} - {"altro"}
    request = {"già_deciso": _decided(answers), "proposte_già_viste": [_short(s, 160) for s in seen[-40:]]}
    if again:
        request["domanda"] = {"topic": again["topic"], "question": _short(again["question"], 160)}
    else:
        request["argomenti"] = [t for t in known if t not in done]
    one = _schema(topic={"type": "string", "enum": known}, question=_TEXT, ideas=_TEXTS)
    answer = await _claude(ask, (_ASK_AGAIN if again else _ASK_MORE).format(what=WHAT[kind]), request,
                           _schema(questions={"type": "array", "items": one})) or {}
    found = []
    for q in answer.get("questions", []):
        ideas = list(dict.fromkeys(i for i in (_short(i, 200) for i in q["ideas"]) if i and i not in seen))
        if ideas and q["question"].strip() and (again or q["topic"] not in done):
            found.append({"topic": q["topic"], "question": _short(q["question"], 160), "ideas": ideas})
    return found[:1] if again else found


async def describe(kind: str, answers: list[dict], ask: Ask | None) -> dict:
    """The answers as one description, with a name to change at will."""
    topics(kind)
    if not answers:
        raise FactoryError("Rispondi almeno a una domanda.")
    names = [s["name"] for s in archive.subjects()]
    answer = await _claude(ask, _DESCRIBE.format(what=WHAT[kind]), {"risposte": _decided(answers), "nomi_già_usati": names},
                           _schema(name=_TEXT, description=_TEXT, tags=_TEXTS))
    if answer and answer["description"].strip():
        return {"name": _short(answer["name"], 60), "description": _short(answer["description"], 2000), "tags": answer["tags"][:5]}
    # Without Claude: the answers one after the other, each one a sentence.
    sentences = [_short(a["answer"], 300).rstrip(".") for a in answers[:MAX_ANSWERS]]
    return {"name": "", "description": " ".join(f"{s[:1].upper()}{s[1:]}." for s in sentences if s), "tags": []}
