"""Experience, levels, slots, rests and treasure: the sums, and how they reach master and phone."""

import asyncio
import json
import random

import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import growth, rulebook
from app.creazione import CLASSI, catalogo, scheda_di_base
from app.master import esegui_strumento, stato_per_il_master, strumenti
from tests.aiuti import partita_iniziata


def ranger(**more) -> dict:
    """A sheet as they were before levels: the class is only in the sentence."""
    return {"nome": "Franco", "descrizione": "Alto elfo, ranger di primo livello", "pf": 12, "pf_max": 12, "ca": 14,
            "iniziativa": 3, "oro": 10, "caratteristiche": {"FOR": 12, "DES": 17, "COS": 14, "INT": 10, "SAG": 15, "CAR": 8},
            "tiri_salvezza": {"Forza": 3, "Destrezza": 5}, "abilita": {"Percezione": 4, "Furtività": 5},
            "attacchi": [{"nome": "Arco lungo", "colpire": 5, "danni": "1d8+3 perforanti"},
                         {"nome": "Frusta di spine", "colpire": 4, "danni": "1d6 perforanti"}],
            "magie": [{"nome": "Frusta di spine", "descrizione": "Trucchetto. Una frusta di rovi."}],
            "capacita": [], "inventario": ["Arco lungo", "Armatura di cuoio"], **more}


def grow(p: dict, to: int, prefer=("DES", "SAG", "COS", "FOR", "INT", "CAR")) -> None:
    while growth.level_of(p) < to:
        p["pe"] = growth.next_level_at(p)
        offer = growth.options(p)
        score = next(k for k in prefer if p["caratteristiche"][k] <= 18)
        growth.level_up(p, {
            "punteggi": {score: 2} if offer["punteggi"] else {},
            **{f: [s["nome"] for s in offer[f]["scelte"][:offer[f]["quanti"]]] for f in ("trucchetti", "incantesimi")}})


def test_an_old_sheet_is_understood():
    p = ranger()
    assert (growth.class_of(p), growth.level_of(p), growth.xp_of(p)) == ("ranger", 1, 0)
    assert growth.level_of(ranger(descrizione="Maga di livello 5")) == 5
    assert growth.level_of(ranger(descrizione="Nano, chierico")) == 1
    assert growth.class_of(ranger(descrizione="Una locandiera")) is None


def test_experience_makes_ready_once():
    p = ranger()
    assert growth.give(p, 299) is False
    assert growth.give(p, 1) is True
    assert growth.give(p, 50) is False  # already told
    assert growth.view(p)["pronto"] and growth.view(p)["pe"] == 350


def test_a_level_moves_only_what_changes():
    p = ranger()
    grow(p, 2)
    assert p["descrizione"] == "Alto elfo, ranger di secondo livello"
    assert p["pf_max"] == p["pf"] == 12 + 6 + 2
    assert p["attacchi"][0]["colpire"] == 5
    grow(p, 4)  # the scores: Dexterity from 17 to 19
    assert p["caratteristiche"]["DES"] == 19
    assert p["attacchi"][0] == {"nome": "Arco lungo", "colpire": 6, "danni": "1d8+4 perforanti"}
    assert p["attacchi"][1] == {"nome": "Frusta di spine", "colpire": 4, "danni": "1d6 perforanti"}  # uses Wisdom
    assert (p["ca"], p["iniziativa"], p["abilita"]["Furtività"], p["tiri_salvezza"]["Destrezza"]) == (15, 4, 6, 6)
    grow(p, 5)  # proficiency +3, cantrips roll two dice
    assert p["attacchi"][0]["colpire"] == 7
    assert p["attacchi"][1] == {"nome": "Frusta di spine", "colpire": 5, "danni": "2d6 perforanti"}


def test_a_gift_of_the_master_survives_the_level():
    p = ranger()
    p["attacchi"][0].update(colpire=6, danni="1d8+4 perforanti")  # a bow +1
    grow(p, 4)
    assert p["attacchi"][0]["colpire"] == 7 and p["attacchi"][0]["danni"] == "1d8+5 perforanti"


