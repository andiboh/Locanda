"""The comic of the evening (app/evening_comic.py)."""

import asyncio

import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import cues, evening_comic, master


@pytest.fixture
def client():
    with TestClient(server.app) as c:
        yield c


def open_room(client):
    code = client.post("/api/campagne", json={"nome": "Serata", "master": "umano"}).json()["codice"]
    room = server.locanda.trova(code)
    room.iniziata = True
    return code, room


def change_place(room, title):
    async def nothing(_):
        return None
    asyncio.run(master.esegui_strumento(room, "cambia_scena", {
        "titolo": title, "ambiente": "locanda", "momento": "notte", "meteo": "sereno",
        "luogo": "taverna", "stagione": "inverno", "descrizione": ""}, nothing))


def test_the_log_keeps_places_lines_and_moments(client):
    code, room = open_room(client)
    change_place(room, "Il Cinghiale d'Oro")
    room.annota(cues.master_voice("Il camino scoppietta. Fuori nevica.\n\nOste Bruno: «Benvenuti, viandanti!»"))
    room.annota({"tipo": "azione", "autore": "Luna", "testo": "Ordino una cioccolata calda."})
    room.annota(cues.master_voice("Un rumore secco.\n\n[momento: stella-spezzata | CRAC!]\n\n"
                                  "La Stella si spezza in cinque frammenti.\n\nChe cosa fate?"))
    place, moment = room.scene_log
    assert place["titolo"] == "Il Cinghiale d'Oro" and place["didascalia"] == "Il camino scoppietta."
    assert place["battute"] == [{"chi": "Oste Bruno", "testo": "Benvenuti, viandanti!"}]
    assert place["azioni"][0]["chi"] == "Luna"
    assert moment["kind"] == "momento" and moment["scritta"] == "CRAC!"
    assert moment["didascalia"] == "La Stella si spezza in cinque frammenti."
    page = asyncio.run(evening_comic.build(room))
    assert [p["kind"] for p in page["pannelli"]] == ["scena", "momento"]
    assert page["pannelli"][0]["battuta"] == "Benvenuti, viandanti!"
    assert page["pannelli"][0]["ritratto"] == "oste-bruno"


def test_at_most_ten_panels_with_every_moment():
    entries = [{"kind": "scena", "titolo": f"Luogo {i}", "didascalia": "x", "battute": [], "azioni": []}
               for i in range(20)]
    entries[7] = {"kind": "momento", "nome": "drago", "didascalia": "Il drago!", "battute": [], "azioni": []}
    chosen = evening_comic.choose_free(entries)
    assert len(chosen) == 10 and entries[7] in chosen
    assert chosen[0]["titolo"] == "Luogo 0" and chosen[-1]["titolo"] == "Luogo 19"


def test_the_editor_cannot_invent_lines_or_panels():
    entries = [{"kind": "scena", "titolo": "A", "didascalia": "uno",
                "battute": [{"chi": "Oste", "testo": "Ciao"}], "azioni": []},
               {"kind": "scena", "titolo": "B", "didascalia": "due", "battute": [], "azioni": []}]
    answer = {"titolo": "Una serata", "pannelli": [
        {"indice": 1, "didascalia": "Poi, al ponte...", "chi": "Troll", "battuta": "Inventata"},
        {"indice": 0, "didascalia": "Intanto...", "chi": "Oste", "battuta": "«Ciao»"},
        {"indice": 0, "didascalia": "doppione", "chi": "", "battuta": ""},
        {"indice": 9, "didascalia": "non esiste", "chi": "", "battuta": ""}]}
    page = evening_comic.edited_page(entries, answer)
    assert [p["titolo"] for p in page["pannelli"]] == ["A", "B"]
    assert page["pannelli"][0]["battuta"] == "Ciao" and page["pannelli"][1]["battuta"] == ""


def test_closing_the_session_saves_the_comic(client):
    code, room = open_room(client)
    change_place(room, "La bottega del giocattolaio")
    room.annota(cues.master_voice("Mille giocattoli vi guardano dagli scaffali."))
    with client.websocket_connect(f"/ws/{code}") as tv:
        tv.send_json({"tipo": "chiudi_sessione"})
        message = tv.receive_json()
        while message.get("tipo") != "sessione_chiusa":
            message = tv.receive_json()
    assert message["fumetto"] == f"/fumetto/{room.campagna}/1"
    assert room.scene_log == []
    page = client.get(f"/api/campagne/{room.campagna}/fumetti/1").json()
    assert page["pannelli"][0]["titolo"] == "La bottega del giocattolaio"
    assert client.get(f"/api/campagne/{room.campagna}/fumetti").json() == {"sessioni": [1]}
    assert client.get(f"/fumetto/{room.campagna}/1").status_code == 200
    assert client.get(f"/api/campagne/{room.campagna}/fumetti/1/qr").headers["content-type"].startswith("image/svg")
    assert client.get(f"/api/campagne/{room.campagna}/fumetti/2").status_code == 404
    assert client.get("/api/campagne/..%2F/fumetti/1").status_code == 404
    assert client.get(f"/api/campagne/{room.campagna}/immagini/scena?source=libreria&file=..%2Fx").status_code == 404
