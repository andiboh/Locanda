"""What the shops ask to others: words to Claude, portraits to the drawing function.

A request on Cloudflare has a few milliseconds of computing and, after the answer,
thirty seconds to finish what it started: enough to wait for Claude, not for Google,
which can take a minute. So the portrait is handed over to a small function inside
Supabase (functions/draw), which has the time to wait, and the page looks at the wall
until it is there.
"""

import json
import logging
import time

from fastapi import HTTPException
from pydantic import BaseModel

from app.face_ideas import Ask
from app.portrait_words import DEFAULT_MODEL, EXTENSIONS, MARGIN, PRICE_PER_IMAGE
from archive import Archive, ArchiveError
from workers import fetch

log = logging.getLogger("botteghe")

CLAUDE_URL = "https://api.anthropic.com/v1/messages"
CLAUDE_MODEL = "claude-haiku-5-5"
CLAUDE_PRICE = {"input_tokens": 0.10, "output_tokens": 0.50}   # dollars per million, December 2026
MAX_IMAGE = 6 * 1024 * 1024
# A portrait still waiting after this long will never arrive: the drawing function
# is stopped by Supabase after 150 seconds.
LOST_AFTER = 240


class Picture(BaseModel):
    tipo: str
    dati: str


def setting(env, name: str) -> str:
    """A setting of the Worker, or an empty string if it was never written."""
    value = getattr(env, name, None)
    return value if isinstance(value, str) else ""


def tidy(text: str, longest: int = 120) -> str:
    return " ".join(text.split())[:longest]


def missing(env) -> list[str]:
    return [name for name, key in (("il pittore (DRAW_SECRET)", "DRAW_SECRET"),
                                   ("la chiave di Claude", "ANTHROPIC_API_KEY")) if not setting(env, key)]


# Money ----------------------------------------------------------------------------

def model(env) -> str:
    return setting(env, "PORTRAIT_MODEL") or DEFAULT_MODEL


def portrait_cost(env) -> float:
    return round(PRICE_PER_IMAGE.get(model(env), 0.07) * MARGIN, 4)


def portraits_left(env, limit: float, spent: float) -> int:
    # The small addition is for the rounding of decimal numbers.
    return max(0, int((limit - spent) / portrait_cost(env) + 1e-6))


# Claude -----------------------------------------------------------------------------

def claude(env, pay) -> Ask | None:
    """The question to Claude, or None without a key. `pay` receives the cost in dollars."""
    key = setting(env, "ANTHROPIC_API_KEY")
    if not key:
        return None

    async def ask(instructions: str, request: str, schema: dict) -> dict:
        answer = await fetch(CLAUDE_URL, method="POST", headers={
            "x-api-key": key, "anthropic-version": "2026-10-21", "content-type": "application/json",
        }, body=json.dumps({
            "model": CLAUDE_MODEL, "max_tokens": 4000, "system": instructions,
            "messages": [{"role": "user", "content": request}], "thinking": {"type": "adaptive"},
            "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": schema}}}))
        text = await answer.text()
        if not answer.ok:
            raise RuntimeError(f"{answer.status} {text[:200]}")
        message = json.loads(text)
        await pay(sum(message["usage"].get(kind, 0) * price for kind, price in CLAUDE_PRICE.items()) / 1_000_000)
        if message["stop_reason"] != "end_turn":
            raise RuntimeError(f"stopped: {message['stop_reason']}")
        return json.loads(next(block["text"] for block in message["content"] if block["type"] == "text"))
    return ask


# The painter ----------------------------------------------------------------------------

def checked(image: Picture | None, source: str) -> dict | None:
    """The image given with a request, ready for Google; None when starting from nothing.

    It stays written in base64, as it arrived and as Google wants it: reading its bytes
    here would only waste the little computing time there is."""
    if source == "zero":
        return None
    if image is None:
        raise HTTPException(422, "Manca l'immagine da cui partire.")
    if image.tipo not in EXTENSIONS:
        raise HTTPException(400, "L'immagine deve essere PNG, JPEG o WebP.")
    data = image.dati.rsplit(",", 1)[-1]
    if len(data) > MAX_IMAGE * 4 / 3:
        raise HTTPException(400, "L'immagine è troppo grande: al massimo sei megabyte.")
    return {"mime_type": image.tipo, "data": data}


async def draw(env, archive: Archive, finish: str, ending: dict, file: str, card_and_prompt, image: dict | None) -> None:
    """Hands a portrait over to the drawing function. It never raises: the result is on the wall.

    `finish` is the function of the database that closes the portrait, `ending` what it
    must be told; `card_and_prompt` is still to be awaited, because Claude writes it.
    The card (title, line...) completes the ending."""
    try:
        card, prompt = await card_and_prompt
        answer = await fetch(f"{archive.url}/functions/v1/draw", method="POST", headers={
            "content-type": "application/json", "x-draw-secret": setting(env, "DRAW_SECRET"),
        }, body=json.dumps({"finish": finish, "ending": {**ending, **card}, "file": file, "model": model(env),
                            "prompt": prompt, "image": image}))
        if answer.ok:
            return
        log.error("The painter refused the work: %s %s", answer.status, (await answer.text())[:200])
    except Exception:
        log.exception("The work never reached the painter")
    try:
        await archive.call(finish, **ending, new_state="failed", file="", refund=True,
                           error="Il pittore non risponde: riprova tra poco.")
    except ArchiveError:
        log.exception("The portrait stays waiting: it will be given up later")


async def give_up(archive: Archive, table: str, portraits: list[dict], **owner) -> None:
    """Portraits that will never arrive: marked as failed, here and in the archive.

    The money is not given back: Google may have drawn, and charged."""
    oldest = int((time.time() - LOST_AFTER) * 1000)
    lost = {"state": "failed", "error": "Il pittore è stato interrotto: chiedilo di nuovo."}
    late = [p for p in portraits if p["state"] == "waiting" and p["id"] < oldest]
    if late:
        await archive.change(table, lost, state="eq.waiting", id=f"lt.{oldest}", **owner)
        for portrait in late:
            portrait.update(lost)