def test_wrong_choices_are_refused_and_nothing_changes():
    p = ranger()
    with pytest.raises(ValueError, match="abbastanza esperienza"):
        growth.options(p)
    grow(p, 3)
    p["pe"] = 2700
    before = json.dumps(p)
    for scores in ({}, {"DES": 3}, {"DES": 1}, {"DES": 1, "SAG": 1, "FOR": 1}, {"DES": 2, "SAG": -1}, {"XXX": 2}):
        with pytest.raises(ValueError):
            growth.level_up(p, {"punteggi": scores, "incantesimi": []})
    with pytest.raises(ValueError, match="incantesim"):
        growth.level_up(p, {"punteggi": {"DES": 2}, "incantesimi": ["Desiderio"] * 3})
    assert json.dumps(p) == before


@pytest.mark.parametrize("class_key", list(CLASSI))
def test_every_class_reaches_level_twenty(class_key):
    book = catalogo()
    first = lambda field: next(iter(book[field])) if isinstance(book[field], dict) else book[field][0]["id"]  # noqa: E731
    p = scheda_di_base({"nome": "Prova", "specie": first("specie"), "classe": class_key, "origine": first("origini")})
    grow(p, 20)
    assert growth.level_of(p) == 20 and not growth.ready(p)
    assert max(p["caratteristiche"].values()) <= 20
    names = [m["nome"] for m in p.get("magie", [])]
    assert len(names) == len(set(names))
    assert all("+-" not in a["danni"] and "--" not in a["danni"] for a in p.get("attacchi", []))


def test_slots_end_and_come_back_with_a_long_rest():
    p = ranger(descrizione="Maga di primo livello", pf=3)
    growth.use_slot(p, 1)
    growth.use_slot(p, 1)
    with pytest.raises(ValueError, match="ha finito"):
        growth.use_slot(p, 1)
    with pytest.raises(ValueError, match="non ha slot di livello 3"):
        growth.use_slot(p, 3)
    growth.use_slot(p, 1, give_back=True)
    assert growth.slots(p) == {"1": {"totali": 2, "usati": 1}}
    growth.rest(p, long=False, rng=random.Random(1))
    assert p["pf"] > 3 and p["dadi_vita_usati"] == 1 and growth.slots(p)["1"]["usati"] == 1
    growth.rest(p, long=True)
    assert p["pf"] == p["pf_max"] and growth.slots(p)["1"]["usati"] == 0 and "dadi_vita_usati" not in p


def test_a_too_strong_item_is_stopped():
    growth.check_item("Corda di canapa", 1)
    growth.check_item("Spada di Miryam", 1)
    legendary = next(c["card"]["title"] for c in rulebook.search("vorpal", "oggetto_magico", 1))
    with pytest.raises(ValueError, match="leggendario"):
        growth.check_item(legendary, 1)


# The master and the phone -------------------------------------------------

@pytest.fixture
def table():
    client = TestClient(server.app)
    code = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    room = server.locanda.trova(code)
    room.personaggi = {"franco": ranger(), "luna": ranger(nome="Luna", descrizione="Umana, maga di primo livello")}
    partita_iniziata(code, "franco", "luna")
    return client, code, room


def call(room, name, data):
    sent = []

    async def notify(message):
        sent.append(message)

    async def run():
        return await esegui_strumento(room, name, data, notify)
    answer = asyncio.run(run())
    return (json.loads(answer) if answer.startswith("{") else answer), sent


def test_the_enemies_take_their_numbers_from_the_manual(table):
    _, _, room = table
    answer, _ = call(room, "aggiungi_nemici", {"nemici": [
        {"nome": "Lupo del molo", "tipo": "bestia", "scheda": "Lupo", "pf": 0, "velocita": 0, "sfida": "0"},
        {"nome": "Ombra", "tipo": "non_morto", "scheda": "", "pf": 9, "velocita": 9, "sfida": "1/2"},
        {"nome": "Coso", "tipo": "bestia", "scheda": "Cosissimo", "pf": 4, "velocita": 9, "sfida": "0"}]})
    wolf, shade, _ = room.nemici
    assert (wolf["pf"], wolf["ca"], wolf["velocita"], wolf["pe"]) == (11, 12, 12, 50)
    assert (shade["pf"], shade["pe"]) == (9, 100)
    assert "Morso" in answer["schede"]["Lupo"] and answer["schede_non_trovate"] == ["Cosissimo"]
    wolf["pf"] = 0
    answer, sent = call(room, "togli_nemici", {"superati": False})  # they ran: only the wolf counts
    assert answer["esperienza"] == {"Franco": 25, "Luna": 25}
    assert any(m["tipo"] == "voce" and "25 punti esperienza" in m["voce"]["testo"] for m in sent)


