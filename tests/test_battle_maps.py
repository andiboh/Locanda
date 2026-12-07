"""The fight on the map, 7/12: a turn in two moments, what the master sees, the
map that waits for the story, and the painted maps kept in a library."""

import asyncio
import struct
import zlib

import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import battle_maps, mappa
from app.master import esegui_strumento, stato_per_il_master
from tests.test_map_turns import fight


@pytest.fixture
def client():
    with TestClient(server.app) as c:
        yield c


async def nothing(_):
    pass


# A turn in two moments --------------------------------------------------------

def test_asking_again_before_the_action_gives_no_new_movement(client):
    stanza = fight(client)
    stanza.new_turn(["ilda"])
    x, y = stanza.mappa["pedine"]["pg:ilda"].values()
    stanza.move_character("ilda", x + 6, y)
    assert stanza.movement_left("ilda") == 0
    # The master speaks again (someone else wrote, a roll...) and calls Ilda again:
    # she has not acted yet, so the movement of her turn is still spent.
    stanza.new_turn(["ilda"])
    assert stanza.movement_left("ilda") == 0
    # She acts: next time she is called, her movement is whole again.
    assert stanza.close_turn("ilda")[0].startswith("[Mappa] Ilda si e' spostato di 9 metri.")
    stanza.new_turn(["ilda"])
    assert stanza.movement_left("ilda") == 6


def test_nobody_moves_while_nobody_is_called(client):
    stanza = fight(client)
    stanza.new_turn()   # the master is thinking, or wrote no "Tocca a"
    assert stanza.movement_left("ilda") == 0 and stanza.movement_left("pim") == 0
    x, y = stanza.mappa["pedine"]["pg:ilda"].values()
    with pytest.raises(ValueError):
        stanza.move_character("ilda", x + 1, y)


def test_stop_here_tells_the_master_once(client):
    stanza = fight(client)
    stanza.new_turn(["ilda"])
    x, y = stanza.mappa["pedine"]["pg:ilda"].values()
    stanza.move_character("ilda", x + 2, y)
    line = stanza.halt("ilda")
    assert line.startswith("[Mappa] Ilda si e' spostato di 3 metri.") and "Lupo" in line
    assert stanza.movement_left("ilda") == 0
    assert "pg:ilda" in stanza.vista_mappa()["fermi"]
    assert stanza.close_turn("ilda") == []   # already told: not twice


def test_the_action_from_the_phone_carries_the_move(client):
    stanza = fight(client)
    stanza.master = "pieno"
    stanza.new_turn(["ilda"])
    x, y = stanza.mappa["pedine"]["pg:ilda"].values()
    asyncio.run(server.messaggio_dal_telefono(stanza, "ilda", {"tipo": "muovi", "x": x + 3, "y": y}))
    asyncio.run(server.messaggio_dal_telefono(stanza, "ilda", {"tipo": "azione", "testo": "Attacco il lupo"}))
    move = next(i for i, n in enumerate(stanza.novita) if n.startswith("[Mappa] Ilda"))
    action = next(i for i, n in enumerate(stanza.novita) if "Attacco il lupo" in n)
    assert move < action


# What the master sees ----------------------------------------------------------

def test_the_master_sees_water_and_cover():
    griglia = ["." * mappa.LARGHEZZA for _ in range(mappa.ALTEZZA)]
    griglia[5] = "..~" + "." * 4 + "#" + "." * (mappa.LARGHEZZA - 8)
    m = {"griglia": griglia, "pedine": {"pg:luna": {"x": 2, "y": 5}, "nemico:Lupo": {"x": 10, "y": 5}}}
    righe = mappa.surroundings(m, "pg:luna", {"pg:luna": "Luna", "nemico:Lupo": "Lupo"})
    assert "nell'acqua bassa" in righe[0]
    assert "a 12 metri da Lupo, con un ostacolo in mezzo (copertura)" in righe[1]


def test_the_state_for_the_master_names_every_pawn(client):
    stanza = fight(client)
    testo = stato_per_il_master(stanza)
    assert "Sulla mappa, Lupo e'" in testo and "Sulla mappa, Ilda e'" in testo


# The map waits for the story ---------------------------------------------------

