"""Shots: the picture changes at the right sentence, [scena: nome] (app/shots.py)."""

import asyncio
import base64
import json

import httpx
import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import campagne, cues, master, portraits, scenes, shots

PNG = b"\x89PNG inquadratura"
PLAN = {"id": "valfonda", "inquadrature": [
    {"nome": "navata-altare", "quando": "dentro la cappella", "momento": "notte",
     "descrizione": "Dentro la cappella: la navata e l'altare con le impronte nella polvere."},
    {"nome": "botola", "quando": "sotto l'altare", "descrizione": "La botola con il chiavistello."},
]}
STORY = ("Spingete la porta ed entrate.\n[scena: navata-altare]\nLa navata e' fredda, e nella polvere "
         "ci sono impronte piccole.\n\nTocca a: chiunque")


@pytest.fixture
def client():
    with TestClient(server.app) as c:
        yield c


@pytest.fixture(autouse=True)
def forget():
    for kept in (shots._asked, shots._preparing, shots._improvised):
        kept.clear()
    yield
    for kept in (shots._asked, shots._preparing, shots._improvised):
        kept.clear()


def fake_google(monkeypatch):
    sent = []

    async def ask(body, model_name=None):
        sent.append(body["contents"][0]["parts"][0]["text"])
        data = base64.b64encode(PNG).decode()
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [
            {"inlineData": {"mimeType": "image/png", "data": data}}]}}]})

    monkeypatch.setattr(portraits, "ask_google", ask)
    monkeypatch.setenv("GEMINI_API_KEY", "prova")
    return sent


def open_room(client, plan=PLAN, name="Serata"):
    code = client.post("/api/campagne", json={"nome": name, "master": "umano"}).json()["codice"]
    room = server.locanda.trova(code)
    if plan:
        (campagne.cartella(room.campagna) / shots.FILE).write_text(json.dumps(plan), encoding="utf-8")
    return code, room


async def settle():
    while shots._running:
        await asyncio.gather(*list(shots._running))


def test_a_scene_line_is_a_direction_with_an_optional_description():
    text, found = cues.split("Entrate.\n[scena: Navata altare]\nFa freddo.\n"
                             "**[scena: pozzo | Un pozzo di pietra, di notte]**\nAcqua scura.")
    assert text == "Entrate.\nFa freddo.\nAcqua scura."
    assert found[0] == {"kind": "scene", "name": "navata-altare", "at": 9}
    assert found[1]["name"] == "pozzo" and found[1]["description"] == "Un pozzo di pietra, di notte"


def test_the_story_list_lives_with_the_story_and_the_campaign_pictures_win(client):
    code, room = open_room(client)
    assert shots.story_id(room.campagna) == "valfonda"
    assert "- navata-altare: dentro la cappella" in shots.for_master(room.campagna)
    assert "# Inquadrature preparate" in master.sistema(room)
    store = shots.store(room.campagna)
    store.mkdir(parents=True)
    (store / "botola.png").write_bytes(b"store")
    own = scenes.campaign_folder(room.campagna)
    own.mkdir(parents=True)
    (own / "botola.png").write_bytes(b"own")
    assert shots.paths(room.campagna)["botola"].read_bytes() == b"own"
    # Another copy of the same story (a new game, the bots) shares the pictures of the store.
    _, other = open_room(client, name="Altra serata")
    assert shots.paths(other.campagna)["botola"].read_bytes() == b"store"
    assert set(room.stato()["shots"]) == {"botola"}


def test_a_listed_shot_is_painted_with_its_own_description_as_soon_as_it_is_written(client, monkeypatch):
    sent = fake_google(monkeypatch)
    code, room = open_room(client)
    text, found = cues.split(STORY)

    async def go(complete):
        started = shots.on_story(room, text, found, complete)
        await settle()
        return started

    assert asyncio.run(go(False)) == ["navata-altare"]
    assert "impronte nella polvere" in sent[0] and "at night" in sent[0] and "No text" in sent[0]
    assert room.shot_this_turn and room.scene_shot is None  # the story is not complete yet
    assert client.get(f"/api/stanze/{code}/inquadrature/navata-altare").content == PNG
    assert client.get(f"/api/stanze/{code}/inquadrature/altro").status_code == 404
    assert room.costi["scene"] == 1
    # Complete: the shot on screen is known, and it is never painted twice.
    assert asyncio.run(go(True)) == []
    assert len(sent) == 1
    state = room.stato()
    assert state["scene_shot"] == "navata-altare" and "navata-altare" in state["shots"]


