"""The Gemini voice: the narrator and a voice for each character, chosen from the master's text."""

import base64
import struct
from datetime import date

import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import gemini_voice


@pytest.fixture
def client():
    with TestClient(server.app) as c:
        yield c


def open_room(client, master="pieno"):
    codice = client.post("/api/campagne", json={"nome": "Voci", "master": master}).json()["codice"]
    return codice, server.locanda.trova(codice)


def fake_gemini(monkeypatch):
    """Gemini answers with a little WAV and its price; the calls are kept to look at."""
    calls = []

    async def synthesize(text, voice, style):
        calls.append((text, voice, style))
        return gemini_voice.wav(b"\x00\x00" * 2400), 0.001

    monkeypatch.setenv("GEMINI_API_KEY", "prova")
    monkeypatch.setattr(gemini_voice, "synthesize", synthesize)
    return calls


STORY = ("Il fuoco scoppietta nel camino della locanda.\n\n"
         "Mastro Oreste: «Benvenuti, viandanti! Sedetevi, la zuppa è calda e la notte è lunga, "
         "lunga come le storie che vi racconterò.»\n\n"
         "Nonna Berta: «Non dategli retta.»")


def test_who_speaks_comes_from_the_comic_line():
    assert gemini_voice.speaker_of("Mastro Oreste: «Benvenuti!»") == ("Mastro Oreste", "«Benvenuti!»")
    assert gemini_voice.speaker_of("Il fuoco scoppietta.") == (None, "Il fuoco scoppietta.")
    # "Tocca a:" is not a line: nothing between quotes after the colon.
    assert gemini_voice.speaker_of("Tocca a: Franco")[0] is None
    # A later piece of a long line: its paragraph says who speaks.
    piece = "lunga come le storie che vi racconterò.»"
    paragraph = gemini_voice.paragraph_of(piece, ["altro", STORY])
    assert gemini_voice.speaker_of(paragraph)[0] == "Mastro Oreste"


def test_the_voice_fits_the_name():
    assert gemini_voice.is_female("Nonna Berta") and gemini_voice.is_female("Lucia")
    assert not gemini_voice.is_female("Andrea") and not gemini_voice.is_female("Mastro Oreste")
    assert not gemini_voice.is_female("Signor Bianca")
    assert gemini_voice.choose_voice("La Strega del Pozzo", {}) == "Gacrux"
    assert gemini_voice.choose_voice("Capitano Ferro", {}) == "Alnilam"
    assert gemini_voice.choose_voice("Lo Spettro", {}) == "Enceladus"
    # Without hints: the least used voice of the right kind, so everybody sounds different.
    first = gemini_voice.choose_voice("Oreste", {})
    second = gemini_voice.choose_voice("Gualtiero", {"Oreste": first})
    assert first in gemini_voice.MALE_VOICES and second in gemini_voice.MALE_VOICES and first != second
    assert gemini_voice.choose_voice("Marta", {}) in gemini_voice.FEMALE_VOICES


