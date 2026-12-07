"""How much the master tells: essential, variable (the base) or rich, also during the game."""

import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import campagne
from app.master import ISTRUZIONI, STYLE_FOR_MASTER, stato_per_il_master
from app.stanze import STORY_STYLES, Stanza
from tests.aiuti import partita_iniziata


@pytest.fixture
def client():
    with TestClient(server.app) as c:
        yield c


def receive_until(ws, condition, at_most=20):
    for _ in range(at_most):
        message = ws.receive_json()
        if condition(message):
            return message
    raise AssertionError("The expected message did not arrive")


def test_variable_is_the_default(client):
    code = client.post("/api/campagne", json={"nome": "Serata", "master": "economico"}).json()["codice"]
    state = server.locanda.trova(code).stato()
    assert state["story_style"] == "variabile"
    assert set(state["story_styles"]) == {"essenziale", "variabile", "ricco"}


def test_the_style_changes_during_the_game_and_is_saved(client):
    code = client.post("/api/campagne", json={"nome": "Serata", "master": "economico"}).json()["codice"]
    partita_iniziata(code, "brina")
    room = server.locanda.trova(code)
    with client.websocket_connect(f"/ws/{code}") as tv:
        tv.receive_json()
        # A name that is not a style changes nothing.
        tv.send_json({"tipo": "story_style", "style": "lunghissimo"})
        tv.send_json({"tipo": "story_style", "style": "essenziale"})
        receive_until(tv, lambda m: m["tipo"] == "stato" and m["stato"]["story_style"] == "essenziale")
    assert room.story_style == "essenziale"
    assert campagne.leggi_salvataggio(room.campagna)["story_style"] == "essenziale"
    assert Stanza.da_campagna("ZZZZ", room.campagna).story_style == "essenziale"


def test_the_master_reads_the_style_in_every_turn(client):
    code = client.post("/api/campagne", json={"nome": "Serata", "master": "economico"}).json()["codice"]
    room = server.locanda.trova(code)
    assert STYLE_FOR_MASTER["variabile"] in stato_per_il_master(room)
    room.story_style = "ricco"
    state = stato_per_il_master(room)
    assert STYLE_FOR_MASTER["ricco"] in state and STYLE_FOR_MASTER["variabile"] not in state
    # An unknown value from an old or broken save: the base.
    room.story_style = "boh"
    assert STYLE_FOR_MASTER["variabile"] in stato_per_il_master(room)


def test_every_style_has_words_for_the_master():
    assert set(STYLE_FOR_MASTER) == set(STORY_STYLES)


def test_the_instructions_keep_the_old_rules_and_add_the_rhythm():
    # The rhythm is new; the turn line, the lines of the characters and the
    # group choices must still be there.
    assert "Il ritmo e' variabile" in ISTRUZIONI
    assert "Tocca a: chiunque" in ISTRUZIONI
    assert "Mastro Oreste: «Benvenuti" in ISTRUZIONI
    assert "[scena: nome]" in ISTRUZIONI
    # The old closing "ask the characters what they do" is gone: a precise question instead.
    assert "chiudi chiedendo ai personaggi cosa fanno" not in ISTRUZIONI
