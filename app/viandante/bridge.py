"""Everything the factory borrows from the Locanda. The only file that imports it."""

import logging
import os
from collections.abc import Awaitable, Callable
from pathlib import Path
from types import SimpleNamespace

import httpx

from app import campagne, portraits

log = logging.getLogger("locanda.viandante")

EXTENSIONS = portraits.EXTENSIONS


class FactoryError(Exception):
    """Something could not be done: the message says why, in Italian, for the page."""

    def __init__(self, message: str, billed: bool = False, reason: str = ""):
        super().__init__(message)
        self.reason = reason  # what Google said, as it is, to understand it later
        self.billed = billed  # Google may have painted, and charged, all the same


def data_folder() -> Path:
    # The underscore keeps it apart: no campaign folder ever starts with one.
    return campagne.cartella_campagne() / "_viandante"


def slug(name: str) -> str:
    return campagne.da_nome_a_id(name)


def can_paint() -> bool:
    return portraits.api_key() is not None


def model() -> str:
    return os.environ.get("VIANDANTE_MODELLO") or portraits.model()


# How much more a 2K picture costs than a 1K one (Google prices, December 2026:
# 0.101 dollars instead of 0.067 with gemini-3.1-flash-image).
LARGE = 1.51


def price(large: bool = False) -> float:
    """Dollars for one picture, as Google publishes them."""
    return portraits.PRICE_PER_IMAGE.get(model(), 0.07) * (LARGE if large else 1)


def writer(claude, empty_bill: Callable[[], dict], model: str,
           pay: Callable[[float], None]) -> Callable[[str, str, dict], Awaitable[dict]] | None:
    """Claude as a function: ask(instructions, request, schema). `pay` gets the dollars of each call."""
    if claude is None:
        return None

    async def ask(instructions: str, request: str, schema: dict) -> dict:
        bill = SimpleNamespace(costi=empty_bill(), codice="viandante")
        try:
            return await claude.risposta_json(bill, model, instructions, request, schema, max_tokens=4000, effort="low")
        finally:
            pay(bill.costi["dollari"])
    return ask


_REFUSED = {"SAFETY", "IMAGE_SAFETY", "PROHIBITED_CONTENT", "IMAGE_PROHIBITED_CONTENT", "BLOCKLIST", "SPII"}
_COPIED = {"RECITATION", "IMAGE_RECITATION"}


def no_image(payload: dict) -> FactoryError:
    """Why an answer has no picture, and what is worth doing about it."""
    block = (payload.get("promptFeedback") or {}).get("blockReason")
    candidate = next(iter(payload.get("candidates") or []), {})
    code = str(block or candidate.get("finishReason") or "nessun motivo")[:40]
    said = " ".join(part["text"] for part in (candidate.get("content") or {}).get("parts") or []
                    if part.get("text") and not part.get("thought"))
    reason = " ".join(f"{code} {candidate.get('finishMessage') or ''} {said}".split())[:500]
    log.warning("Fabbrica del viandante: nessuna immagine da Google: %s, token %s", reason, payload.get("usageMetadata"))
    if code == "MAX_TOKENS":
        # Google charges what was used. How much is less clear: the whole picture is counted, to be safe.
        return FactoryError("Gemini ha finito lo spazio ragionando, prima di dipingere. Riprova. "
                            f"Google fa pagare anche questo tentativo, quindi è contato nella spesa. ({code})", True, reason)
    if block or code in _REFUSED:
        text = "Un filtro di sicurezza di Google ha fermato l'immagine. Riprova una volta; se succede ancora, usa parole meno forti."
    elif code in _COPIED:
        text = "Per Google l'immagine somigliava troppo a una che esiste già. Riprova, o cambia un po' la descrizione."
    else:
        text = "Google non ha dipinto niente. Riprova; se succede ancora, cambia un po' la descrizione."
    return FactoryError(f"{text} Questo tentativo non è contato nella spesa. ({code})", reason=reason)


async def paint(parts: list[dict], ratio: str, large: bool = False) -> tuple[bytes, str]:
    """One picture from Gemini, with its type."""
    # Reasoning before painting helps with poses and layers: by default it is at its lowest.
    options = {"thinkingConfig": {"thinkingLevel": "high"},
               "imageConfig": {"aspectRatio": ratio, **({"imageSize": "2K"} if large else {})}}
    while True:
        body = {"contents": [{"parts": parts}],
                "generationConfig": {"responseModalities": ["TEXT", "IMAGE"], **options}}
        try:
            answer = await portraits.ask_google(body, model())
        except portraits.PortraitError as error:
            cause = error.__cause__
            # The line dropped after the request had left: the picture may exist, unseen.
            lost = isinstance(cause, httpx.HTTPError) and not isinstance(
                cause, (httpx.ConnectError, httpx.ConnectTimeout))
            raise FactoryError(str(error), billed=lost) from error
        if answer.status_code != 400 or not options:
            break
        # Models differ on the options they take: without the one refused the request is
        # sent again, and its words already say the shape.
        if "thinking" in answer.text.lower() and "thinkingConfig" in options:
            del options["thinkingConfig"]
        elif portraits.refuses_options(answer.text) and "imageConfig" in options:
            if "imageSize" in options["imageConfig"]:
                options["imageConfig"] = {"aspectRatio": ratio}
            else:
                del options["imageConfig"]
        else:
            break
    if answer.status_code == 429:
        raise FactoryError("Google dice che le richieste o il credito sono finiti (429). Riprova più tardi, "
                           "o controlla il saldo su AI Studio.")
    if answer.status_code != 200:
        raise FactoryError(f"Google ha risposto {answer.status_code}: controlla la chiave e il modello ({model()}).")
    payload = answer.json()
    image, mime = portraits.first_image(payload)
    if image is None:
        raise no_image(payload)
    return image, mime
