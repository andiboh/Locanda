"""Playing in teams: up to twenty people, at most four per team, one phone per team."""

import json
import random

import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import teams
from app.master import separa_turno, sistema
from tests.test_master import FintoClient, Master, blocco_testo, ricevi_fino_a, risposta, strumento


@pytest.fixture
def client():
    with TestClient(server.app) as c:
        yield c


def test_team_sizes_follow_the_rule_of_four():
    assert teams.sizes(13) == [4, 3, 3, 3]
    assert teams.sizes(20) == [4, 4, 4, 4, 4]
    assert teams.sizes(6) == [3, 3]
    assert teams.sizes(9) == [3, 3, 3]
    assert teams.sizes(15) == [4, 4, 4, 3]
    assert teams.sizes(3) == [3]
    for people in range(3, 21):
        found = teams.sizes(people)
        assert sum(found) == people and max(found) <= 4 and len(found) <= 5
        assert max(found) - min(found) <= 1
    with pytest.raises(ValueError):
        teams.sizes(21)
    with pytest.raises(ValueError):
        teams.sizes(2)


def test_members_and_captain():
    squadre = teams.make(7)
    rossa, blu = squadre
    for key in ("a", "b", "c", "d"):
        teams.add_member(squadre, rossa, key)
    with pytest.raises(ValueError):
        teams.add_member(squadre, rossa, "e")  # never more than four
    with pytest.raises(ValueError):
        teams.add_member(squadre, blu, "a")    # already in a team
    captain = teams.draw_captain(rossa, random.Random(1))
    assert captain in rossa["membri"] and rossa["pronta"]
    teams.remove_member(rossa, captain)
    assert rossa["capogruppo"] is None and not rossa["pronta"]
    # Changing the number keeps whoever had joined a team that still exists.
    again = teams.make(4, squadre)
    assert len(again) == 1 and len(again[0]["membri"]) == 3


def test_the_tocca_a_line_names_teams():
    nomi = {"Ilda": "ilda", "Pim": "pim", "Fosco": "fosco"}
    names = {"Squadra Rossa": "squadra:rossa", "Squadra Blu": "squadra:blu"}
    assert separa_turno("Testo.\nTocca a: Squadra Blu", nomi, names)[1:] == (["squadra:blu"], "all")
    assert separa_turno("Testo.\nTocca a: tutte le squadre", nomi, names)[1] == ["squadra:rossa", "squadra:blu"]
    _, attesi, mode = separa_turno("Testo.\nTocca a: la prima squadra che risponde", nomi, names)
    assert attesi == ["squadra:rossa", "squadra:blu"] and mode == "first"
    # One person by name: the master asks a single member directly.
    assert separa_turno("Testo.\nTocca a: Pim", nomi, names)[1] == ["pim"]


def make_teams(client, people=6) -> tuple[str, dict]:
    codice = client.post("/api/demo", json={}).json()["codice"]
    stanza = server.locanda.trova(codice)
    stanza.prologue_done = True
    return codice, stanza


def test_teams_from_the_tv_to_the_start(client):
    codice, stanza = make_teams(client)
    with client.websocket_connect(f"/ws/{codice}") as tv:
        tv.receive_json()
        tv.send_json({"tipo": "modo_gioco", "modo": "teams"})
        stato = ricevi_fino_a(tv, lambda m: m["tipo"] == "stato" and m["stato"]["play_mode"] == "teams")["stato"]
        assert stato["answer_seconds"] == teams.DEFAULT_ANSWER_SECONDS
        tv.send_json({"tipo": "persone", "numero": 5})
        stato = ricevi_fino_a(tv, lambda m: m["tipo"] == "stato" and m["stato"]["teams"])["stato"]
        assert [t["posti"] for t in stato["teams"]] == [3, 2]

        with client.websocket_connect(f"/ws/{codice}?squadra=rossa") as rossa, \
             client.websocket_connect(f"/ws/{codice}?squadra=blu") as blu:
            rossa.receive_json()
            blu.receive_json()
            rossa.send_json({"tipo": "aggiungi_membro", "personaggio": "ilda", "giocatore": "Zia Carla"})
            rossa.send_json({"tipo": "aggiungi_membro", "personaggio": "cedro", "giocatore": "Lucia",
                             "piccolo": True})
            blu.send_json({"tipo": "aggiungi_membro", "personaggio": "ilda", "giocatore": "Ruba"})
            errore = ricevi_fino_a(blu, lambda m: m["tipo"] == "errore")
            assert "già in una squadra" in errore["testo"]
            blu.send_json({"tipo": "aggiungi_membro", "personaggio": "pim", "giocatore": "Davide"})
            rossa.send_json({"tipo": "squadra_pronta"})
            stato = ricevi_fino_a(tv, lambda m: m["tipo"] == "stato" and m["stato"]["teams"][0]["pronta"])["stato"]
            assert stato["teams"][0]["capogruppo"] in ("ilda", "cedro")
            assert stato["iniziata"] is False  # the blue team is not ready yet
            blu.send_json({"tipo": "squadra_pronta"})
            stato = ricevi_fino_a(tv, lambda m: m["tipo"] == "stato" and m["stato"]["iniziata"])["stato"]
            assert sorted(stato["al_tavolo"]) == ["cedro", "ilda", "pim"]
    assert stanza.personaggi["cedro"]["piccolo"] is True
    assert stanza.personaggi["ilda"]["giocatore"] == "Zia Carla"


