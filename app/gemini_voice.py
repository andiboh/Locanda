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

How many requests (7/12 evening). On the first paid tier Google gives every
speech model only 100 requests a day, whatever the credit: one request per
paragraph used them up in two games. So the TV asks for the first paragraph
of each story alone (the voice starts at once) and for all the rest in one go
while the first is read. Here the rest becomes as few requests as possible:
Gemini reads a dialogue with two voices in one request, so the narrator and
one character stay together; a third voice opens another request, and the
pieces are joined into one WAV. When a model has no requests left (answer
429) the next one in LOCANDA_MODELLI_VOCE_RISERVA takes over, each with its
own 100; when all are over, the Google voice, then the browser's.

Price (December 2026): Google counts 25 audio tokens per second of speech, at
9 dollars per million for gemini-3.8-flash-tts until the 31/12/2026 and 18
from the 1/1/2027. One minute of voice is about 1.3 cents, then 2.7.
"""

import asyncio
import base64
import logging
import os
import re
import struct
import time
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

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
    # The preview of the 3.1 costs about twice the 3.8 (AI Studio, 7/12).
    "gemini-3.1-flash-tts": ((1.00, 18.00), (1.00, 18.00)),
}
# When the first model has no requests left, these follow, in order: all the
# five speech models open to Andrea's key (7/12), each with its own 100
# requests a day, so about 500 a day in all. The cheaper first; the 3.1
# preview and the 2.5 pro cost about twice as much, so they come last.
DEFAULT_RESERVES = ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts", "gemini-2.5-flash-preview-tts",
                    "gemini-3.1-flash-tts-preview", "gemini-2.5-pro-preview-tts")
# Gemini reads a dialogue of two voices at most in one request.
MAX_VOICES_PER_REQUEST = 2
# The longest text the TV may send in one request (the rest of a story).
MAX_CHARS = 5000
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


def models() -> list[str]:
    """The model of tonight, then its reserves, without repeats."""
    written = os.environ.get("LOCANDA_MODELLI_VOCE_RISERVA")
    reserves = [m.strip() for m in written.split(",")] if written is not None else list(DEFAULT_RESERVES)
    chain = []
    for name in [model(), *reserves]:
        if name and name not in chain:
            chain.append(name)
    return chain


def price(text_tokens: int, audio_tokens: int, today: date | None = None, model_name: str | None = None) -> float:
    name = model_name or model()
    # "gemini-2.5-flash-preview-tts" costs as "gemini-2.5-flash-tts".
    plain = name.replace("-preview", "")
    before, after = PRICES.get(name) or PRICES.get(plain) or PRICES[DEFAULT_MODEL]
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




# From a text to turns and requests -----------------------------------------------

@dataclass
class Turn:
    """A stretch of the text read by one voice: a paragraph, or more in a row."""
    text: str
    voice: str
    style: str
    end: int  # where it ends in the text the TV sent, in characters


def turns_of(text: str, stanza, stories: list[str]) -> list[Turn]:
    """Who reads what: the narrator his paragraphs, each character their lines.

    The text can start in the middle of a long line (the TV cut the first
    paragraph of a story at the end of a sentence): its paragraph in the
    stories says who was speaking.
    """
    turns: list[Turn] = []
    for number, match in enumerate(re.finditer(r"[^\n]+", text)):
        paragraph = match.group(0)
        if not paragraph.strip():
            continue
        who, words = speaker_of(paragraph)
        if who is None and number == 0:
            whole = paragraph_of(paragraph.strip(), stories)
            who = speaker_of(whole)[0] if whole else None
        voice, style = voice_for(who, stanza)
        words = words.strip()
        if turns and turns[-1].voice == voice and turns[-1].style == style:
            turns[-1].text += "\n" + words
            turns[-1].end = match.end()
        else:
            turns.append(Turn(words, voice, style, match.end()))
    return turns


def groups_of(turns: list[Turn]) -> list[list[Turn]]:
    """Turns in a row with at most two voices: one request each."""
    groups: list[list[Turn]] = []
    voices: set[str] = set()
    for turn in turns:
        if groups and (turn.voice in voices or len(voices) < MAX_VOICES_PER_REQUEST):
            groups[-1].append(turn)
            voices.add(turn.voice)
        else:
            groups.append([turn])
            voices = {turn.voice}
    return groups


# The call to Google -----------------------------------------------------------

def request_body(text: str, voice: str, style: str, model_name: str | None = None) -> dict:
    """The request for one piece of story, with one voice."""
    return dialogue_body([Turn(text, voice, style, len(text))], model_name)


def takes_speech_metadata(model_name: str) -> bool:
    """Only the speech models from Gemini 3.8 on take the style apart from the words."""
    version = re.match(r"gemini-(\d+)\.(\d+)", model_name)
    return bool(version) and (int(version.group(1)), int(version.group(2))) >= (3, 8)


def dialogue_body(turns: list[Turn], model_name: str | None = None) -> dict:
    """The request for a few turns, read by one voice or by two.

    The 3.8 models take the style next to the text (speech_metadata): written
    inside the text, they would read it aloud. The older ones (3.1 preview,
    2.5) do not know that field and refuse the request (that is why the 3.1
    preview failed on the 7/12): they want the direction written in front,
    and a dialogue as "Speaker: words" lines. With two voices, each voice is
    a speaker, named after the voice itself (only Google sees it).
    """
    old = not takes_speech_metadata(model_name or model())
    voices = list(dict.fromkeys(t.voice for t in turns))
    if len(voices) == 1:
        speech = {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voices[0]}}}
        words = "\n".join(t.text for t in turns)
        parts = ([{"text": f"{turns[0].style}\nLeggi ad alta voce solo il testo che segue.\n\n{words}"}] if old
                 else [{"text": words, "speechMetadata": {"style": turns[0].style}}])
    else:
        speech = {"multiSpeakerVoiceConfig": {"speakerVoiceConfigs": [
            {"speaker": v, "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": v}}} for v in voices]}}
        if old:
            styles = " ".join(f"{v}: {next(t.style for t in turns if t.voice == v)}" for v in voices)
            dialogue = "\n".join(f"{t.voice}: {t.text}" for t in turns)
            parts = [{"text": f"{styles}\nLeggi ad alta voce solo questo dialogo tra {' e '.join(voices)}.\n\n{dialogue}"}]
        else:
            parts = [{"text": t.text, "speechMetadata": {"speaker": t.voice, "style": t.style}} for t in turns]
    return {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": speech},
    }


def wav(pcm: bytes, rate: int = 24000) -> bytes:
    """Raw 16 bit mono PCM with the 44 bytes of header that make it a WAV file."""
    header = b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVE"
    header += b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
    header += b"data" + struct.pack("<I", len(pcm))
    return header + pcm


def pcm_of(audio: bytes) -> tuple[bytes, int]:
    """The raw samples of a WAV and their rate, to join more pieces in one file."""
    rate = struct.unpack("<I", audio[24:28])[0] if audio[:4] == b"RIFF" else 24000
    position = 12
    while position + 8 <= len(audio):
        chunk, size = audio[position:position + 4], struct.unpack("<I", audio[position + 4:position + 8])[0]
        if chunk == b"data":
            return audio[position + 8:position + 8 + size], rate
        position += 8 + size
    return audio[44:], rate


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


# Requests left ------------------------------------------------------------------

class QuotaExhausted(GeminiVoiceError):
    """Every Gemini speech model has used its requests: time for another voice."""


# Model -> until when (seconds since 1970) it has no requests left.
_exhausted: dict[str, float] = {}


def next_reset(now: datetime | None = None) -> datetime:
    """When Google gives the requests of the day back: midnight in California.

    That is 9 in the morning in Italy in winter (8 UTC). In summer it comes
    an hour earlier: we wait an hour more, which only matters at dawn.
    """
    now = now or datetime.now(timezone.utc)
    reset = now.replace(hour=8, minute=0, second=0, microsecond=0)
    return reset if reset > now else reset + timedelta(days=1)


def mark_exhausted(model_name: str, answer_text: str) -> None:
    """A 429: the requests of the day, or only those of this minute."""
    daily = "perday" in answer_text.lower().replace(" ", "").replace("_", "")
    until = next_reset().timestamp() if daily else time.time() + 60
    _exhausted[model_name] = until
    if daily:
        log.warning("Voce Gemini: finite le richieste di oggi per %s (tornano alle 9 del mattino).", model_name)
    else:
        log.warning("Voce Gemini: troppe richieste in un minuto per %s, la riprovo tra un minuto.", model_name)


def usable_models() -> list[str]:
    now = time.time()
    return [m for m in models() if _exhausted.get(m, 0) <= now]


def timeout_for(chars: int) -> float:
    """A long rest of a story takes Google longer: up to two minutes."""
    return min(30 + chars / 40, 120)


async def call_google(model_name: str, body: dict, timeout: float) -> tuple[int, dict | str]:
    """One request to Google: its status and its answer (JSON, or text on errors)."""
    async with httpx.AsyncClient(timeout=timeout) as client:
        answer = await client.post(GEMINI_URL.format(model=model_name), json=body,
                                   headers={"x-goog-api-key": api_key() or ""})
    if answer.status_code != 200:
        return answer.status_code, answer.text
    return 200, answer.json()


@dataclass
class Spoken:
    """What a request gave back."""
    pcm: bytes
    rate: int
    dollars: float
    model: str


async def speak(turns: list[Turn]) -> Spoken:
    """The audio of a group of turns, from the first model that still has requests."""
    if not available():
        raise GeminiVoiceError("Manca GEMINI_API_KEY nel file .env.")
    chars = sum(len(t.text) for t in turns)
    last_error = "nessun modello"
    for name in usable_models():
        try:
            status, data = await call_google(name, dialogue_body(turns, name), timeout_for(chars))
        except httpx.HTTPError as error:
            raise GeminiVoiceError(f"Gemini non risponde: {error}") from error
        if status == 429:
            mark_exhausted(name, str(data))
            last_error = f"{name} senza richieste"
            continue
        if status != 200 or not isinstance(data, dict):
            # A model that does not exist for this key, or does not take two voices: try the next.
            log.warning("Voce Gemini: %s ha risposto %s: %s", name, status, str(data)[:300])
            last_error = f"{name} ha risposto {status}"
            continue
        pcm, rate = pcm_of(audio_of(data))
        usage = data.get("usageMetadata") or {}
        audio_tokens = usage.get("candidatesTokenCount")
        if not audio_tokens:
            # No count from Google: the length of the audio says it.
            audio_tokens = round(len(pcm) / (rate * 2) * AUDIO_TOKENS_PER_SECOND)
        return Spoken(pcm, rate, price(usage.get("promptTokenCount", chars // 4), audio_tokens, model_name=name), name)
    if not usable_models():
        raise QuotaExhausted("Finite per oggi le richieste di tutti i modelli della voce Gemini "
                             f"({', '.join(models())}): tornano alle 9 del mattino.")
    raise GeminiVoiceError(f"La voce Gemini non ha risposto ({last_error}).")


@dataclass
class Reading:
    """A piece of story read aloud: one WAV, and where each group ends in it."""
    audio: bytes
    marks: list[tuple[int, float]]  # (end in characters, end in seconds)
    dollars: float
    requests: int
    voices: list[str]


async def read_aloud(text: str, stanza, stories: list[str]) -> Reading:
    """The whole piece the TV sent, in as few requests as two voices allow.

    The groups are asked all together, then joined in order. The marks let
    the TV light the right words: the end of each group is exact, inside a
    group the words go at an even pace.
    """
    groups = groups_of(turns_of(text, stanza, stories))
    if not groups:
        raise GeminiVoiceError("Niente da leggere.")
    spoken = await asyncio.gather(*(speak(g) for g in groups))
    rate = spoken[0].rate
    pcm, marks, seconds = b"", [], 0.0
    for group, piece in zip(groups, spoken):
        pcm += piece.pcm
        seconds += len(piece.pcm) / (piece.rate * 2)
        marks.append((group[-1].end, round(seconds, 3)))
    voices = list(dict.fromkeys(t.voice for g in groups for t in g))
    return Reading(wav(pcm, rate), marks, sum(p.dollars for p in spoken), len(groups), voices)
