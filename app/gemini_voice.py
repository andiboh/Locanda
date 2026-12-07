"""The Gemini voice: the master's story read by an actor, not by an announcer.

The Google voice (app/voce.py) reads well but flat: it cannot act. Gemini's
text-to-speech models take, next to the words, a few words on HOW to say them
(the "style"): warm and theatrical for the innkeeper, whispered for a ghost.
So the same key of the portraits (GEMINI_API_KEY) gives the story a cast:

- the narrator, Pieraldo, always with the same voice (Fenrir, chosen by Andrea
  on the 7/12 after listening to them in AI Studio);
- every non player character with a voice of their own, taken from a small
  catalogue the first time they speak in the comic ("Name: «words»") and kept
  for the whole campaign, so a character who comes back is known by ear too.

Who speaks is decided here, on the server, from the text the master wrote: a
paragraph that starts with a name and a colon is a line of that character
(the same convention as the comic, app/static/comic.js).

Gemini gives back WAV audio (24 kHz, 16 bit, mono): about 48 kilobytes per
second, heavier than the MP3 of the Google voice but fine on the home Wi-Fi.
Older models give raw PCM: then we add the WAV header ourselves.

Price (December 2026): Google counts 25 audio tokens per second of speech, at
9 dollars per million for gemini-3.8-flash-tts until the 31/12/2026 and 18
from the 1/1/2027. One minute of voice is about 1.3 cents, then 2.7.
"""

import base64
import logging
import os
import re
import struct
import unicodedata
from datetime import date

import httpx

log = logging.getLogger("locanda.voce_gemini")

# The speech models are only in the v1beta API (Google, 3.8 TTS model card).
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODEL = "gemini-3.8-flash-tts"

# Dollars per million tokens: (text in, audio out), before and from the 1/1/2027.
PRICES = {
    "gemini-3.8-flash-tts": ((0.50, 9.00), (1.00, 18.00)),
    "gemini-3.8-flash-lite-tts": ((0.50, 6.00), (1.00, 12.00)),
    "gemini-2.5-flash-tts": ((0.50, 10.00), (0.50, 10.00)),
    "gemini-2.5-pro-tts": ((1.00, 20.00), (1.00, 20.00)),
}
PRICE_CHANGE = date(2027, 1, 1)
AUDIO_TOKENS_PER_SECOND = 25

# The narrator: Pieraldo, or whoever the master is tonight.
NARRATOR_VOICE = "Fenrir"
NARRATOR_STYLE = ("Narratore caldo e un po' teatrale, come un vecchio locandiere che racconta davanti al fuoco: "
                  "pause prima dei momenti importanti, italiano naturale, non da annunciatore.")
LINE_STYLE = ("Recita la battuta come un attore, in italiano naturale, con l'emozione che chiedono le parole.")

# The cast for the non player characters, chosen by Andrea on the 7/12. The
# word next to each voice is Google's own description, in Italian: the TV
# shows it in the settings, so whoever changes a voice knows what to expect.
MALE_VOICES = {
    "Puck": "allegra",
    "Algenib": "roca",
    "Enceladus": "sussurrata",
    "Sadaltager": "saggia",
    "Alnilam": "decisa",
}
FEMALE_VOICES = {
    "Gacrux": "matura",
    "Leda": "giovanile",
    "Sulafat": "calda",
    "Despina": "vellutata",
    "Laomedeia": "allegra",
}
CATALOGUE = {NARRATOR_VOICE: "eccitabile", **MALE_VOICES, **FEMALE_VOICES}

