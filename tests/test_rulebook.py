"""The manual: every card is there, and the master finds the right one."""

import pytest

from app import rulebook


@pytest.mark.parametrize("query, kind, title", [
    ("palla di fuoco", "incantesimo", "Palla di fuoco"),
    ("attacchi di opportunità", "tutto", "Attacchi di opportunità"),
    ("attacco di opportunita'", "regola", "Attacchi di opportunità"),
    ("lupo", "mostro", "Lupo"),
    ("lupi", "mostro", "Lupo"),
    ("pala di fuocco", "incantesimo", "Palla di fuoco"),  # typed badly on a phone, or by a model
    ("goblin guerriero", "mostro", "Goblin guerriero"),
])
def test_the_first_card_is_the_right_one(query, kind, title):
    assert rulebook.search(query, kind, 3)[0]["card"]["title"].lower() == title.lower()


def test_the_manual_is_whole():
    assert sum(1 for c in rulebook.search("", "mostro", 10_000)) == 0  # an empty search finds nothing
    book = rulebook.progression()
    assert len(book["classes"]) == 12
    assert all([row["level"] for row in c["levels"]] == list(range(1, 21)) for c in book["classes"].values())
    assert book["xp_for_level"][:5] == [0, 300, 900, 2700, 6500]
    # Every spell in the list of a class has its card: the phone offers them by name.
    missing = [name for c in book["classes"].values() for names in c["spells"].values()
               for name in names if rulebook.spell(name) is None]
    assert missing == []


def test_a_monster_has_its_numbers():
    wolf = rulebook.monster("lupo")
    assert (wolf["ac"], wolf["hp"], wolf["cr"], wolf["xp"]) == (12, 11, "1/4", 50)
    assert rulebook.monster("Ladro del porto") is None


def test_what_the_master_reads_is_never_too_long():
    for query in ("drago rosso adulto", "incantesimi", "mago", "condizioni"):
        assert len(rulebook.consult(query, "tutto")) < 9_000
    assert "niente" in rulebook.consult("xyzzyq", "tutto").lower() or "non" in rulebook.consult("xyzzyq", "tutto").lower()
