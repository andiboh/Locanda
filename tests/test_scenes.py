"""The pictures of the places: the shared library, the campaign's own, and the painting (app/scenes.py)."""

import asyncio
import base64

import httpx
import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import campagne, master, portraits, scenes

PNG = b"\x89PNG scena"


@pytest.fixture
def client():
    with TestClient(server.app) as c:
        yield c


def tags(**changes):
    base = {"luogo": "taverna", "ambiente": "locanda", "momento": "notte", "meteo": "sereno", "stagione": "inverno"}
    return {**base, **changes}


def fake_google(monkeypatch, status=200):
    sent = []

    async def ask(body, model_name=None):
        sent.append((body, model_name))
        if status != 200:
            return httpx.Response(status, text="no")
        data = base64.b64encode(PNG).decode()
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [
            {"inlineData": {"mimeType": "image/png", "data": data}}]}}]})

    monkeypatch.setattr(portraits, "ask_google", ask)
    monkeypatch.setenv("GEMINI_API_KEY", "prova")
    return sent


def open_room(client):
    code = client.post("/api/campagne", json={"nome": "Serata", "master": "umano"}).json()["codice"]
    return code, server.locanda.trova(code)


def test_the_library_matches_by_tags_and_takes_turns():
    assert scenes.pick(tags()) is None
    first = scenes.add(PNG, "image/png", tags(), "una taverna", "a")
    second = scenes.add(PNG, "image/png", tags(meteo="neve"), "una taverna", "b")
    scenes.add(PNG, "image/png", tags(momento="giorno"), "una taverna", "c")
    # The time of day must be the same; the weather only adds points.
    assert scenes.pick(tags(meteo="neve"))["file"] == second["file"]
    assert scenes.pick(tags(meteo="pioggia"))["file"] in (first["file"], second["file"])
    # Equal pictures take turns: the one seen least recently comes first.
    seen = {scenes.pick(tags(meteo="pioggia"))["file"] for _ in range(2)}
    assert seen == {first["file"], second["file"]}
    # The season must agree when both say it; a different place never fits.
    assert scenes.pick(tags(stagione="estate")) is None
    assert scenes.pick(tags(luogo="miniera")) is None
    assert scenes.variants(tags()) == 2


def test_a_picture_deleted_by_hand_leaves_the_library():
    entry = scenes.add(PNG, "image/png", tags(), "", "a")
    (scenes.library_folder() / entry["file"]).unlink()
    assert scenes.pick(tags()) is None


def test_the_campaign_pictures_win(client):
    code, room = open_room(client)
    scenes.add(PNG, "image/png", tags(), "", "altra")
    folder = scenes.campaign_folder(room.campagna)
    folder.mkdir(parents=True)
    (folder / "la-bottega-del-giocattolaio.png").write_bytes(b"own")
    assert scenes.choose(room.campagna, "La bottega del giocattolaio", tags()) == {
        "source": "campagna", "file": "la-bottega-del-giocattolaio.png"}
    assert scenes.choose(room.campagna, "Il Cinghiale d'Oro", tags())["source"] == "libreria"
    assert scenes.file_of(room.campagna, {"source": "campagna", "file": "../costi.md"}) is None


def test_the_tool_paints_a_new_place_and_keeps_it(client, monkeypatch):
    sent = fake_google(monkeypatch)
    monkeypatch.setenv("LOCANDA_MODELLO_SCENE", "modello-scene")
    code, room = open_room(client)
    data = {"titolo": "Il Cinghiale d'Oro", "ambiente": "locanda", "momento": "notte", "meteo": "neve",
            "luogo": "Taverna", "stagione": "inverno", "descrizione": "Una taverna di legno con il camino."}

    async def play():
        async def nothing(_):
            return None
        await master.esegui_strumento(room, "cambia_scena", data, nothing)
        await asyncio.gather(*scenes._running)

    asyncio.run(play())
    body, model_name = sent[0]
    prompt = body["contents"][0]["parts"][0]["text"]
    assert model_name == "modello-scene" and "no characters" in prompt and "camino" in prompt
    assert body["generationConfig"]["imageConfig"]["aspectRatio"] == "16:9"
    assert room.scene_image["source"] == "libreria" and room.costi["scene"] == 1
    url = room.stato()["scene_picture"]
    assert url.startswith(f"/api/stanze/{code}/scena?v=taverna-notte-")
    assert client.get(f"/api/stanze/{code}/scena").content == PNG
    # Next time the same kind of place comes from the library: no new picture.
    room.scene_image, room.scene_tags = None, None
    asyncio.run(play())
    assert len(sent) == 1 and room.scene_image is not None
    tool = next(t for t in master.strumenti(room) if t["name"] == "cambia_scena")
    assert {"luogo", "stagione", "descrizione"} <= set(tool["input_schema"]["required"])