def test_a_shot_made_up_by_the_master_is_painted_with_the_context_and_capped(client, monkeypatch):
    sent = fake_google(monkeypatch)
    monkeypatch.setenv("LOCANDA_TETTO_INQUADRATURE", "1")
    code, room = open_room(client, plan=None)
    room.scena, room.scene_description, room.ambiente = "Il cortile", "Un cortile di pietra.", "villaggio"
    text, found = cues.split("Girate l'angolo.\n[scena: pozzo | Un pozzo coperto d'edera]\nUn pozzo vecchio.\n"
                             "[scena: statua | Una statua spezzata]\nUna statua.\n[scena: arco]\nUn arco.")

    async def go():
        started = shots.on_story(room, text, found, complete=True)
        await settle()
        return started

    # The first one is painted; the second is over the cap; the third has nothing to paint.
    assert asyncio.run(go()) == ["pozzo"]
    assert "Il cortile" in sent[0] and "Un pozzo coperto d'edera" in sent[0] and "outside" in sent[0]
    assert "Un pozzo vecchio." in sent[0]
    # Saved under the campaign itself, since it has no list of its own.
    assert (shots.store(room.campagna) / "pozzo.png").is_file()
    assert room.scene_shot == "arco"  # the last one written: no picture, so the TV keeps the place


def test_the_story_list_is_prepared_in_the_background_only_for_claude(client, monkeypatch):
    sent = fake_google(monkeypatch)
    code, room = open_room(client)

    async def go():
        started = shots.prepare(room)
        await settle()
        return started

    assert asyncio.run(go()) is False and not sent  # a human master writes no shots
    room.master = "economico"
    assert asyncio.run(go()) is True
    assert len(sent) == 2 and set(shots.paths(room.campagna)) == {"navata-altare", "botola"}
    assert asyncio.run(go()) is False and len(sent) == 2  # all ready: nothing more to pay


def test_a_place_with_a_shot_in_the_same_turn_is_not_painted(client, monkeypatch):
    sent = fake_google(monkeypatch)
    code, room = open_room(client)
    text, found = cues.split(STORY)
    data = {"titolo": "La cappella", "ambiente": "tempio", "momento": "notte", "meteo": "sereno",
            "luogo": "cappella", "stagione": "inverno", "descrizione": "Una cappella."}

    async def go():
        async def nothing(_):
            return None
        shots.on_story(room, text, found, complete=True)
        await master.esegui_strumento(room, "cambia_scena", data, nothing)
        await settle()
        await asyncio.gather(*scenes._running)

    asyncio.run(go())
    # Only the shot was painted, not the place; and the shot belongs to the new place.
    assert len(sent) == 1 and "impronte" in sent[0]
    assert room.scena == "La cappella" and room.stato()["scene_shot"] == "navata-altare"


def test_the_demo_has_its_shots():
    plan = json.loads((campagne.CARTELLA_DEMO / shots.FILE).read_text(encoding="utf-8"))
    names = [s["nome"] for s in plan["inquadrature"]]
    assert plan["id"] == "demo-valfonda" and "navata-altare" in names and "botola-chiavistello" in names
    assert all(cues.slug(n) == n for n in names)


def test_the_shipped_stories_keep_their_pictures_in_the_repository(client, monkeypatch, tmp_path):
    monkeypatch.setattr(shots, "REPOSITORY_STORE", tmp_path / "esempi-inquadrature")
    monkeypatch.setattr(shots, "shipped_ids", lambda: {"valfonda"})
    code, room = open_room(client)
    assert shots.store(room.campagna) == tmp_path / "esempi-inquadrature" / "valfonda"
    # A picture painted before, in campagne/, is still used, and copied over once to be committed.
    old = shots.local_store(room.campagna)
    old.mkdir(parents=True)
    (old / "botola.png").write_bytes(b"old")
    assert shots.paths(room.campagna)["botola"].read_bytes() == b"old"
    assert shots.bring_into_repository(room.campagna) == ["botola"]
    assert shots.paths(room.campagna)["botola"].parent == shots.store(room.campagna)
    assert shots.bring_into_repository(room.campagna) == []


def test_the_demo_is_a_shipped_story():
    assert "demo-valfonda" in shots.shipped_ids()
