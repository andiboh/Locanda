"""The turn-based map: a pawn moves only in its turn, at most its speed per turn."""

import asyncio

import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import mappa, teams
from app.master import esegui_strumento


@pytest.fixture
def client():
    with TestClient(server.app) as c:
        yield c


def fight(client):
    codice = client.post("/api/demo", json={}).json()["codice"]
    stanza = server.locanda.trova(codice)
    stanza.master = "pieno"                 # Claude: the map goes by turns
    stanza.partecipanti = ["ilda", "pim"]
    stanza.iniziata = True
    stanza.nemici = [{"nome": "Lupo", "tipo": "bestia", "pf": 11, "pf_max": 11, "velocita": 12}]
    stanza.mappa = mappa.nuova("strada", "prova")
    stanza.mappa["griglia"] = ["." * mappa.LARGHEZZA] * mappa.ALTEZZA  # open field: costs are easy to count
    stanza.allinea_mappa()
    return stanza


def test_only_who_is_asked_moves(client):
    stanza = fight(client)
    stanza.new_turn(["ilda"])
    assert stanza.movement_left("ilda") == 6 and stanza.movement_left("pim") == 0
    x, y = stanza.mappa["pedine"]["pg:pim"].values()
    with pytest.raises(ValueError):
        stanza.move_character("pim", x + 1, y)
    vista = stanza.vista_mappa()
    assert vista["di_turno"] == ["pg:ilda"] and vista["rimasti"] == {"ilda": 6, "pim": 0}


def test_movement_is_spent_and_stops_after_the_action(client):
    stanza = fight(client)
    stanza.new_turn(["ilda", "pim"])
    x, y = stanza.mappa["pedine"]["pg:ilda"].values()
    stanza.move_character("ilda", x + 4, y)
    assert stanza.movement_left("ilda") == 2
    with pytest.raises(ValueError):
        stanza.move_character("ilda", x + 7, y)   # three more: only two left
    stanza.move_character("ilda", x + 6, y)
    assert stanza.movement_left("ilda") == 0
    # Pim writes the action: then Pim stays still until the next turn.
    stanza.hanno_scritto.append("pim")
    assert stanza.movement_left("pim") == 0
    stanza.new_turn(["pim"])
    assert stanza.movement_left("pim") == 6


def test_human_master_keeps_free_movement(client):
    stanza = fight(client)
    stanza.master = "umano"
    stanza.new_turn(["ilda"])
    assert stanza.movement_left("pim") == 6
    assert stanza.vista_mappa()["di_turno"] == []


def test_a_team_moves_all_its_members_in_its_turn(client):
    stanza = fight(client)
    stanza.play_mode = "teams"
    stanza.teams = teams.make(4)
    stanza.teams[0]["membri"] = ["ilda", "pim"]
    stanza.new_turn(["squadra:rossa"])
    assert stanza.movement_left("ilda") == 6 and stanza.movement_left("pim") == 6
    stanza.hanno_scritto.append("squadra:rossa")
    assert stanza.movement_left("pim") == 0


def test_an_enemy_moves_once_per_turn_at_its_speed(client):
    stanza = fight(client)

    async def notifica(_):
        pass

    async def go():
        await esegui_strumento(stanza, "muovi_nemico", {"nome": "Lupo", "verso": "ilda", "metri": 30}, notifica)
        with pytest.raises(ValueError):
            await esegui_strumento(stanza, "muovi_nemico", {"nome": "Lupo", "verso": "ilda", "metri": 9}, notifica)

    start = stanza.mappa["pedine"]["nemico:Lupo"]["x"]
    asyncio.run(go())
    # Twelve metres are eight squares, however far the master asked.
    assert start - stanza.mappa["pedine"]["nemico:Lupo"]["x"] <= 8
    stanza.new_turn()
    asyncio.run(esegui_strumento(stanza, "muovi_nemico", {"nome": "Lupo", "verso": "ilda", "metri": 9}, notifica))


def test_the_master_reads_distances_both_ways(client):
    stanza = fight(client)
    nomi = {"pg:ilda": "Ilda", "pg:pim": "Pim", "nemico:Lupo": "Lupo"}
    righe = mappa.descrivi(stanza.mappa, nomi)
    assert any(r.startswith("Sulla mappa, Lupo") for r in righe)
    assert any(r.startswith("Sulla mappa, Ilda") for r in righe)