def team_room(client, con_master=None):
    codice, stanza = make_teams(client)
    stanza.play_mode = "teams"
    stanza.people = 5
    stanza.teams = teams.make(5)
    stanza.teams[0]["membri"] = ["ilda", "cedro"]
    stanza.teams[1]["membri"] = ["pim"]
    for t in stanza.teams:
        teams.draw_captain(t, random.Random(0))
    stanza.personaggi["cedro"]["giocatore"] = "Lucia"
    stanza.personaggi["cedro"]["piccolo"] = True
    stanza.partecipanti = ["ilda", "cedro", "pim"]
    return codice, stanza


def start(client, codice):
    """The TV starts the game: the master opens the story (the first scripted answer)."""
    with client.websocket_connect(f"/ws/{codice}") as tv:
        tv.receive_json()
        tv.send_json({"tipo": "inizia_ora"})
        ricevi_fino_a(tv, lambda m: m["tipo"] == "stato" and m["stato"]["iniziata"])


def test_the_master_knows_teams_and_children(client):
    codice, stanza = team_room(client)
    stanza.iniziata = True
    testo = sistema(stanza)
    assert "# Si gioca a squadre" in testo
    assert "Squadra Rossa: Ilda; Lucia con Cedro, che è piccolo o piccola." in testo
    assert "# Bambini al tavolo" in testo and "Lucia con Cedro" in testo


def test_a_team_answers_through_its_phone(client, monkeypatch):
    finto = FintoClient([
        risposta("end_turn", blocco_testo("Il ponte trema.\nTocca a: tutte le squadre")),
        risposta("end_turn", blocco_testo("Il ponte regge. Cosa fate?")),
    ])
    monkeypatch.setattr(server, "master", Master(finto))
    codice, stanza = team_room(client)
    with client.websocket_connect(f"/ws/{codice}?squadra=rossa") as rossa, \
         client.websocket_connect(f"/ws/{codice}?squadra=blu") as blu:
        rossa.receive_json()
        blu.receive_json()
        start(client, codice)
        stato = ricevi_fino_a(rossa, lambda m: m["tipo"] == "stato" and m["stato"]["attesi"])["stato"]
        assert stato["attesi"] == ["squadra:rossa", "squadra:blu"]
        rossa.send_json({"tipo": "azione", "testo": "Teniamo le corde", "chi": "cedro"})
        voce = ricevi_fino_a(blu, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "azione")["voce"]
        assert voce == {"tipo": "azione", "autore": "Cedro", "testo": "Teniamo le corde", "squadra": "Squadra Rossa"}
        # The same team cannot answer twice.
        rossa.send_json({"tipo": "azione", "testo": "Ancora noi"})
        blu.send_json({"tipo": "azione", "testo": "Corriamo avanti"})
        ricevi_fino_a(blu, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")
    secondo = finto.richieste[1]["messages"][-1]["content"]
    assert "Squadra Rossa, parla Cedro: Teniamo le corde" in secondo
    assert "Ancora noi" not in secondo
    assert "Squadra Blu, parla Pim: Corriamo avanti" in secondo


def test_when_time_is_up_the_master_goes_on(client, monkeypatch):
    finto = FintoClient([
        risposta("end_turn", blocco_testo("Il drago vi guarda.\nTocca a: Squadra Blu")),
        risposta("end_turn", blocco_testo("Il drago sbadiglia.")),
    ])
    monkeypatch.setattr(server, "master", Master(finto))
    codice, stanza = team_room(client)
    stanza.answer_seconds = 0.2
    with client.websocket_connect(f"/ws/{codice}") as tv:
        tv.receive_json()
        tv.send_json({"tipo": "inizia_ora"})
        con_tempo = ricevi_fino_a(tv, lambda m: m["tipo"] == "stato" and m["stato"]["countdown"] is not None)
        assert con_tempo["stato"]["attesi"] == ["squadra:blu"]
        scaduto = ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "sistema")
        assert "Squadra Blu" in scaduto["voce"]["testo"]
        ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master"
                      and m["voce"]["testo"] == "Il drago sbadiglia.")
    assert "[Tempo scaduto] Non hanno risposto in tempo: Squadra Blu." in finto.richieste[1]["messages"][-1]["content"]


