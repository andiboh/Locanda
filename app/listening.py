"""Listening: a player's spoken action turned into text by Google Gemini.

The phone has a microphone button next to "Invia". Most of the time the phone
itself turns the voice into text, with the browser's speech recognition (Chrome
on Android, Safari on iPhone): it is free and nothing reaches our server.

Some browsers cannot do that: Firefox, the small browsers inside the apps that
read QR codes, an iPhone with Siri turned off. Then the phone records the
voice (a few seconds of audio) and sends it here; we ask Gemini to write it
down and send the text back. The player sees it in the box and can correct it
before sending, exactly as with the browser's recognition.

The key is the same GEMINI_API_KEY of the portraits. Listening costs very
little: Google counts 32 tokens per second of audio, so thirty seconds are
about a thousand tokens, a twentieth of a cent.
"""

import base64
import logging
import os

import httpx

log = logging.getLogger("locanda.ascolto")

GEMINI_URL = "https://generativelanguage.googleapis.com/v1/models/{model}:generateContent"
# The model can be changed from .env: Google renames its models often.
DEFAULT_MODEL = "gemini-3.1-flash-lite"
# Dollars per million tokens of audio in input, and of text in output
# (Google prices, December 2026). Only to show an estimate in the bill.
PRICES = {"gemini-3.1-flash-lite": (0.50, 1.50), "gemini-2.5-flash-lite": (0.30, 0.40)}
TOKENS_PER_SECOND = 32
# Thirty seconds of compressed audio stay well under one megabyte: two is the
# limit, so a phone cannot make us send Google anything big.
MAX_AUDIO_BYTES = 2 * 1024 * 1024
MAX_SECONDS = 60
# What the phones record: Chrome and Firefox make WebM with Opus, Safari makes
# MP4 with AAC. Google lists its own names for the types it reads.
AUDIO_TYPES = {"audio/webm": "audio/webm", "audio/ogg": "audio/ogg", "audio/mp4": "audio/m4a",
               "audio/m4a": "audio/m4a", "audio/aac": "audio/aac", "audio/wav": "audio/wav",
               "audio/mpeg": "audio/mpeg"}

PROMPT = (
    "This is a player of a tabletop role-playing game, speaking Italian, telling the game master what "
    "their character does. The speaker may be a small child. Write down exactly what they say, in "
    "Italian, with normal punctuation. Do not answer, do not translate, do not add anything. "
    "If nothing can be understood, write nothing."
)


class ListeningError(Exception):
    """The audio could not be written down: the message says why, in Italian, for the phone."""


def api_key() -> str | None:
    return os.environ.get("GEMINI_API_KEY") or None


def available() -> bool:
    return api_key() is not None


def always_google() -> bool:
    """LOCANDA_ASCOLTO=google in .env: every phone records and Gemini listens,
    even where the browser could do it by itself (it may understand children better)."""
    return available() and os.environ.get("LOCANDA_ASCOLTO", "").strip().lower() == "google"


def model() -> str:
    return os.environ.get("LOCANDA_MODELLO_ASCOLTO", DEFAULT_MODEL)


def google_type(mime: str) -> str | None:
    """'audio/webm;codecs=opus' -> 'audio/webm'; None for what Google does not read."""
    return AUDIO_TYPES.get(mime.split(";")[0].strip().lower())


def price(seconds: float, output_tokens: int = 50) -> float:
    audio_price, text_price = PRICES.get(model(), PRICES[DEFAULT_MODEL])
    tokens = max(seconds, 1) * TOKENS_PER_SECOND
    return (tokens * audio_price + output_tokens * text_price) / 1_000_000


async def transcribe(audio: bytes, mime: str) -> tuple[str, int]:
    """Asks Gemini to write down the audio. Returns the text and the output tokens."""
    if not available():
        raise ListeningError("L'ascolto con Google non è attivo: manca GEMINI_API_KEY nel file .env.")
    kind = google_type(mime)
    if kind is None:
        raise ListeningError("Questo telefono registra in un formato che Google non legge.")
    if not audio:
        raise ListeningError("Non è arrivato niente: riprova.")
    if len(audio) > MAX_AUDIO_BYTES:
        raise ListeningError("Registrazione troppo lunga: dillo in poche frasi.")
    body = {
        "contents": [{"parts": [{"text": PROMPT},
                                {"inline_data": {"mime_type": kind, "data": base64.b64encode(audio).decode()}}]}],
        # A low temperature: we want the words that were said, not creative ones.
        "generationConfig": {"temperature": 0, "maxOutputTokens": 400},
    }
    answer = await ask_google(body)
    if answer.status_code != 200:
        log.warning("Ascolto non riuscito, Google ha risposto %s: %s", answer.status_code, answer.text[:500])
        raise ListeningError(f"Google ha risposto {answer.status_code}: controlla la chiave e il modello "
                             f"({model()}) nel file .env.")
    data = answer.json()
    words = []
    for candidate in data.get("candidates", []):
        for part in candidate.get("content", {}).get("parts", []):
            if part.get("text") and not part.get("thought"):
                words.append(part["text"])
        if words:
            break
    output_tokens = (data.get("usageMetadata") or {}).get("candidatesTokenCount", 0) or 0
    return " ".join(w.strip() for w in words).strip(), output_tokens


async def ask_google(body: dict) -> httpx.Response:
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            return await client.post(GEMINI_URL.format(model=model()), json=body,
                                     headers={"x-goog-api-key": api_key() or ""})
    except httpx.HTTPError as error:
        raise ListeningError("Google non risponde: riprova o scrivi l'azione.") from error
