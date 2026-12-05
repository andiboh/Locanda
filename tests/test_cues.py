"""The master's stage directions: the camera and the key moments (app/cues.py, app/moments.py)."""

import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import cues, master, moments
from app.story_stream import visible_part, visible_with_cues

STORY = ("Le rotaie si dividono davanti a voi.\n\n[inquadra: sinistra]\n\n"
         "A sinistra un cunicolo nero.\n\n**[momento: Stella spezzata | CRAC!]**\n\n"
         "La Stella si spezza in cinque frammenti.\n\n[inquadra: tutto]\n\nChe cosa fate?")


@pytest.fixture
def client():
    with TestClient(server.app) as c:
        yield c


def test_directions_leave_the_story_and_remember_where_they_were():
    clean, found = cues.split(STORY)
    assert "[" not in clean and "inquadra" not in clean
    # Removing a direction between two paragraphs leaves one blank line, not three.
    assert "\n\n\n" not in clean
    camera, moment, back = found
    assert camera == {"kind": "camera", "shot": "sinistra", "at": clean.index("A sinistra")}
    assert moment["name"] == "stella-spezzata" and moment["word"] == "CRAC!"
    # A key moment covers the paragraph after it: that is its caption on the TV.
    assert clean[moment["at"]:moment["end"]] == "La Stella si spezza in cinque frammenti."
    assert back["shot"] == "tutto" and clean[back["at"]:] == "Che cosa fate?"


def test_unknown_or_broken_directions():
    clean, found = cues.split("Prima.\n[inquadra: dietro]\n[momento: ]\nDopo [inquadra: sinistra] nel mezzo.")
    # An unknown shot is dropped; a direction inside a sentence stays text.
    assert found == []
    assert clean == "Prima.\nDopo [inquadra: sinistra] nel mezzo."


def test_the_live_story_is_always_the_start_of_the_final_one():
    clean, _ = cues.split(STORY)
    for cut in range(len(STORY)):
        shown = visible_part(STORY[:cut])
        assert clean.startswith(shown), (cut, shown)
    # The directions go to the TV with the live text, positions included.
    _, live_cues = visible_with_cues(STORY[:STORY.index("A sinistra") + 30])
    assert live_cues[0]["shot"] == "sinistra"


def test_the_diary_gets_the_clean_text_and_the_directions():
    voice = cues.master_voice(STORY)
    assert voice["tipo"] == "master" and "[" not in voice["testo"]
    assert [c["kind"] for c in voice["cues"]] == ["camera", "moment", "camera"]
    assert "cues" not in cues.master_voice("Solo racconto.")


def test_the_master_knows_the_directions_and_the_moments_ready(client):
    assert "[inquadra: sinistra]" in master.ISTRUZIONI and "[momento: nome]" in master.ISTRUZIONI
    code = client.post("/api/campagne", json={"nome": "Serata", "master": "umano"}).json()["codice"]
    room = server.locanda.trova(code)
    assert "Momenti chiave" not in master.stato_per_il_master(room)
    folder = moments.folder(room.campagna)
    folder.mkdir(parents=True)
    (folder / "stella-spezzata.png").write_bytes(b"\x89PNG fake")
    (folder / "Non Valido.png").write_bytes(b"x")
    assert "stella-spezzata" in master.stato_per_il_master(room)
    assert list(room.stato()["moments"]) == ["stella-spezzata"]
    assert client.get(f"/api/stanze/{code}/momenti/stella-spezzata").content == b"\x89PNG fake"
    assert client.get(f"/api/stanze/{code}/momenti/Non Valido").status_code == 404
    assert client.get(f"/api/stanze/{code}/momenti/..%2Fcampagna").status_code == 404


def test_a_human_master_can_write_directions_too(client):
    from tests.aiuti import partita_iniziata
    code = client.post("/api/campagne", json={"nome": "Serata", "master": "umano"}).json()["codice"]
    partita_iniziata(code, "brina")
    room = server.locanda.trova(code)
    with client.websocket_connect(f"/ws/{code}?m={room.chiave_master}") as screen:
        screen.receive_json()
        screen.send_json({"tipo": "racconta", "testo": "Silenzio.\n[inquadra: vicino]\nUn occhio si apre."})
        for _ in range(10):
            message = screen.receive_json()
            if message["tipo"] == "voce":
                break
    voice = room.diario[-1]
    assert voice["testo"] == "Silenzio.\nUn occhio si apre." and voice["cues"][0]["shot"] == "vicino"