# A few words in a name say a lot about the voice it needs. Checked in order,
# on the whole name in lower case: the first that matches wins.
ROLE_HINTS = (
    (("strega", "nonna", "regina", "vecchia", "madre", "badessa", "zia"), "Gacrux"),
    (("bambina", "ragazza", "piccola", "fatina", "principessa"), "Leda"),
    (("bambino", "ragazzo", "piccolo", "folletto", "elfetto"), "Puck"),
    (("ombra", "spettro", "spirito", "fantasma", "sussurro", "voce"), "Enceladus"),
    (("guardia", "cavaliere", "capitano", "sergente", "comandante", "soldato", " re "), "Alnilam"),
    (("nano", "pirata", "bandito", "marinaio", "brigante", "fabbro", "orco"), "Algenib"),
    (("mago", "saggio", "nonno", "maestro", "eremita", "vecchio", "frate", "priore"), "Sadaltager"),
    (("locandiera", "cuoca", "guaritrice", "fornaia", "ostessa"), "Sulafat"),
    (("dama", "contessa", "duchessa", "incantatrice", "elfa", "sacerdotessa"), "Despina"),
)
FEMALE_WORDS = {"signora", "donna", "madama", "monna", "suor", "suora", "sorella", "mamma", "lady", "dama",
                "zia", "nonna", "regina", "strega", "principessa", "contessa", "duchessa", "capitana"}
MALE_WORDS = {"signor", "signore", "messer", "mastro", "ser", "sir", "padre", "frate", "fra", "don", "zio",
              "nonno", "re", "principe", "conte", "duca", "capitano", "fratello", "papà"}
# Italian men's names that end with an "a".
MALE_NAMES_IN_A = {"andrea", "luca", "nicola", "mattia", "elia", "tobia", "enea", "battista", "barnaba",
                   "geremia", "zaccaria", "giona", "isaia", "evangelista", "gianluca", "pasqua", "bonaventura"}

# A paragraph that is a line: "Mastro Oreste: «Benvenuti!»" (static/comic.js).
LINE = re.compile(r"^\s*\**([^\s:«»\"“*][^:«»\n*]{0,39}?)\**\s*:\s*(?=[«\"“])")


class GeminiVoiceError(Exception):
    """Gemini did not give the audio: the TV falls back on the browser voice."""


def api_key() -> str | None:
    return os.environ.get("GEMINI_API_KEY") or None


def available() -> bool:
    return api_key() is not None


def model() -> str:
    return os.environ.get("LOCANDA_MODELLO_VOCE", DEFAULT_MODEL)


def narrator_voice() -> str:
    return os.environ.get("LOCANDA_VOCE_MASTER", NARRATOR_VOICE)


def price(text_tokens: int, audio_tokens: int, today: date | None = None) -> float:
    before, after = PRICES.get(model(), PRICES[DEFAULT_MODEL])
    text_price, audio_price = after if (today or date.today()) >= PRICE_CHANGE else before
    return (text_tokens * text_price + audio_tokens * audio_price) / 1_000_000


# Who speaks ------------------------------------------------------------------

def speaker_of(text: str) -> tuple[str | None, str]:
    """('Mastro Oreste', '«Benvenuti!»') for a line; (None, text) for the narrator."""
    match = LINE.match(text)
    if not match:
        return None, text
    return match.group(1).strip(), text[match.end():].strip()


def paragraph_of(piece: str, stories: list[str]) -> str | None:
    """The paragraph of a master story that contains this piece of text.

    The TV reads a long paragraph in more than one piece: only the first one
    starts with the name of who speaks, so we look at the whole paragraph.
    """
    for story in stories:
        if not story or piece not in story:
            continue
        for paragraph in re.split(r"\n+", story):
            if piece in paragraph:
                return paragraph
    return None


def fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")


def is_female(name: str) -> bool:
    """A guess from the name alone: good enough to start, and the TV can change it."""
    words = [w for w in re.split(r"[\s'’.-]+", fold(name)) if w]
    for word in words:
        if word in FEMALE_WORDS:
            return True
        if word in MALE_WORDS:
            return False
    # The first word that is a real name: "la Vecchia Berta" -> berta.
    names = [w for w in words if w not in {"la", "il", "lo", "di", "del", "della", "dei", "da", "l"}]
    if not names:
        return False
    first = names[0]
    return first.endswith("a") and first not in MALE_NAMES_IN_A


