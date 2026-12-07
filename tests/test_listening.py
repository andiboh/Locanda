"""The microphone on the phone: Gemini writes down a recording, and the bill keeps each service apart."""

import httpx
import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import campagne, listening

AUDIO = b"\x1aE\xdf\xa3" + b"\x00" * 200  # the start of a WebM file, enough for the tests


@pytest.fixture
def client():
    with TestClient(server.app) as c:
        yield c


def open_room(client):
    codice = client.post("/api/campagne", json={"nome": "Ascolto", "master": "umano"}).json()["codice"]
    return codice, server.locanda.trova(codice)


def fake_google(monkeypatch, answers):
    sent = []

    async def ask(body):
        sent.append(body)
        status, payload = answers.pop(0)
        return httpx.Response(status, json=payload) if isinstance(payload, dict) else httpx.Response(status, text=payload)

    monkeypatch.setattr(listening, "ask_google", ask)
    monkeypatch.setenv("GEMINI_API_KEY", "prova")
    return sent


def words(text):
    return {"candidates": [{"content": {"parts": [{"text": "pensiero", "thought": True}, {"text": text}]}}],
            "usageMetadata": {"candidatesTokenCount": 12}}


def test_the_phone_knows_if_google_can_listen(client, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    codice, _ = open_room(client)
    info = client.get(f"/api/stanze/{codice}").json()
    assert info["ascolto_google"] is False and info["ascolto_sempre_google"] is False
    monkeypatch.setenv("GEMINI_API_KEY", "prova")
    monkeypatch.setenv("LOCANDA_ASCOLTO", "google")
    info = client.get(f"/api/stanze/{codice}").json()
    assert info["ascolto_google"] is True and info["ascolto_sempre_google"] is True


def test_no_key_no_listening(client, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    codice, _ = open_room(client)
    risposta = client.post(f"/api/stanze/{codice}/ascolta", content=AUDIO, headers={"Content-Type": "audio/webm"})
    assert risposta.status_code == 409 and "GEMINI_API_KEY" in risposta.json()["detail"]


def test_google_writes_the_action_and_it_goes_in_the_bill(client, monkeypatch):
    sent = fake_google(monkeypatch, [(200, words("Apro la porta della stalla."))])
    codice, stanza = open_room(client)
    risposta = client.post(f"/api/stanze/{codice}/ascolta?secondi=4.2", content=AUDIO,
                           headers={"Content-Type": "audio/webm;codecs=opus"})
    assert risposta.status_code == 200
    assert risposta.json() == {"testo": "Apro la porta della stalla."}   # not the thought
    part = sent[0]["contents"][0]["parts"][1]["inline_data"]
    assert part["mime_type"] == "audio/webm"                           # without ";codecs=opus"
    assert stanza.costi["ascolti"] == 1 and 0 < stanza.costi["dollari_ascolto"] < 0.001
    assert stanza.costi["dollari"] == 0                                # the master spent nothing


def test_safari_records_mp4_and_google_reads_it_as_m4a():
    assert listening.google_type("audio/mp4") == "audio/m4a"
    assert listening.google_type("video/quicktime") is None


def test_no_big_or_strange_recordings(client, monkeypatch):
    fake_google(monkeypatch, [])
    codice, _ = open_room(client)
    big = b"\x00" * (listening.MAX_AUDIO_BYTES + 1)
    assert client.post(f"/api/stanze/{codice}/ascolta", content=big,
                       headers={"Content-Type": "audio/webm"}).status_code == 413
    strange = client.post(f"/api/stanze/{codice}/ascolta", content=AUDIO, headers={"Content-Type": "text/plain"})
    assert strange.status_code == 415 and "formato" in strange.json()["detail"]
    assert client.post("/api/stanze/ZZZZ/ascolta", content=AUDIO,
                       headers={"Content-Type": "audio/webm"}).status_code == 404


def test_google_says_no(client, monkeypatch):
    fake_google(monkeypatch, [(404, "model not found")])
    codice, stanza = open_room(client)
    risposta = client.post(f"/api/stanze/{codice}/ascolta", content=AUDIO, headers={"Content-Type": "audio/webm"})
    assert risposta.status_code == 502 and "404" in risposta.json()["detail"]
    assert stanza.costi["ascolti"] == 0


def test_the_bill_has_a_column_for_each_service():
    folder = campagne.cartella("conti")
    folder.mkdir(parents=True, exist_ok=True)
    costi = {"chiamate": 46, "dollari": 0.21, "ritratti": 2, "dollari_ritratti": 0.134,
             "ascolti": 5, "dollari_ascolto": 0.0012, "caratteri_voce": 30000}
    campagne.registra_costo_serata("conti", 1, "economico", costi)
    text = campagne.leggi_testo("conti", "costi.md")
    assert "| Dollari master | Ritratti | Dollari ritratti |" in text
    assert "| 1 | economico | 46 | 0.2100 | 2 | 0.1340 | 5 | 0.0012 | 0 | 0.0000 | 30000 | 0.0000 | 0.3452 |" in text


def test_an_old_bill_gets_the_new_columns():
    folder = campagne.cartella("vecchia")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "costi.md").write_text("# Quanto costa il master\n\n| Data | Sessione | Master | Chiamate | Dollari |\n"
                                     "|---|---|---|---|---|\n| 04/12/2026 | 1 | economico | 46 | 0.3600 |\n",
                                     encoding="utf-8")
    campagne.registra_costo_serata("vecchia", 2, "economico", {"chiamate": 10, "dollari": 0.1})
    lines = campagne.leggi_testo("vecchia", "costi.md").splitlines()
    table = [line for line in lines if line.startswith("|")]
    assert table[0].startswith("| Data | Sessione | Master | Chiamate | Dollari master |")
    assert len(table) == 4                                   # header, separator, old row, new row
    assert all(line.count("|") == table[0].count("|") for line in table)
    assert "| 04/12/2026 | 1 | economico | 46 | 0.3600 |  |  |  |  |  |  |  |  | 0.3600 |" in table[2]
