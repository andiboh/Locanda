"""The story before the characters, and the gallery of ready characters."""

import json

import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import campagne, prologue
from app.master import Master, apertura
from tests.test_master import FintoClient, blocco_testo, ricevi_fino_a, risposta


@pytest.fixture
def client():
    with TestClient(server.app) as c:
        yield c


def new_room(client, **extra) -> str:
    return client.post("/api/campagne", json={"nome": "Prova", **extra}).json()["codice"]


def test_ready_settings_have_a_story_and_lines_for_the_gallery(client):
    codice = new_room(client)
    stanza = server.locanda.trova(codice)
    assert prologue.read(stanza.campagna).startswith("Viandanti, un momento di silenzio")
    dati = client.get(f"/api/stanze/{codice}").json()
    assert dati["story_phase"] is True
    assert dati["personaggi"]["brina"]["frase"]
    assert "portraits" in dati


def test_the_tv_tells_the_story_then_the_characters_open(client):
    codice = new_room(client)
    with client.websocket_connect(f"/ws/{codice}") as tv:
        stato = tv.receive_json()["stato"]
        assert stato["story_phase"] is True
        assert stato["prologue"].startswith("Viandanti")
        tv.send_json({"tipo": "racconta_storia"})
        detto = ricevi_fino_a(tv, lambda m: m["tipo"] == "prologo")
        assert "Guado delle Lucciole" in detto["testo"]
        tv.send_json({"tipo": "storia_finita"})
        stato = ricevi_fino_a(tv, lambda m: m["tipo"] == "stato")["stato"]
        assert stato["story_phase"] is False
        assert stato["prologue"] is None
    stanza = server.locanda.trova(codice)
    assert stanza.prologue_done and stanza.prologue_told
    # Saved: reopening the campaign does not tell it again.
    assert campagne.leggi_salvataggio(stanza.campagna)["prologue_done"] is True


def test_skipping_the_story_is_remembered_and_the_opening_does_not_quote_it(client):
    codice = new_room(client)
    with client.websocket_connect(f"/ws/{codice}") as tv:
        tv.receive_json()
        tv.send_json({"tipo": "storia_finita"})
        ricevi_fino_a(tv, lambda m: m["tipo"] == "stato" and not m["stato"]["story_phase"])
    stanza = server.locanda.trova(codice)
    stanza.partecipanti = ["brina"]
    assert stanza.prologue_done and not stanza.prologue_told
    assert "presentazione" not in apertura(stanza)


def test_the_opening_knows_the_story_was_told(client):
    codice = new_room(client)
    stanza = server.locanda.trova(codice)
    stanza.prologue_done = stanza.prologue_told = True
    stanza.partecipanti = ["brina", "tobia"]
    testo = apertura(stanza)
    assert testo.startswith("[Inizio della partita] Al tavolo ci sono: Brina, Tobia.")
    assert "Non ripeterla" in testo and "Guado delle Lucciole" in testo


def test_the_first_opening_goes_straight_into_the_story(client):
    # The third phase of the start: one opening for the group, already on the spot.
    codice = new_room(client)
    stanza = server.locanda.trova(codice)
    stanza.partecipanti = ["brina", "tobia"]
    testo = apertura(stanza)
    assert "Presenta brevemente" not in testo
    assert "gia' dentro la prima scena" in testo and "Tocca a: chiunque" in testo


def test_no_story_phase_after_the_first_session(client):
    codice = new_room(client)
    stanza = server.locanda.trova(codice)
    stanza.sessione = 2
    assert stanza.stato()["story_phase"] is False


def test_the_master_writes_a_missing_story_once(client, monkeypatch):
    # A custom campaign has no presentazione.md: the master writes it when the TV arrives.
    finto = FintoClient([risposta("end_turn", blocco_testo(json.dumps(
        {"presentazione": "Accanto al fuoco vi racconto di un faro spento."})))])
    monkeypatch.setattr(server, "master", Master(finto))
    id_campagna = campagne.crea_scritta("Faro", "# Il faro\n\nUn faro che si spegne.", personaggi="pronti")
    codice = server.locanda.apri(id_campagna).codice
    with client.websocket_connect(f"/ws/{codice}") as tv:
        ricevi_fino_a(tv, lambda m: m["tipo"] == "stato" and m["stato"]["prologue"])
    assert prologue.read(id_campagna) == "Accanto al fuoco vi racconto di un faro spento."
    assert len(finto.richieste) == 1
    # The second time it is already there: no new call.
    with client.websocket_connect(f"/ws/{codice}") as tv:
        assert tv.receive_json()["stato"]["prologue"].startswith("Accanto")
    assert len(finto.richieste) == 1


def test_without_claude_and_without_a_story_the_characters_come_first(client):
    id_campagna = campagne.crea_scritta("Senza", "# Niente\n", personaggi="pronti")
    stanza = server.locanda.apri(id_campagna)
    assert stanza.stato()["story_phase"] is False