def test_old_calls_without_the_new_fields_still_work(table):
    _, _, room = table
    call(room, "aggiungi_nemici", {"nemici": [{"nome": "Ratto", "tipo": "bestia", "pf": 7}]})
    answer, sent = call(room, "togli_nemici", {})
    assert answer["esperienza"] == {} and not [m for m in sent if m["tipo"] == "voce"]


def test_treasure_and_bag(table):
    _, _, room = table
    answer, _ = call(room, "bottino", {"monete": "piccolo", "oggetti": [{"personaggio": "luna", "nome": "Lente"}]})
    assert room.personaggi["franco"]["oro"] + room.personaggi["luna"]["oro"] == 20 + answer["monete_trovate"]
    assert "Lente" in room.personaggi["luna"]["inventario"]
    call(room, "modifica_inventario", {"personaggio": "luna", "oro": -5, "aggiungi": ["Pane"], "togli": ["lente"]})
    assert "Lente" not in room.personaggi["luna"]["inventario"] and "Pane" in room.personaggi["luna"]["inventario"]
    gold = room.personaggi["luna"]["oro"]
    for bad in ({"oro": -9999, "togli": []}, {"oro": 0, "togli": ["Drago"]}):
        with pytest.raises(ValueError):
            call(room, "modifica_inventario", {"personaggio": "luna", "aggiungi": [], **bad})
    assert room.personaggi["luna"]["oro"] == gold


def test_no_rest_with_enemies_around(table):
    _, _, room = table
    room.nemici = [{"nome": "Lupo", "tipo": "bestia", "pf": 5, "pf_max": 5, "velocita": 12}]
    with pytest.raises(ValueError, match="non si riposa"):
        call(room, "riposo", {"tipo": "lungo"})


def test_the_master_has_the_tools_and_reads_the_sheets(table):
    _, _, room = table
    names = {t["name"] for t in strumenti(room)}
    assert {"consulta_manuale", "premia", "usa_slot", "riposo", "bottino", "modifica_inventario"} <= names
    for tool in strumenti(room):  # strict tools want every property required
        schema = tool["input_schema"]
        assert set(schema["required"]) == set(schema["properties"]), tool["name"]
    text, _ = call(room, "consulta_manuale", {"cerca": "afferrato", "tipo": "regola"})
    assert "Afferrato" in text
    assert "slot incantesimo rimasti: 2 su 2 di livello 1" in stato_per_il_master(room)


def test_the_player_grows_from_the_phone(table):
    client, code, room = table
    url = f"/api/stanze/{code}/livello/franco"
    assert client.get(url).status_code == 409  # not enough experience
    call(room, "premia", {"traguardo": "grande", "motivo": "avete trovato la campana"})
    assert room.personaggi["franco"]["pe"] == 60
    room.personaggi["franco"]["pe"] = 300
    with client.websocket_connect(f"/ws/{code}?personaggio=franco") as phone:
        state = phone.receive_json()
        while state["tipo"] != "stato":
            state = phone.receive_json()
        assert state["stato"]["crescita"]["franco"]["pronto"] is True
        offer = client.get(url).json()
        spells = [s["nome"] for s in offer["incantesimi"]["scelte"]][:offer["incantesimi"]["quanti"]]
        assert client.post(url, json={"incantesimi": spells[:-1]}).status_code == 400
        room.nemici = [{"nome": "Lupo", "tipo": "bestia", "pf": 5, "pf_max": 5, "velocita": 12}]
        assert client.post(url, json={"incantesimi": spells}).status_code == 409  # not in a fight
        room.nemici = []
        assert client.post(url, json={"incantesimi": spells}).status_code == 200
        assert client.post(url, json={"incantesimi": spells}).status_code == 400  # once
    assert room.personaggi["franco"]["livello"] == 2
    assert any(n.startswith("[Crescita] Franco ora è di livello 2") for n in room.novita)
    assert client.get(f"/api/stanze/{code}/livello/nessuno").status_code == 404
