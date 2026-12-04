"""Pieraldo the innkeeper: his name, his two portraits, the order of the
opening (how many, the story, the volunteers) and travellers who come back."""

import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import campagne, portraits
from app.master import scheda_testo, volunteer_for
from tests.test_master import ricevi_fino_a

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.fixture
def client():
    with TestClient(server.app) as c:
        yield c


def new_room(client, nome="Prova", **extra):
    codice = client.post("/api/campagne", json={"nome": nome, **extra}).json()["codice"]
    return codice, server.locanda.trova(codice)


def test_pieraldo_by_default_a_real_name_for_a_human_master(client, monkeypatch):
    _, stanza = new_room(client)
    stanza.master = "pieno"  # in the tests there is no Claude, so rooms start with a human master
    assert stanza.stato()["master_name"] == "Pieraldo"
    monkeypatch.setenv("LOCANDA_MASTER_NOME", "Ottavio")
    assert stanza.stato()["master_name"] == "Ottavio"
    stanza.master = "umano"
    assert stanza.stato()["master_name"] == ""
    stanza.master_name = "Pieraldo"  # an event can still name him
    assert stanza.stato()["master_name"] == "Pieraldo"


def test_first_how_many_then_the_story(client):
    codice, stanza = new_room(client)
    with client.websocket_connect(f"/ws/{codice}") as tv:
        stato = tv.receive_json()["stato"]
        # The phones already wait for the story, but the TV first asks how many.
        assert stato["story_phase"] is True and stato["count_chosen"] is False
        tv.send_json({"tipo": "giocatori", "numero": 2})
        stato = ricevi_fino_a(tv, lambda m: m["tipo"] == "stato")["stato"]
        assert stato["count_chosen"] is True and stato["prologue_heard"] is False
        tv.send_json({"tipo": "racconta_storia"})
        ricevi_fino_a(tv, lambda m: m["tipo"] == "prologo")
        tv.send_json({"tipo": "storia_finita"})
        stato = ricevi_fino_a(tv, lambda m: m["tipo"] == "stato" and not m["stato"]["story_phase"])["stato"]
        # Now Pieraldo asks who volunteers.
        assert stato["prologue_heard"] is True


def test_in_teams_the_count_is_the_people(client):
    codice, stanza = new_room(client)
    stanza.play_mode = "teams"
    assert stanza.stato()["count_chosen"] is False
    stanza.people = 7
    assert stanza.stato()["count_chosen"] is True


def test_the_ready_stories_are_told_by_the_innkeeper():
    for folder in [campagne.CARTELLA_DEMO, *sorted(campagne.CARTELLA_AMBIENTAZIONI.iterdir())]:
        text = (folder / "presentazione.md").read_text(encoding="utf-8")
        assert text.startswith("Viandanti,") and "locandiere" in text
        assert "bancone e ditemi chi siete" in text


def test_pieraldo_portraits_are_shared_by_every_campaign(client, monkeypatch, tmp_path):
    monkeypatch.setattr(portraits, "DEFAULT_FOLDER", tmp_path / "nessuno")
    codice, stanza = new_room(client)
    shared = portraits.shared_folder()
    shared.mkdir(parents=True)
    (shared / "master.png").write_bytes(PNG)
    (shared / "master-locandiere.png").write_bytes(PNG)
    (shared / "someone-else.png").write_bytes(PNG)  # only Pieraldo's faces are shared
    assert set(stanza.stato()["portraits"]) == {"master", "master-locandiere"}
    answer = client.get(f"/api/stanze/{codice}/ritratti/master-locandiere")
    assert answer.status_code == 200 and answer.content == PNG
    # A campaign's own image wins over the shared one.
    own = portraits.folder(stanza.campagna)
    own.mkdir(parents=True)
    (own / "master.webp").write_bytes(b"RIFF0000WEBP")
    assert client.get(f"/api/stanze/{codice}/ritratti/master").content == b"RIFF0000WEBP"
    # The shared folder is not a campaign.
    assert all(c["id"] != "_locanda" for c in campagne.elenca())


def test_a_traveller_from_another_adventure_volunteers(client):
    _, old = new_room(client, "Vecchia storia")
    old.personaggi["brina"]["pf"] = 3
    old.personaggi["brina"]["giocatore"] = "Miryam"
    old.salva()
    portraits.folder(old.campagna).mkdir(parents=True)
    (portraits.folder(old.campagna) / "brina.png").write_bytes(PNG)

    codice, room = new_room(client, "Nuova storia")
    listed = client.get(f"/api/stanze/{codice}/viandanti").json()["viandanti"]
    brina = next(v for v in listed if v["nome"] == "Brina")
    assert brina["id"] == "vecchia-storia/brina" and brina["campagna"] == "Vecchia storia"
    assert all(not v["id"].startswith("nuova-storia/") for v in listed)

    answer = client.post(f"/api/stanze/{codice}/viandanti", json={"viandante": brina["id"]}).json()
    # The new campaign has its own Brina: the traveller gets a free key.
    assert answer["chiave"] == "brina-2"
    sheet = room.personaggi["brina-2"]
    assert sheet["pf"] == sheet["pf_max"] and "giocatore" not in sheet
    assert sheet["viaggi"] == ["Vecchia storia"]
    assert "Ha gia' viaggiato con la Locanda in: Vecchia storia." in scheda_testo(sheet)
    # A copy: the old adventure keeps its sheet as it was.
    assert old.personaggi["brina"]["pf"] == 3
    assert campagne.leggi_salvataggio(room.campagna)["personaggi"]["brina-2"]["nome"] == "Brina"


def test_the_portrait_comes_along_unless_there_is_one(client):
    _, old = new_room(client, "Vecchia storia")
    portraits.folder(old.campagna).mkdir(parents=True)
    (portraits.folder(old.campagna) / "tobia.png").write_bytes(PNG)
    codice, room = new_room(client, "Altra storia", personaggi="nuovi")
    client.post(f"/api/stanze/{codice}/viandanti", json={"viandante": "vecchia-storia/tobia"})
    assert "tobia" in portraits.available(room.campagna)


def test_travellers_only_before_the_game_and_only_real_ones(client):
    codice, room = new_room(client)
    for bad in ("prova/brina", "nessuna/brina", "../segreti", "solo-campagna"):
        assert client.post(f"/api/stanze/{codice}/viandanti", json={"viandante": bad}).status_code == 404
    room.iniziata = True
    assert client.post(f"/api/stanze/{codice}/viandanti", json={"viandante": "x/y"}).status_code == 409


def test_a_new_character_is_made_for_the_story_just_told(client):
    _, room = new_room(client)
    text = volunteer_for(room)
    assert "si e' fatto avanti" in text and "Guado delle Lucciole" in text


def test_the_repository_defaults_come_last(client, monkeypatch, tmp_path):
    defaults = tmp_path / "pieraldo"
    defaults.mkdir()
    (defaults / "master.png").write_bytes(PNG)
    (defaults / "master-locandiere.png").write_bytes(PNG)
    monkeypatch.setattr(portraits, "DEFAULT_FOLDER", defaults)
    codice, stanza = new_room(client)
    assert portraits.paths(stanza.campagna)["master"].parent == defaults
    shared = portraits.shared_folder()
    shared.mkdir(parents=True)
    (shared / "master.jpg").write_bytes(b"jpeg")
    found = portraits.paths(stanza.campagna)
    assert found["master"].parent == shared and found["master-locandiere"].parent == defaults