def test_the_request_keeps_the_style_out_of_the_words(monkeypatch):
    monkeypatch.delenv("LOCANDA_MODELLO_VOCE", raising=False)
    body = gemini_voice.request_body("Ciao.", "Fenrir", "caldo")
    part = body["contents"][0]["parts"][0]
    assert part == {"text": "Ciao.", "speechMetadata": {"style": "caldo"}}
    assert body["generationConfig"]["responseModalities"] == ["AUDIO"]
    assert body["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == "Fenrir"
    # An older model wants the style in front of the text.
    monkeypatch.setenv("LOCANDA_MODELLO_VOCE", "gemini-2.5-flash-tts")
    assert gemini_voice.request_body("Ciao.", "Fenrir", "caldo")["contents"][0]["parts"][0]["text"].endswith("Ciao.")


def test_raw_audio_becomes_a_wav_file():
    pcm = b"\x01\x00" * 100
    answer = {"candidates": [{"content": {"parts": [{"inlineData": {
        "mimeType": "audio/L16;codec=pcm;rate=24000", "data": base64.b64encode(pcm).decode()}}]}}]}
    audio = gemini_voice.audio_of(answer)
    assert audio[:4] == b"RIFF" and audio[8:12] == b"WAVE" and audio.endswith(pcm)
    assert struct.unpack("<I", audio[24:28])[0] == 24000
    # A WAV stays as it is.
    answer["candidates"][0]["content"]["parts"][0]["inlineData"]["data"] = base64.b64encode(audio).decode()
    assert gemini_voice.audio_of(answer) == audio
    with pytest.raises(gemini_voice.GeminiVoiceError):
        gemini_voice.audio_of({"candidates": []})


def test_the_price_doubles_in_january(monkeypatch):
    monkeypatch.delenv("LOCANDA_MODELLO_VOCE", raising=False)
    minute = 60 * gemini_voice.AUDIO_TOKENS_PER_SECOND
    assert gemini_voice.price(0, minute, date(2026, 12, 27)) == pytest.approx(0.0135)
    assert gemini_voice.price(0, minute, date(2027, 1, 2)) == pytest.approx(0.027)


def test_gemini_is_a_choice_only_with_its_key_and_with_ai(client, monkeypatch):
    monkeypatch.delenv("GOOGLE_TTS_API_KEY", raising=False)
    codice, stanza = open_room(client)
    assert "gemini" not in stanza.stato()["voci"]
    monkeypatch.setenv("GEMINI_API_KEY", "prova")
    assert "gemini" in stanza.stato()["voci"]
    stanza.voce = "gemini"
    stanza.set_ai(False)
    assert stanza.voce == "gratis" and "gemini" not in stanza.stato()["voci"]


def test_the_narrator_and_each_character_get_their_voice(client, monkeypatch):
    calls = fake_gemini(monkeypatch)
    codice, stanza = open_room(client)
    stanza.annota({"tipo": "master", "autore": "Master", "testo": STORY})
    assert client.post(f"/api/stanze/{codice}/voce", json={"testo": "Il fuoco scoppietta nel camino della locanda."}).status_code == 409
    stanza.voce = "gemini"
    paragraphs = [p for p in STORY.split("\n\n")]
    for p in paragraphs:
        answer = client.post(f"/api/stanze/{codice}/voce", json={"testo": p})
        assert answer.status_code == 200 and answer.headers["content-type"] == "audio/wav"
    narrator, oreste, berta = calls
    assert narrator[1] == "Fenrir" and narrator[2] == gemini_voice.NARRATOR_STYLE
    # The character's words are read without their name in front.
    assert oreste[0].startswith("«Benvenuti") and oreste[1] in gemini_voice.MALE_VOICES
    assert berta[1] == "Gacrux"
    assert stanza.npc_voices == {"Mastro Oreste": oreste[1], "Nonna Berta": "Gacrux"}
    # The second piece of Oreste's long line keeps Oreste's voice.
    client.post(f"/api/stanze/{codice}/voce", json={"testo": "lunga come le storie che vi racconterò.»"})
    assert calls[-1][1] == oreste[1]
    assert stanza.costi["dollari_voce"] == pytest.approx(0.004)
    # A text the master did not write is never read.
    assert client.post(f"/api/stanze/{codice}/voce", json={"testo": "Altro"}).status_code == 404


def test_the_tv_changes_a_voice_and_the_campaign_keeps_it(client, monkeypatch):
    fake_gemini(monkeypatch)
    codice, stanza = open_room(client)
    stanza.voce = "gemini"
    stanza.annota({"tipo": "master", "autore": "Master", "testo": STORY})
    client.post(f"/api/stanze/{codice}/voce", json={"testo": STORY.split("\n\n")[2]})
    with client.websocket_connect(f"/ws/{codice}") as tv:
        stato = tv.receive_json()["stato"]
        assert stato["npc_voices"] == {"Nonna Berta": "Gacrux"}
        assert stato["voice_cast"]["narrator"] == "Fenrir"
        tv.send_json({"tipo": "voce_personaggio", "nome": "Nonna Berta", "voce": "Sulafat"})
        assert tv.receive_json()["stato"]["npc_voices"] == {"Nonna Berta": "Sulafat"}
        # Only the voices of the catalogue, only for characters who have spoken.
        tv.send_json({"tipo": "voce_personaggio", "nome": "Nessuno", "voce": "Puck"})
        tv.send_json({"tipo": "voce_personaggio", "nome": "Nonna Berta", "voce": "Inventata"})
    assert stanza.npc_voices == {"Nonna Berta": "Sulafat"}
    campaign = stanza.campagna
    server.locanda.stanze.clear()
    reopened = client.post("/api/stanze", json={"campagna": campaign}).json()["codice"]
    assert server.locanda.trova(reopened).npc_voices == {"Nonna Berta": "Sulafat"}