def test_with_claude_the_new_map_waits_for_the_story(client):
    stanza = fight(client)
    stanza.mappa = None
    stanza.nemici = []
    asyncio.run(esegui_strumento(stanza, "aggiungi_nemici",
                                 {"nemici": [{"nome": "Lupo", "tipo": "bestia", "pf": 11}]}, nothing))
    assert stanza.map_hidden and stanza.vista_mappa()["nascosta"]
    asyncio.run(server.reveal_map(stanza))
    assert not stanza.map_hidden


def test_with_the_human_master_the_map_comes_at_once(client):
    stanza = fight(client)
    stanza.master = "umano"
    stanza.mappa = None
    stanza.nemici = []
    asyncio.run(esegui_strumento(stanza, "aggiungi_nemici",
                                 {"nemici": [{"nome": "Lupo", "tipo": "bestia", "pf": 11}]}, nothing))
    assert stanza.mappa is not None and not stanza.map_hidden


# Painted maps ------------------------------------------------------------------

def test_the_sketch_is_a_real_png_of_the_grid():
    griglia = mappa.genera("grotta", "uno")
    data = battle_maps.sketch(griglia)
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    width, height = struct.unpack(">II", data[16:24])
    assert (width, height) == (1280, 720)
    # The first pixel of the first square (after the left margin) has the colour of that square.
    start = data.index(b"IDAT") + 4
    length = struct.unpack(">I", data[start - 8:start - 4])[0]
    raw = zlib.decompress(data[start:start + length])
    pixel = raw[1 + battle_maps.MARGIN * 3: 1 + battle_maps.MARGIN * 3 + 3]
    assert tuple(pixel) == battle_maps.COLOURS[griglia[0][0]]


def put_in_library(stanza, file, luogo, ambiente="strada"):
    battle_maps.folder().mkdir(parents=True, exist_ok=True)
    (battle_maps.folder() / file).write_bytes(b"png")
    entries = battle_maps.load_index()
    entries.append({"file": file, "ambiente": ambiente, "luogo": luogo,
                    "griglia": mappa.genera(ambiente, file)})
    battle_maps.save_index(entries)


def test_a_fight_reuses_the_library_without_painting(client):
    stanza = fight(client)
    stanza.ambiente, stanza.scene_title = "strada", "Il ponte vecchio"
    put_in_library(stanza, "altrove-1.png", "bosco-nero")
    put_in_library(stanza, "ponte-1.png", "il-ponte-vecchio")
    put_in_library(stanza, "grotta-1.png", "grotta", ambiente="grotta")
    stanza.mappa = None
    battle_maps.open_for_fight(stanza)          # no event loop here: nothing can be painted
    assert stanza.mappa["dipinta"] == "ponte-1.png"    # the same place first
    assert stanza.vista_mappa()["immagine"] == "/api/mappe-dipinte/ponte-1.png"
    stanza.mappa = None
    battle_maps.open_for_fight(stanza)
    assert stanza.mappa["dipinta"] == "altrove-1.png"  # then another road, never the cave
    stanza.mappa = None
    battle_maps.open_for_fight(stanza)
    assert "dipinta" not in stanza.mappa              # all used: the drawn grid


def test_only_library_maps_are_served(client):
    stanza = fight(client)
    put_in_library(stanza, "ponte-1.png", "ponte")
    assert client.get("/api/mappe-dipinte/ponte-1.png").status_code == 200
    assert client.get("/api/mappe-dipinte/indice.json").status_code == 404


def test_a_new_painting_goes_under_the_pawns_and_into_the_library(client, monkeypatch):
    stanza = fight(client)
    stanza.scene_title = "La cantina del mulino"

    async def fake_paint(griglia, text):
        assert "La cantina del mulino" in text and "top-down" in text.lower() or "above" in text
        return b"painted", "image/png"

    monkeypatch.setattr(battle_maps, "paint", fake_paint)
    the_map = stanza.mappa
    asyncio.run(battle_maps._paint(stanza, the_map))
    assert the_map["dipinta"].startswith("la-cantina-del-mulino-")
    entry = battle_maps.load_index()[0]
    assert entry["griglia"] == the_map["griglia"] and entry["ambiente"] == stanza.ambiente
    assert stanza.costi["scene"] == 1
