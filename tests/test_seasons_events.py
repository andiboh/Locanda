"""Seasonal themes and special events."""

import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import campagne, events, seasons
from app.master import sistema
from app.stanze import Stanza


@pytest.fixture
def client():
    with TestClient(server.app) as c:
        yield c


# Seasons -------------------------------------------------------------------

def test_christmas_lasts_all_december_and_then_goes_away():
    assert seasons.default_theme(date(2026, 11, 30)) == "locanda"
    assert seasons.default_theme(date(2026, 12, 1)) == "natale"
    assert seasons.default_theme(date(2026, 12, 31)) == "natale"
    assert seasons.default_theme(date(2027, 1, 1)) == "locanda"
    assert seasons.for_home(date(2027, 1, 1)) is None
    assert seasons.for_home(date(2026, 12, 27))["weather"] == "neve"


def test_a_season_across_new_year():
    befana = seasons.Season(id="befana", name="Befana", theme="natale", start=(12, 20), end=(1, 6))
    assert befana.contains(date(2026, 12, 25)) and befana.contains(date(2027, 1, 6))
    assert not befana.contains(date(2027, 1, 7)) and not befana.contains(date(2026, 12, 19))


def test_pretend_today_from_the_env(monkeypatch):
    monkeypatch.setenv("LOCANDA_OGGI", "2026-12-27")
    assert seasons.today() == date(2026, 12, 27)
    monkeypatch.setenv("LOCANDA_OGGI", "non e' una data")
    assert seasons.today() == date.today()


def test_the_home_page_dresses_up_in_december(client, monkeypatch):
    assert client.get("/api/campagne").json()["stagione"] is None
    monkeypatch.setenv("LOCANDA_OGGI", "2026-12-04")
    assert client.get("/api/campagne").json()["stagione"]["theme"] == "natale"


def test_a_room_follows_the_season_unless_the_tv_chose(client, monkeypatch):
    monkeypatch.setenv("LOCANDA_OGGI", "2026-12-04")
    codice = client.post("/api/campagne", json={"nome": "Inverno"}).json()["codice"]
    assert client.get(f"/api/stanze/{codice}").json()["tema"] == "natale"
    # After the season, the same campaign goes back to the Locanda by itself.
    server.locanda.stanze.clear()
    monkeypatch.setenv("LOCANDA_OGGI", "2027-01-02")
    assert Stanza.da_campagna("ABCD", "inverno").tema == "locanda"
    # A theme chosen on the TV stays all year round.
    stanza = server.locanda.apri("inverno")
    with client.websocket_connect(f"/ws/{stanza.codice}") as tv:
        tv.receive_json()
        tv.send_json({"tipo": "tema", "tema": "luna"})
        tv.receive_json()
    monkeypatch.setenv("LOCANDA_OGGI", "2027-12-10")
    assert Stanza.da_campagna("ABCD", "inverno").tema == "luna"


def test_old_saves_keep_a_theme_chosen_by_hand():
    campagne.crea("Vecchia", "guado-delle-lucciole")
    campagne.scrivi_salvataggio("vecchia", {"nome": "Vecchia", "sessione": 3, "tema": "bordo"})
    assert Stanza.da_campagna("ABCD", "vecchia").tema == "bordo"


# Special events --------------------------------------------------------------

def private_event(event_id: str, data: dict) -> None:
    events.private_folder().mkdir(parents=True, exist_ok=True)
    (events.private_folder() / f"{event_id}.json").write_text(json.dumps(data), encoding="utf-8")


def test_the_example_event_opens_ready(client):
    info = client.get("/api/eventi/natale-alla-locanda").json()
    assert info["pronta"] and info["tema"] == "natale" and info["master_nome"] == "Pieraldo"
    assert client.get("/evento/natale-alla-locanda").status_code == 200
    # The first time the campaign is made from the ready setting.
    codice = client.post("/api/eventi/natale-alla-locanda/apri").json()["codice"]
    stanza = server.locanda.trova(codice)
    assert stanza.campagna == "natale-alla-locanda"
    assert stanza.tema == "natale" and stanza.theme_chosen
    assert stanza.play_mode == "teams" and stanza.answer_seconds == 120 and stanza.difficolta == "facile"
    # Without Claude (no API key) the master is a person, and the Google voice is not there.
    assert stanza.master == "umano" and stanza.voce == "gratis"
    assert stanza.stato()["master_name"] == "Pieraldo"
    # Opening it again gives the same room.
    assert client.post("/api/eventi/natale-alla-locanda/apri").json()["codice"] == codice


def test_a_private_event_wins_and_needs_its_story(client):
    private_event("natale-alla-locanda", {"nome": "Il nostro Natale", "campagna": "il-nostro-natale",
                                          "al_tavolo": ["Nonna", "Zio"]})
    info = client.get("/api/eventi/natale-alla-locanda").json()
    assert info["nome"] == "Il nostro Natale" and info["al_tavolo"]["nomi"] == ["Nonna", "Zio"]
    # The story is not written yet, and there is no setting to start from.
    assert info["pronta"] is False
    assert client.post("/api/eventi/natale-alla-locanda/apri").status_code == 409
    # Once the story is saved, the event opens.
    campagne.crea("Il nostro Natale", "guado-delle-lucciole")
    assert client.post("/api/eventi/natale-alla-locanda/apri").status_code == 200


def test_an_event_does_not_change_a_game_already_started(client):
    private_event("pranzo", {"campagna": "pranzo", "crea_da": "guado-delle-lucciole",
                             "partita": {"modo": "single", "difficolta": "difficile"}, "master_nome": "Pieraldo"})
    codice = client.post("/api/eventi/pranzo/apri").json()["codice"]
    stanza = server.locanda.trova(codice)
    stanza.iniziata, stanza.difficolta = True, "media"
    client.post("/api/eventi/pranzo/apri")
    assert stanza.difficolta == "media"


def test_events_with_strange_names_do_not_exist(client):
    assert client.get("/api/eventi/..%2Fsegreti").status_code == 404
    assert client.get("/api/eventi/nessuno").status_code == 404


def test_the_master_knows_his_name():
    campagne.crea("Con nome", "guado-delle-lucciole")
    stanza = Stanza.da_campagna("ABCD", "con-nome")
    # Pieraldo the innkeeper by default; an event can give another name.
    assert "Ti chiami Pieraldo. Sei il locandiere" in sistema(stanza)
    stanza.master_name = "Ottavio"
    assert "Ti chiami Ottavio" in sistema(stanza)