def test_a_roll_nobody_makes_is_rolled_by_the_locanda(client, monkeypatch):
    finto = FintoClient([
        risposta("tool_use", strumento("t1", "chiedi_tiro", {"personaggio": "pim", "facce": 20, "numero": 1,
                                                             "modificatore": 2, "motivo": "Furtività", "cd": 10})),
        risposta("end_turn", blocco_testo("Pim sparisce nell'ombra.")),
    ])
    monkeypatch.setattr(server, "master", Master(finto))
    codice, stanza = team_room(client)
    stanza.answer_seconds = 0.2
    with client.websocket_connect(f"/ws/{codice}?squadra=blu") as blu:
        blu.receive_json()
        start(client, codice)
        tiro = ricevi_fino_a(blu, lambda m: m["tipo"] == "stato" and m["stato"]["tiro_atteso"])["stato"]
        assert tiro["countdown"] is not None
        dado = ricevi_fino_a(blu, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "dado")["voce"]
        assert dado["automatico"] is True and dado["autore"] == "Pim"
        ricevi_fino_a(blu, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")
    esito = json.loads(finto.richieste[1]["messages"][-1]["content"][0]["content"])
    assert esito["totale"] == dado["risultato"]["totale"]


def test_the_team_phone_rolls_for_the_member_asked(client, monkeypatch):
    finto = FintoClient([
        risposta("tool_use", strumento("t1", "chiedi_tiro", {"personaggio": "cedro", "facce": 20, "numero": 1,
                                                             "modificatore": 0, "motivo": "Intrattenere", "cd": 8})),
        risposta("end_turn", blocco_testo("Tutti applaudono.")),
    ])
    monkeypatch.setattr(server, "master", Master(finto))
    codice, stanza = team_room(client)
    with client.websocket_connect(f"/ws/{codice}?squadra=rossa") as rossa, \
         client.websocket_connect(f"/ws/{codice}?squadra=blu") as blu:
        rossa.receive_json()
        blu.receive_json()
        start(client, codice)
        ricevi_fino_a(rossa, lambda m: m["tipo"] == "stato" and m["stato"]["tiro_atteso"])
        blu.send_json({"tipo": "dado"})       # not their member: ignored
        rossa.send_json({"tipo": "dado"})
        dado = ricevi_fino_a(rossa, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "dado")["voce"]
        assert dado["autore"] == "Cedro" and "automatico" not in dado
        ricevi_fino_a(rossa, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")


def test_unknown_team_is_refused(client):
    codice, _ = make_teams(client)
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect) as errore:
        with client.websocket_connect(f"/ws/{codice}?squadra=arancione") as ws:
            ws.receive_json()
    assert errore.value.code == 4400


def test_a_phone_in_the_gallery_is_not_a_tv(client):
    codice, stanza = make_teams(client)
    with client.websocket_connect(f"/ws/{codice}?spettatore=1") as phone:
        phone.receive_json()
        phone.send_json({"tipo": "modo_gioco", "modo": "teams"})  # only the TV can
        assert not stanza.tv_screens
    assert stanza.play_mode == "single"


def test_the_draw_keeps_groups_together_and_teams_even():
    rng = random.Random(7)
    gruppi = [["Andrea"], ["Lucia", "Marco", "Sofia"], ["Piero"], ["Anna", "Giulia"],
              ["Luca"], ["Davide"], ["Miryam"], ["Elena", "Bruno"], ["Rita"]]
    drawn = teams.draw(gruppi, rng)
    assert sorted(len(t["persone"]) for t in drawn) == [3, 3, 3, 4]
    for gruppo in gruppi:
        assert any(set(gruppo) <= set(t["persone"]) for t in drawn)
    assert all(t["posti"] == len(t["persone"]) and not t["membri"] for t in drawn)


def test_the_draw_opens_one_more_team_when_groups_do_not_fit():
    gruppi = [["A", "B", "C"], ["D", "E", "F"], ["G", "H", "I"], ["L", "M", "N"], ["O", "P", "Q"]]
    drawn = teams.draw(gruppi, random.Random(1))
    assert len(drawn) == 5 and all(len(t["persone"]) == 3 for t in drawn)


def test_the_draw_refuses_bad_lists():
    with pytest.raises(ValueError):
        teams.draw([["A", "B", "C", "D", "E"]])
    with pytest.raises(ValueError):
        teams.draw([["A"], ["B"]])
    with pytest.raises(ValueError):
        teams.draw([["Anna"], ["anna"], ["Bruno"]])


def test_the_tv_draws_the_teams(client):
    codice = client.post("/api/demo", json={}).json()["codice"]
    with client.websocket_connect(f"/ws/{codice}") as tv:
        tv.receive_json()
        tv.send_json({"tipo": "modo_gioco", "modo": "teams"})
        tv.send_json({"tipo": "sorteggio", "gruppi": [["Andrea"], ["Lucia", "Sofia"], ["Piero"], ["Rita"], ["Luca"]]})
        stato = ricevi_fino_a(tv, lambda m: m["tipo"] == "stato" and m["stato"]["lineup"])["stato"]
        assert stato["people"] == 6 and len(stato["teams"]) == 2
        tv.send_json({"tipo": "sorteggio", "gruppi": [["Andrea"]]})
        assert "da tre a venti" in ricevi_fino_a(tv, lambda m: m["tipo"] == "errore")["testo"]
    stanza = server.locanda.trova(codice)
    assert stanza.lineup[1] == ["Lucia", "Sofia"]