def test_without_key_or_when_off_the_drawn_background_stays(client, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    code, room = open_room(client)
    room.scene_tags = tags()
    assert scenes.paint(room) is False and room.stato()["scene_picture"] is None
    fake_google(monkeypatch)
    room.scene_ai = False
    assert scenes.paint(room) is False
    assert client.get(f"/api/stanze/{code}/scena").status_code == 404


def test_google_fails_the_game_goes_on(client, monkeypatch):
    fake_google(monkeypatch, status=429)
    code, room = open_room(client)
    room.scene_tags = tags()

    async def run():
        assert scenes.paint(room)
        await asyncio.gather(*scenes._running)

    asyncio.run(run())
    assert room.scene_image is None and room.scene_pending is False and room.costi.get("scene", 0) == 0


def test_the_bill_has_the_scenes():
    campagne.cartella("conti").mkdir(parents=True)
    campagne.registra_costo_serata("conti", 1, "pieno", {"chiamate": 3, "dollari": 0.1, "scene": 2,
                                                          "dollari_scene": 0.134})
    text = campagne.leggi_testo("conti", "costi.md")
    assert "| Dollari ascolto | Scene | Dollari scene |" in text and "| 2 | 0.1340 |" in text


def test_the_bill_of_the_fifth_of_december_gets_the_scene_columns():
    folder = campagne.cartella("quinta")
    folder.mkdir(parents=True)
    (folder / "costi.md").write_text("# Quanto costa una serata\n\n" + campagne.PREVIOUS_COSTS_HEADER + "\n"
                                     "|---|---|---|---|---|---|---|---|---|---|---|\n"
                                     "| 05/12/2026 | 1 | pieno | 4 | 0.2000 | 1 | 0.0670 | 0 | 0.0000 | 900 | 0.2670 |\n",
                                     encoding="utf-8")
    campagne.registra_costo_serata("quinta", 2, "pieno", {"chiamate": 1, "dollari": 0.01})
    table = [line for line in campagne.leggi_testo("quinta", "costi.md").splitlines() if line.startswith("|")]
    assert len(table) == 4 and all(line.count("|") == 14 for line in table)
    assert "| 0.0000 |  |  | 900 | 0.2670 |" in table[2]


def test_the_master_knows_the_pictures_of_the_story(client):
    code, room = open_room(client)
    assert "Immagini pronte" not in master.stato_per_il_master(room)
    folder = scenes.campaign_folder(room.campagna)
    folder.mkdir(parents=True)
    (folder / "la-bottega-del-giocattolaio.png").write_bytes(b"own")
    assert "la-bottega-del-giocattolaio" in master.stato_per_il_master(room)


def corridor(title):
    return {"titolo": title, "ambiente": "sotterraneo", "momento": "notte", "meteo": "sereno",
            "luogo": "corridoio", "stagione": "autunno", "descrizione": "Un corridoio di pietra."}


def test_a_new_place_of_the_same_kind_gets_a_picture_of_its_own(client, monkeypatch):
    # Bug of 5/12: "Il corridoio dei topi" and then "La porta delle tre campane",
    # both a corridor at night: the TV kept the same painting and only zoomed.
    sent = fake_google(monkeypatch)
    code, room = open_room(client)

    async def go(title):
        async def nothing(_):
            return None
        await master.esegui_strumento(room, "cambia_scena", corridor(title), nothing)
        await asyncio.gather(*scenes._running)

    asyncio.run(go("Il corridoio dei topi"))
    first = room.scene_image
    assert len(sent) == 1 and first["source"] == "libreria"
    # The same place again (the tool called twice): nothing changes, nothing is paid.
    asyncio.run(go("Il corridoio dei topi"))
    assert len(sent) == 1 and room.scene_image == first
    # Another place of the same kind: a new painting, not the same one.
    asyncio.run(go("La porta delle tre campane"))
    assert len(sent) == 2 and room.scene_image != first and room.scene_title == "La porta delle tre campane"
    # With two corridors in the library, the next corridor takes the other one: no new painting.
    asyncio.run(go("Il pozzo"))
    assert len(sent) == 2 and room.scene_image["file"] == first["file"]


def test_without_painting_the_old_picture_stays_for_a_new_place_of_the_same_kind(client, monkeypatch):
    fake_google(monkeypatch)
    code, room = open_room(client)
    entry = scenes.add(PNG, "image/png", scenes.tags_of(corridor("x"), "sotterraneo", "notte", "sereno"), "", "a")
    room.scene_ai = False
    room.ambiente, room.momento, room.weather = "sotterraneo", "notte", "sereno"
    asyncio.run(scenes.show(room, "Il corridoio dei topi", corridor("Il corridoio dei topi")))
    asyncio.run(scenes.show(room, "La porta delle tre campane", corridor("La porta delle tre campane")))
    assert room.scene_image == {"source": "libreria", "file": entry["file"]} and not scenes._running


def test_a_place_reached_while_google_paints_is_painted_after(client, monkeypatch):
    sent = fake_google(monkeypatch)
    code, room = open_room(client)
    room.ambiente, room.momento, room.weather = "sotterraneo", "notte", "sereno"

    async def go():
        await scenes.show(room, "Il corridoio dei topi", corridor("Il corridoio dei topi"))
        await scenes.show(room, "La porta delle tre campane", corridor("La porta delle tre campane"))
        assert room.scene_queued
        while scenes._running:
            await asyncio.gather(*list(scenes._running))

    asyncio.run(go())
    assert len(sent) == 2 and room.scene_image is not None and not room.scene_queued
