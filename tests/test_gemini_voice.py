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


@pytest.fixture(autouse=True)
def fresh_quota(monkeypatch):
    """Every test starts with all the requests of the day, and only the default models."""
    gemini_voice._exhausted.clear()
    monkeypatch.delenv("LOCANDA_MODELLO_VOCE", raising=False)
    monkeypatch.delenv("LOCANDA_MODELLI_VOCE_RISERVA", raising=False)
    yield
    gemini_voice._exhausted.clear()


def tiny_answer(seconds=0.1):
    pcm = b"\x00\x00" * int(24000 * seconds)
    return {"candidates": [{"content": {"parts": [{"inlineData": {
        "mimeType": "audio/wav", "data": base64.b64encode(gemini_voice.wav(pcm)).decode()}}]}}],
        "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 100}}


def fake_gemini(monkeypatch, answers=None):
    """Google answers with a little WAV; the requests are kept to look at.

    "answers" maps a model to what it says instead (a status and a text).
    """
    calls = []

    async def call_google(model_name, body, timeout):
        calls.append((model_name, body))
        if answers and model_name in answers:
            return answers[model_name]
        return 200, tiny_answer()

    monkeypatch.setenv("GEMINI_API_KEY", "prova")
    monkeypatch.setattr(gemini_voice, "call_google", call_google)
    return calls


def speakers(body):
    """Who reads what in a request: [(voice, words)]."""
    speech = body["generationConfig"]["speechConfig"]
    parts = body["contents"][0]["parts"]
    if "voiceConfig" in speech:
        return [(speech["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"], p["text"]) for p in parts]
    return [(p["speechMetadata"]["speaker"], p["text"]) for p in parts]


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
    body = gemini_voice.request_body("Ciao.", "Fenrir", "caldo")
    part = body["contents"][0]["parts"][0]
    assert part == {"text": "Ciao.", "speechMetadata": {"style": "caldo"}}
    assert body["generationConfig"]["responseModalities"] == ["AUDIO"]
    assert body["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == "Fenrir"
    # The models before the 3.8 do not know speech_metadata (the 3.1 preview
    # refused it on the 7/12): the direction goes in front of the words.
    for old in ("gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts"):
        part = gemini_voice.request_body("Ciao.", "Fenrir", "caldo", old)["contents"][0]["parts"][0]
        assert "speechMetadata" not in part and part["text"].startswith("caldo") and part["text"].endswith("Ciao.")
    assert gemini_voice.takes_speech_metadata("gemini-3.8-flash-lite-tts")
    assert gemini_voice.takes_speech_metadata("gemini-4.0-flash-tts")


def test_two_voices_go_in_one_request():
    turns = [gemini_voice.Turn("Il fuoco.", "Fenrir", "caldo", 9),
             gemini_voice.Turn("«Benvenuti!»", "Puck", "attore", 30),
             gemini_voice.Turn("Tutti tacciono.", "Fenrir", "caldo", 50)]
    body = gemini_voice.dialogue_body(turns)
    configs = body["generationConfig"]["speechConfig"]["multiSpeakerVoiceConfig"]["speakerVoiceConfigs"]
    assert [c["speaker"] for c in configs] == ["Fenrir", "Puck"]
    assert speakers(body) == [("Fenrir", "Il fuoco."), ("Puck", "«Benvenuti!»"), ("Fenrir", "Tutti tacciono.")]
    assert body["contents"][0]["parts"][1]["speechMetadata"]["style"] == "attore"
    # An older model: one text, "Voice: words" lines.
    text = gemini_voice.dialogue_body(turns, "gemini-2.5-pro-preview-tts")["contents"][0]["parts"][0]["text"]
    assert "Fenrir: Il fuoco.\nPuck: «Benvenuti!»\nFenrir: Tutti tacciono." in text
    # A third voice opens a new request.
    berta = gemini_voice.Turn("«Zitti.»", "Gacrux", "attore", 60)
    assert [len(g) for g in gemini_voice.groups_of(turns + [berta])] == [3, 1]
    assert [len(g) for g in gemini_voice.groups_of([berta] + turns)] == [2, 2]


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
    first, rest = STORY.split("\n\n", 1)
    assert client.post(f"/api/stanze/{codice}/voce", json={"testo": first}).status_code == 409
    stanza.voce = "gemini"
    # The TV asks for the first paragraph alone, then for all the rest.
    answer = client.post(f"/api/stanze/{codice}/voce", json={"testo": first})
    assert answer.status_code == 200 and answer.headers["content-type"] == "audio/wav"
    assert speakers(calls[0][1]) == [("Fenrir", first)]
    assert calls[0][1]["contents"][0]["parts"][0]["speechMetadata"]["style"] == gemini_voice.NARRATOR_STYLE
    answer = client.post(f"/api/stanze/{codice}/voce", json={"testo": rest})
    assert answer.status_code == 200
    oreste = stanza.npc_voices["Mastro Oreste"]
    assert oreste in gemini_voice.MALE_VOICES and stanza.npc_voices["Nonna Berta"] == "Gacrux"
    # Two characters, two voices: one request for both, and the names are not read.
    assert len(calls) == 2
    assert speakers(calls[1][1]) == [(oreste, STORY.split("\n\n")[1].split(": ", 1)[1]), ("Gacrux", "«Non dategli retta.»")]
    # The TV learns where the audio ends, in characters and seconds.
    assert answer.headers["X-Segni"] == f"{len(rest)}:0.1"
    # A later piece of Oreste's long line keeps Oreste's voice.
    client.post(f"/api/stanze/{codice}/voce", json={"testo": "lunga come le storie che vi racconterò.»"})
    assert speakers(calls[-1][1])[0][0] == oreste
    assert stanza.costi["richieste_voce"] == 3
    assert stanza.costi["dollari_voce"] == pytest.approx(3 * gemini_voice.price(10, 100))


def test_a_third_voice_opens_a_second_request_and_the_audio_is_joined(client, monkeypatch):
    calls = fake_gemini(monkeypatch)
    codice, stanza = open_room(client)
    stanza.voce = "gemini"
    story = "Il fuoco.\n\nMastro Oreste: «Benvenuti!»\n\nNonna Berta: «Zitti.»"
    stanza.annota({"tipo": "master", "autore": "Master", "testo": story})
    answer = client.post(f"/api/stanze/{codice}/voce", json={"testo": story})
    assert len(calls) == 2 and len(gemini_voice.pcm_of(answer.content)[0]) == 2 * 4800
    assert answer.headers["X-Segni"] == f"{story.index(chr(10) + chr(10) + 'Nonna')}:0.1,{len(story)}:0.2"
    # A text the master did not write is never read.
    assert client.post(f"/api/stanze/{codice}/voce", json={"testo": "Altro"}).status_code == 404


def test_the_narrator_and_one_character_share_a_request(client, monkeypatch):
    calls = fake_gemini(monkeypatch)
    codice, stanza = open_room(client)
    stanza.voce = "gemini"
    story = "Il fuoco.\n\nMastro Oreste: «Benvenuti!»\n\nTutti tacciono.\n\nMastro Oreste: «Mangiate.»"
    stanza.annota({"tipo": "master", "autore": "Master", "testo": story})
    assert client.post(f"/api/stanze/{codice}/voce", json={"testo": story}).status_code == 200
    assert len(calls) == 1 and [v for v, _ in speakers(calls[0][1])] == ["Fenrir", stanza.npc_voices["Mastro Oreste"]] * 2


def test_a_model_without_requests_hands_over_to_the_next(client, monkeypatch):
    monkeypatch.setenv("LOCANDA_MODELLO_VOCE", "gemini-3.1-flash-tts-preview")
    daily = (429, '{"error": {"details": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel"}]}}')
    calls = fake_gemini(monkeypatch, {"gemini-3.1-flash-tts-preview": daily})
    codice, stanza = open_room(client)
    stanza.voce = "gemini"
    stanza.annota({"tipo": "master", "autore": "Master", "testo": STORY})
    assert client.post(f"/api/stanze/{codice}/voce", json={"testo": "Il fuoco scoppietta nel camino della locanda."}).status_code == 200
    assert [m for m, _ in calls] == ["gemini-3.1-flash-tts-preview", "gemini-3.8-flash-tts"]
    # The tired model is not asked again until tomorrow at nine.
    client.post(f"/api/stanze/{codice}/voce", json={"testo": "Il fuoco scoppietta nel camino della locanda."})
    assert [m for m, _ in calls][2:] == ["gemini-3.8-flash-tts"]
    # A model that refuses the request (400) also leaves the place to the next.
    calls = fake_gemini(monkeypatch, {"gemini-3.8-flash-tts": (400, "Invalid JSON payload")})
    client.post(f"/api/stanze/{codice}/voce", json={"testo": "Il fuoco scoppietta nel camino della locanda."})
    assert [m for m, _ in calls] == ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"]


def test_when_gemini_is_over_the_google_voice_reads(client, monkeypatch):
    daily = (429, "Quota exceeded: GenerateRequestsPerDayPerProjectPerModel")
    fake_gemini(monkeypatch, {m: daily for m in gemini_voice.models()})
    codice, stanza = open_room(client)
    stanza.voce = "gemini"
    stanza.annota({"tipo": "master", "autore": "Master", "testo": STORY})
    monkeypatch.setattr(server.voce, "disponibile", lambda: False)
    answer = client.post(f"/api/stanze/{codice}/voce", json={"testo": STORY})
    assert answer.status_code == 503 and all(gemini_voice._exhausted.get(m) for m in gemini_voice.models())

    async def sintetizza(testo):
        return b"MP3"
    monkeypatch.setattr(server.voce, "disponibile", lambda: True)
    monkeypatch.setattr(server.voce, "sintetizza", sintetizza)
    answer = client.post(f"/api/stanze/{codice}/voce", json={"testo": STORY})
    assert answer.status_code == 200 and answer.headers["content-type"] == "audio/mpeg"
    assert answer.headers["X-Voce"] == "google" and answer.content.startswith(b"MP3")


def test_a_minute_limit_waits_a_minute_and_the_day_waits_for_nine():
    gemini_voice.mark_exhausted("a", "Quota exceeded for GenerateRequestsPerMinutePerProjectPerModel")
    gemini_voice.mark_exhausted("b", "Quota exceeded for GenerateRequestsPerDayPerProjectPerModel")
    import time
    assert gemini_voice._exhausted["a"] - time.time() <= 61
    from datetime import datetime, timezone
    evening = datetime(2026, 12, 27, 21, 0, tzinfo=timezone.utc)
    assert gemini_voice.next_reset(evening) == datetime(2026, 12, 28, 8, 0, tzinfo=timezone.utc)
    dawn = datetime(2026, 12, 28, 7, 0, tzinfo=timezone.utc)
    assert gemini_voice.next_reset(dawn) == datetime(2026, 12, 28, 8, 0, tzinfo=timezone.utc)


def test_the_reserves_come_from_the_env(monkeypatch):
    assert gemini_voice.models() == ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts", "gemini-2.5-flash-preview-tts",
                                     "gemini-3.1-flash-tts-preview", "gemini-2.5-pro-preview-tts"]
    monkeypatch.setenv("LOCANDA_MODELLO_VOCE", "gemini-3.8-flash-lite-tts")
    monkeypatch.setenv("LOCANDA_MODELLI_VOCE_RISERVA", "gemini-3.1-flash-tts-preview, gemini-3.8-flash-lite-tts")
    assert gemini_voice.models() == ["gemini-3.8-flash-lite-tts", "gemini-3.1-flash-tts-preview"]
    # The preview names cost as their model.
    minute = 60 * gemini_voice.AUDIO_TOKENS_PER_SECOND
    assert gemini_voice.price(0, minute, date(2026, 12, 27), "gemini-2.5-flash-preview-tts") == pytest.approx(0.015)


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
