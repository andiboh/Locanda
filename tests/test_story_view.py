"""How the TV shows the story: dialogue box, cinema or diary, also during the game."""

import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import campagne
from app.stanze import Stanza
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


def test_the_dialogue_box_is_the_default(client):
    code = client.post("/api/campagne", json={"nome": "Serata", "master": "umano"}).json()["codice"]
    state = server.locanda.trova(code).stato()
    assert state["story_view"] == "box"
    assert set(state["story_views"]) == {"box", "cinema", "diary"}


def test_the_view_changes_during_the_game_and_is_saved(client):
    code = client.post("/api/campagne", json={"nome": "Serata", "master": "umano"}).json()["codice"]
    partita_iniziata(code, "brina")
    room = server.locanda.trova(code)
    with client.websocket_connect(f"/ws/{code}") as tv:
        tv.receive_json()
        tv.send_json({"tipo": "story_view", "view": "cinema"})
        state = receive_until(tv, lambda m: m["tipo"] == "stato" and m["stato"]["story_view"] == "cinema")["stato"]
        assert state["iniziata"]
        # A name that is not a view changes nothing.
        tv.send_json({"tipo": "story_view", "view": "teatro"})
        tv.send_json({"tipo": "story_view", "view": "diary"})
        receive_until(tv, lambda m: m["tipo"] == "stato" and m["stato"]["story_view"] == "diary")
    assert room.story_view == "diary"
    # The campaign remembers it: the next evening starts with the same view.
    assert campagne.leggi_salvataggio(room.campagna)["story_view"] == "diary"
    assert Stanza.da_campagna("ZZZZ", room.campagna).story_view == "diary"
