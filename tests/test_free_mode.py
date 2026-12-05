"""Playing without AI: chosen at the door, it switches off every paid call."""

import json

import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import campagne, events, listening, portraits, scenes
from app.master import Master
from app.stanze import Stanza, voci_disponibili
from tests.test_master import FintoClient


@pytest.fixture
def claude(monkeypatch):
    """A Claude that must never be called: in these games nothing is paid for."""
    monkeypatch.setattr(server, "master", Master(FintoClient([])))


@pytest.fixture
def client(claude):
    with TestClient(server.app) as c:
        yield c


@pytest.fixture
def google_keys(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "finta")
    monkeypatch.setenv("GOOGLE_TTS_API_KEY", "finta")


def test_without_ai_the_master_is_a_person_but_the_save_keeps_the_choice(google_keys):
    campagne.crea("Valle", "guado-delle-lucciole")
    stanza = Stanza.da_campagna("ABCD", "valle")
    stanza.master, stanza.voce = "pieno", "a_consumo"
    stanza.set_ai(False)
    assert stanza.master == "umano" and stanza.voce == "gratis"
    assert "a_consumo" not in stanza.stato()["voci"] and "a_consumo" in voci_disponibili()
    assert stanza.stato()["ai"] is False and stanza.stato()["portraits_can_generate"] is False
    assert stanza.stato()["scene_ai_possible"] is False
    # One evening without AI does not change the campaign: the save has the old choices.
    stanza.salva()
    salvato = campagne.leggi_salvataggio("valle")
    assert salvato["master"] == "pieno" and salvato["voce"] == "a_consumo"
    # And with AI again everything comes back.
    stanza.set_ai(True)
    assert stanza.master == "pieno" and stanza.voce == "a_consumo"


def test_a_voice_chosen_without_ai_is_saved(google_keys):
    campagne.crea("Valle", "guado-delle-lucciole")
    stanza = Stanza.da_campagna("ABCD", "valle")
    stanza.voce = "a_consumo"
    stanza.set_ai(False)
    stanza.voce = "nessuna"  # chosen on the TV this evening
    stanza.salva()
    assert campagne.leggi_salvataggio("valle")["voce"] == "nessuna"


def test_opening_without_ai(client):
    campagne.crea("Valle", "guado-delle-lucciole")
    codice = client.post("/api/stanze", json={"campagna": "valle", "ai": False}).json()["codice"]
    info = client.get(f"/api/stanze/{codice}").json()
    assert info["ai"] is False and info["master"] == "umano"
    assert info["master_disponibile"] is False and info["master_crea_schede"] is False
    assert info["ascolto_google"] is False
    # The TV cannot bring Claude back without going through the door.
    stanza = server.locanda.trova(codice)
    server.scegli_master(stanza, "pieno")
    assert stanza.master == "umano" and server.master_di(stanza) is None
    # The same campaign opened with AI: the master chosen before is back.
    client.post("/api/stanze", json={"campagna": "valle", "ai": True})
    assert stanza.ai and stanza.master == "pieno" and server.master_di(stanza) is not None


def test_without_ai_no_paid_call_is_accepted(client, monkeypatch, google_keys):
    campagne.crea("Valle", "guado-delle-lucciole")
    codice = client.post("/api/stanze", json={"campagna": "valle", "ai": False}).json()["codice"]
    # A portrait drawn by Google: no. The image as it is: yes, it is free.
    assert client.post(f"/api/stanze/{codice}/ritratti",
                       json={"nome": "Ilda", "descrizione": "una guerriera"}).status_code == 409
    png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    risposta = client.post(f"/api/stanze/{codice}/ritratti",
                           json={"nome": "Ilda", "modo": "carica", "foto": {"nome": "a.png", "tipo": "image/png", "dati": png}})
    assert risposta.status_code == 200 and risposta.json()["costo"] == 0
    # Listening with Gemini, the Google voice, the proposal of Claude, the preparation.
    assert client.post(f"/api/stanze/{codice}/ascolta", content=b"audio",
                       headers={"content-type": "audio/webm"}).status_code == 409
    assert client.post(f"/api/stanze/{codice}/voce", json={"testo": "ciao"}).status_code == 409
    assert client.post(f"/api/stanze/{codice}/proposta", json={"idea": "un ladro gentile"}).status_code == 503
    stanza = server.locanda.trova(codice)
    assert client.post(f"/api/stanze/{codice}/preparazione?m={stanza.chiave_master}").status_code == 503
    # The scenes are not painted, even if asked.
    stanza.scene_tags = {"ambiente": "bosco"}
    assert scenes.paint(stanza, force=True) is False


def test_without_ai_only_the_ready_settings(client):
    risposta = client.post("/api/campagne", json={"nome": "Mia", "ambientazione": "su_misura",
                                                   "spunti": "pirati", "ai": False})
    assert risposta.status_code == 400
    codice = client.post("/api/campagne", json={"nome": "Mia", "ai": False, "master": "pieno"}).json()["codice"]
    assert server.locanda.trova(codice).master == "umano"


def test_the_demo_without_ai(client):
    codice = client.post("/api/demo", json={"ai": False, "master": "pieno"}).json()["codice"]
    stanza = server.locanda.trova(codice)
    assert not stanza.ai and stanza.master == "umano"
    # Started again from the beginning it stays without AI.
    client.post("/api/demo", json={"ai": False, "da_capo": True})
    assert not stanza.ai and stanza.master == "umano"
    # Taken up again with AI.
    client.post("/api/demo", json={"ai": True})
    assert stanza.ai


def test_an_event_says_how_it_is_played(client):
    events.private_folder().mkdir(parents=True, exist_ok=True)
    (events.private_folder() / "serata.json").write_text(json.dumps({
        "campagna": "serata", "crea_da": "guado-delle-lucciole", "ai": False,
        "partita": {"master": "pieno", "voce": "a_consumo"}}), encoding="utf-8")
    info = client.get("/api/eventi/serata").json()
    assert info["ai"] is False and info["master_disponibile"] is False
    codice = client.post("/api/eventi/serata/apri").json()["codice"]
    stanza = server.locanda.trova(codice)
    assert not stanza.ai and stanza.master == "umano" and stanza.voce == "gratis"
    # By default an event is played with AI.
    assert client.get("/api/eventi/natale-alla-locanda").json()["ai"] is True
