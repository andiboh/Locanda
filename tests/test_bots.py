"""Tests of the bot players: the table, who answers, and a whole test with a fake Claude."""

import json
import random
import time

import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import bots, campagne
from app import teams as squadre
from app.master import Master
from app.stanze import Stanza
from tests.test_master import FintoClient, blocco_testo, risposta


@pytest.fixture(autouse=True)
def bots_in_a_hurry(monkeypatch):
    monkeypatch.setattr(bots, "PAUSE_S", 0.0)
    monkeypatch.setattr(bots, "ROLL_S", 0.05)


def copy_of_demo() -> Stanza:
    id_prova, _ = campagne.crea_prova("demo:demo")
    return Stanza.da_campagna("BOTS", id_prova)


def test_the_copy_is_not_a_campaign_and_leaves_the_original_alone():
    id_campagna = campagne.crea("Natale di prova", "guado-delle-lucciole")
    original = campagne.leggi_testo(id_campagna, "campagna.md")
    id_prova, name = campagne.crea_prova(f"campagna:{id_campagna}")
    assert name == "Natale di prova"
    assert id_prova != id_campagna
    # The copy does not appear among the campaigns, the original does.
    assert [c["id"] for c in campagne.elenca()] == [id_campagna]
    assert campagne.leggi_testo(id_prova, "campagna.md") == original
    # A new test of the same adventure replaces the copy.
    campagne.scrivi_salvataggio(id_prova, {"nome": "vecchia", "sessione": 7})
    assert campagne.crea_prova(f"campagna:{id_campagna}")[0] == id_prova
    assert campagne.leggi_salvataggio(id_prova)["sessione"] == 1
    with pytest.raises(ValueError):
        campagne.crea_prova("campagna:../fuori")


def test_fifteen_people_in_teams_with_two_children():
    stanza = copy_of_demo()
    bots.seat(stanza, "teams", 15, 2, random.Random(1))
    # The demo has five characters: the other ten are made on the spot.
    assert len(stanza.personaggi) == 15
    assert sum(1 for p in stanza.personaggi.values() if p.get("bot")) == 10
    assert [t["posti"] for t in stanza.teams] == squadre.sizes(15) == [4, 4, 4, 3]
    assert all(len(t["membri"]) == t["posti"] and t["capogruppo"] in t["membri"] for t in stanza.teams)
    assert len(stanza.partecipanti) == 15
    small = [k for k, p in stanza.personaggi.items() if p["piccolo"]]
    assert len(small) == 2
    # One child per team, as a family sits.
    assert squadre.team_of(stanza.teams, small[0]) is not squadre.team_of(stanza.teams, small[1])
    assert stanza.personaggi["ilda"]["giocatore"] == "Bot 1"


def test_alone_with_a_phone_each():
    stanza = copy_of_demo()
    bots.seat(stanza, "single", 3, 0)
    assert stanza.partecipanti == ["ilda", "fosco", "pim"]
    assert stanza.giocatori_attesi == 3 and stanza.teams == []


def test_who_answers_now():
    stanza = copy_of_demo()
    bots.seat(stanza, "teams", 6, 0, random.Random(2))
    rossa, blu = stanza.teams
    # The master waits for all the teams: each captain speaks for the team.
    stanza.attesi = ["squadra:rossa", "squadra:blu"]
    assert bots.who_answers(stanza) == [("squadra:rossa", rossa["capogruppo"]), ("squadra:blu", blu["capogruppo"])]
    # One of them has already answered.
    stanza.hanno_scritto = ["squadra:rossa"]
    assert bots.who_answers(stanza) == [("squadra:blu", blu["capogruppo"])]
    # The master asks one person directly: that person speaks.
    stanza.attesi, stanza.hanno_scritto = [blu["membri"][0]], []
    assert bots.who_answers(stanza) == [(blu["membri"][0], blu["membri"][0])]
    # The first answer is enough: only one answers.
    stanza.attesi, stanza.turn_mode = ["squadra:rossa", "squadra:blu"], "first"
    assert len(bots.who_answers(stanza, random.Random(3))) == 1
    # Nobody in particular: one team answers.
    stanza.attesi = []
    assert bots.who_answers(stanza, random.Random(3))[0][0] in ("squadra:rossa", "squadra:blu")


def test_missing_actions_get_the_fallback():
    answers = [("ilda", "ilda"), ("pim", "pim")]
    written = bots.actions({"azioni": [{"chi": "ilda", "testo": "Apro la porta"},
                                       {"chi": "intruso", "testo": "Non conto"}]}, answers)
    assert written == {"ilda": "Apro la porta", "pim": bots.FALLBACK}
    assert bots.actions("non e' un dizionario", answers)["ilda"] == bots.FALLBACK


def test_the_choices_are_checked():
    bots.check("teams", 20, 2, 10)
    for wrong in [("teams", 2, 0, 10), ("single", 6, 0, 10), ("altro", 3, 0, 10), ("teams", 6, 0, 7),
                  ("single", 2, 3, 10)]:
        with pytest.raises(ValueError):
            bots.check(*wrong)


def wait_for(condition, seconds=5.0):
    end = time.time() + seconds
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.02)
    return False