def choose_voice(name: str, taken: dict[str, str]) -> str:
    """The voice for a character who speaks for the first time.

    First the hints in the name (a witch, a guard, a ghost), then the least
    used voice of the right kind, in the order of the catalogue: so the first
    characters of an evening all sound different.
    """
    low = " " + fold(name) + " "
    for words, voice in ROLE_HINTS:
        if any(w in low for w in words):
            return voice
    voices = list(FEMALE_VOICES if is_female(name) else MALE_VOICES)
    used = list(taken.values())
    return min(voices, key=lambda v: (used.count(v), voices.index(v)))


def voice_for(name: str | None, stanza) -> tuple[str, str]:
    """(voice, style) for who speaks; a new character gets a voice and keeps it."""
    from app import innkeeper  # here, not at the top: innkeeper imports the room

    master = innkeeper.name_of(stanza) if stanza.master != "umano" else ""
    if name is None or (master and fold(name) == fold(master)):
        return narrator_voice(), NARRATOR_STYLE
    key = name.strip()
    voices = stanza.npc_voices
    if key not in voices:
        voices[key] = choose_voice(key, voices)
        stanza.salva()
    return voices[key], LINE_STYLE


# The call to Google -----------------------------------------------------------

def request_body(text: str, voice: str, style: str) -> dict:
    """The request for one piece of story, with one voice.

    The 3.8 models take the style next to the text (speech_metadata): written
    inside the text, they would read it aloud. The older ones want it in front.
    """
    if model().startswith("gemini-2"):
        part = {"text": f"{style}\n\n{text}"}
    else:
        part = {"text": text, "speechMetadata": {"style": style}}
    return {
        "contents": [{"role": "user", "parts": [part]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
        },
    }


def wav(pcm: bytes, rate: int = 24000) -> bytes:
    """Raw 16 bit mono PCM with the 44 bytes of header that make it a WAV file."""
    header = b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVE"
    header += b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
    header += b"data" + struct.pack("<I", len(pcm))
    return header + pcm


def audio_of(data: dict) -> bytes:
    """The WAV in Google's answer, whatever form it has."""
    for candidate in data.get("candidates", []):
        for part in candidate.get("content", {}).get("parts", []):
            inline = part.get("inlineData") or part.get("inline_data")
            if not inline or not inline.get("data"):
                continue
            audio = base64.b64decode(inline["data"])
            if audio[:4] == b"RIFF":
                return audio
            mime = inline.get("mimeType") or inline.get("mime_type") or ""
            rate = re.search(r"rate=(\d+)", mime)
            return wav(audio, int(rate.group(1)) if rate else 24000)
    raise GeminiVoiceError("Gemini non ha mandato l'audio.")


async def synthesize(text: str, voice: str, style: str) -> tuple[bytes, float]:
    """The WAV audio of a piece of story, and what it cost in dollars."""
    if not available():
        raise GeminiVoiceError("Manca GEMINI_API_KEY nel file .env.")
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            answer = await client.post(GEMINI_URL.format(model=model()), json=request_body(text, voice, style),
                                       headers={"x-goog-api-key": api_key() or ""})
    except httpx.HTTPError as error:
        raise GeminiVoiceError(f"Gemini non risponde: {error}") from error
    if answer.status_code != 200:
        log.warning("Voce Gemini non riuscita, Google ha risposto %s: %s", answer.status_code, answer.text[:500])
        raise GeminiVoiceError(f"Google ha risposto {answer.status_code}: controlla la chiave e il modello "
                               f"({model()}) nel file .env.")
    data = answer.json()
    audio = audio_of(data)
    usage = data.get("usageMetadata") or {}
    audio_tokens = usage.get("candidatesTokenCount")
    if not audio_tokens:
        # No count from Google: the length of the audio says it (48000 bytes a second).
        audio_tokens = round(max(len(audio) - 44, 0) / 48000 * AUDIO_TOKENS_PER_SECOND)
    return audio, price(usage.get("promptTokenCount", len(text) // 4), audio_tokens)
