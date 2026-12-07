"""The battle cards of the phone: ranges from the 2024 rules, in plain words."""

import json

from app import ranges
from app.campagne import CARTELLA_DEMO


def demo(name):
    data = json.loads((CARTELLA_DEMO / "personaggi.json").read_text(encoding="utf-8"))
    people = data if isinstance(data, list) else list(data.values())
    return next(p for p in people if p["nome"] == name)


def card(actions, name):
    return next(a for a in actions if a["nome"].startswith(name))


def test_weapons_have_their_2024_ranges():
    pim = ranges.actions_for(demo("Pim"))
    bow = card(pim, "Arco corto")
    assert (bow["tipo"], bow["portata"], bow["gittata"], bow["lunga"]) == ("distanza", 0, 24, 96)
    sword = card(pim, "Spada corta")
    assert sword["portata"] == 1.5 and sword["gittata"] == 0
    javelin = card(ranges.actions_for(demo("Ilda")), "Giavellotto")
    assert javelin["portata"] == 1.5 and javelin["gittata"] == 9 and javelin["lunga"] == 36


def test_the_longer_name_wins():
    assert ranges.find(ranges.WEAPONS, "Arco lungo +1")[0] == "arco lungo"
    fire = ranges.from_attack({"nome": "Dardo di fuoco", "colpire": 5, "danni": "1d10 fuoco"})
    assert fire["tipo"] == "magia" and fire["gittata"] == 36
    dart = ranges.from_attack({"nome": "Dardo", "colpire": 4, "danni": "1d4+2 perforanti"})
    assert dart["tipo"] == "distanza" and dart["gittata"] == 6


def test_spells_say_who_they_are_for():
    serena = ranges.actions_for(demo("Serena"))
    assert card(serena, "Cura ferite")["bersaglio"] == "compagno"
    assert card(serena, "Parola guaritrice")["gittata"] == 18
    fosco = ranges.actions_for(demo("Fosco"))
    assert card(fosco, "Sonno")["bersaglio"] == "area"
    assert card(fosco, "Luce")["bersaglio"] == "utile"
    assert not any(a["nome"].startswith("Spazi") for a in fosco)
    # Raggio di gelo is both an attack and a spell on the sheet: one card only.
    assert sum(a["nome"] == "Raggio di gelo" for a in fosco) == 1


def test_plain_words_instead_of_numbers():
    axe = card(ranges.actions_for(demo("Ilda")), "Ascia")
    assert "devi essere accanto" in axe["spiega"] and "Danni: da 4 a 11." in axe["spiega"]
    assert "Mira molto buona (+5)" in axe["spiega"]
    assert ranges.damage_range("1d6-1 contundenti") == (1, 5)
    missile = card(ranges.actions_for(demo("Fosco")), "Dardo incantato")
    assert "Non sbaglia mai." in missile["spiega"]


def test_an_unknown_action_is_shown_without_a_colour():
    a = ranges.from_attack({"nome": "Colpo di coda", "colpire": 3, "danni": "1d6"})
    assert a["noto"] is False and "devi essere accanto" in a["spiega"]
    b = ranges.from_spell({"nome": "Incantesimo inventato", "descrizione": "Fa qualcosa."})
    assert b["noto"] is False


def test_the_map_view_carries_the_cards(client=None):
    from fastapi.testclient import TestClient
    import app.main as server
    from tests.test_map_turns import fight
    with TestClient(server.app) as c:
        stanza = fight(c)
        cards = stanza.vista_mappa()["azioni"]
        assert set(cards) == {"ilda", "pim"} and cards["pim"][1]["gittata"] == 24