def test_a_whole_test_with_the_bots(monkeypatch):
    monkeypatch.setattr(bots, "TURN_CHOICES", (2,))
    bot_answer = json.dumps({"azioni": [{"chi": "ilda", "testo": "Busso alla porta della torre"},
                                        {"chi": "fosco", "testo": "Copro Ilda con l'arco"}]})
    fake = FintoClient([
        risposta("end_turn", blocco_testo("Benvenuti a Valfonda.\n\nTocca a: tutti")),   # master, turn one
        risposta("end_turn", blocco_testo(bot_answer)),                                 # the bots
        risposta("end_turn", blocco_testo("La porta si apre.\n\nTocca a: Ilda")),        # master, turn two
    ])
    monkeypatch.setattr(server, "master", Master(fake))
    with TestClient(server.app) as client:
        assert client.get("/api/prove").json()["master_disponibile"] is True
        codice = client.post("/api/prove", json={"sorgente": "demo:demo", "modo": "single", "persone": 2,
                                                 "turni": 2, "stile": "essenziale"}).json()["codice"]
        stanza = server.locanda.trova(codice)
        # The style chosen for the test is the one the master reads in every turn.
        assert stanza.story_style == "essenziale"
        assert wait_for(lambda: stanza.bots and not stanza.bots["attivi"])
        # The bots wrote as the phones would: their actions are in the diary.
        actions = [v["testo"] for v in stanza.diario if v["tipo"] == "azione"]
        assert actions == ["Busso alla porta della torre", "Copro Ilda con l'arco"]
        # The bill: two master turns, the bots apart, in the history.
        row = client.get("/api/prove").json()["storico"][0]
        assert row["turni"] == 2 and row["fine"] == "turni finiti" and row["persone"] == 2
        assert row["stile"] == "essenziale"
        assert row["dollari_master"] > 0 and row["dollari_bot"] > 0
        assert row["dollari_master"] == round(stanza.costi["dollari"], 4)
        assert "Prova finita" in stanza.diario[-1]["testo"]
        # The bot model got the right list of who must answer.
        bot_call = fake.richieste[1]
        assert bot_call["output_config"]["format"]["schema"]["properties"]["azioni"]["items"]["properties"]["chi"]["enum"] == ["ilda", "fosco"]


def test_the_tv_stops_the_bots(monkeypatch):
    # The master asks a question, and while the bots think the TV stops it all.
    monkeypatch.setattr(bots, "PAUSE_S", 30.0)
    fake = FintoClient([risposta("end_turn", blocco_testo("Chi siete?\n\nTocca a: tutti"))])
    monkeypatch.setattr(server, "master", Master(fake))
    with TestClient(server.app) as client:
        codice = client.post("/api/prove", json={"sorgente": "ambientazione:guado-delle-lucciole",
                                                 "modo": "teams", "persone": 6, "bambini": 1}).json()["codice"]
        stanza = server.locanda.trova(codice)
        assert wait_for(lambda: stanza.bots["turni"] == 1)
        with client.websocket_connect(f"/ws/{codice}") as tv:
            assert tv.receive_json()["stato"]["bots"]["persone"] == 6
            tv.send_json({"tipo": "ferma_bot"})
            assert wait_for(lambda: not stanza.bots["attivi"])
        assert campagne.storico_prove()[0]["fine"] == "fermata dalla TV"


def test_without_claude_no_bots():
    with TestClient(server.app) as client:
        r = client.post("/api/prove", json={"sorgente": "demo:demo"})
        assert r.status_code == 503


def test_the_locanda_rolls_for_the_bots(monkeypatch):
    from tests.test_master import strumento
    monkeypatch.setattr(bots, "TURN_CHOICES", (1,))
    fake = FintoClient([
        risposta("tool_use", blocco_testo("Il ponte scricchiola."),
                 strumento("t1", "chiedi_tiro", {"personaggio": "ilda", "facce": 20, "numero": 1, "modificatore": 2,
                                                 "motivo": "Acrobazia", "cd": 10})),
        risposta("end_turn", blocco_testo("Ilda passa.\n\nTocca a: tutti")),
    ])
    monkeypatch.setattr(server, "master", Master(fake))
    with TestClient(server.app) as client:
        codice = client.post("/api/prove", json={"sorgente": "demo:demo", "modo": "single", "persone": 1,
                                                 "turni": 1, "master": "economico"}).json()["codice"]
        stanza = server.locanda.trova(codice)
        assert wait_for(lambda: not stanza.bots["attivi"])
        roll = next(v for v in stanza.diario if v["tipo"] == "dado")
        assert roll["bot"] is True and "automatico" not in roll
        assert campagne.storico_prove()[0]["master"] == "economico"


def test_a_test_from_the_page_of_an_event(monkeypatch):
    fake = FintoClient([risposta("end_turn", blocco_testo("Benvenuti.\n\nTocca a: tutti"))])
    monkeypatch.setattr(bots, "PAUSE_S", 30.0)
    monkeypatch.setattr(server, "master", Master(fake))
    with TestClient(server.app) as client:
        # The event's campaign does not exist yet: it is made, then copied for the bots.
        r = client.post("/api/prove", json={"sorgente": "evento:natale-alla-locanda", "persone": 4})
        assert r.status_code == 200
        assert campagne.cartella("natale-alla-locanda").exists()
        assert server.locanda.trova(r.json()["codice"]).nome_campagna == "Prova con i bot: Natale alla Locanda"
