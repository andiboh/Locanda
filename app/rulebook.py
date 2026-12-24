"""The master's manual: the official rules, one card at a time.

Until 24/12 the master knew the rules by heart, like someone who read the
manual years ago: usually right, sometimes confidently wrong. Now it has the
real thing, the SRD 5.2.1 in Italian (the free part of the D&D 2024 rules,
CC-BY-4.0: see app/srd/LICENZA.md), split into small cards by
tools/build_rulebook.py.

The whole manual is about a million and a half characters: sent with every
message it would cost more than the evening, and the model would get lost in
it. So the master looks things up, as people do at the table: it asks for
"afferrato" or "goblin" with the tool consulta_manuale and gets that card.

The search is plain words, no embeddings and no other service: the players and
the master use the same names the manual uses, and a card found by its title is
found for sure, for free and without a network.
"""

import json
import re
import unicodedata
from difflib import get_close_matches
from functools import lru_cache
from pathlib import Path

FOLDER = Path(__file__).parent / "srd"

# What the master can ask for -> the file of the cards.
KINDS = {"regola": "rules", "mostro": "monsters", "incantesimo": "spells", "oggetto_magico": "magic_items",
         "equipaggiamento": "equipment", "classe": "classes", "talento": "feats", "specie_o_background": "origins"}
ANY = "tutto"
MAX_CHARS = 5000  # a longer card is cut at a line: the longest are tables of a hundred rows
OTHER_TITLES = 6

# Words too common to say anything about a card.
STOPWORDS = set("a ad ai al alla alle allo agli an anche che chi ci col come con da dai dal dalla dei del della delle "
                "dello di e ed fa gli i il in la le lo ma mi ne nei nel nella no non o per piu quando quanto "
                "se si su sul sulla tra un una uno regola regole funziona cosa".split())


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c)).replace("’", "'")


def _title(card: dict) -> str:
    """The title without what is in brackets: "Afferrato [condizione]" -> "afferrato"."""
    return re.sub(r"\s*[\[(].*?[\])]", "", _plain(card["title"])).strip()


def _stem(word: str) -> str:
    """Without the ending: lupo and lupi, attacco and attacchi become the same word."""
    if len(word) > 3 and word[-1] in "aeiou":
        word = word[:-1]
    return word[:-1] if len(word) > 3 and word[-1] == "h" else word


def _words(text: str) -> list[str]:
    """The words that matter, ready to be compared."""
    return [_stem(w) for w in re.findall(r"[a-z0-9]+", _plain(text))
            if w not in STOPWORDS and (len(w) > 1 or w.isdigit())]


@lru_cache(maxsize=1)
def _index() -> list[dict]:
    """Every card, with what the search needs. Read once, at the first question."""
    index = []
    for kind, file in KINDS.items():
        for card in json.loads((FOLDER / f"{file}.json").read_text(encoding="utf-8")):
            index.append({"kind": kind, "card": card, "title": _title(card), "in_title": set(_words(_title(card))),
                          "in_section": set(_words(card["section"] + " " + card.get("group", ""))),
                          "in_text": set(_words(card["text"]))})
    return index


def search(query: str, kind: str = ANY, limit: int = 8) -> list[dict]:
    """The cards that answer, best first: [{"kind": ..., "card": ...}]."""
    index = [e for e in _index() if kind in (ANY, e["kind"])]
    asked = re.sub(r"\s+", " ", _plain(query)).strip()
    words = set(_words(query))
    if not asked:
        return []

    def score(entry: dict) -> float:
        if entry["title"] == asked:
            return 1000 - len(entry["in_title"])
        if not words:
            return 0
        title, section = words & entry["in_title"], words & entry["in_section"]
        found = title | section | (words & entry["in_text"])
        if len(found) * 2 <= len(words) and not title:
            return 0
        # In the title is worth most, and a short title that is all asked for is worth more.
        value = 10 * len(title) + 4 * len(section - title) + len(found)
        if title:
            value += 10 * len(title) / len(entry["in_title"])
        if words == entry["in_title"]:
            value += 100
        return value

    scored = [(score(e), -n, e) for n, e in enumerate(index)]
    best = [e for value, _, e in sorted(scored, key=lambda s: s[:2], reverse=True) if value > 0]
    if not best or not (words & best[0]["in_title"]):
        # No title has these words: perhaps a typing mistake, or a word heard and not read.
        close = get_close_matches(asked, [e["title"] for e in index], n=limit, cutoff=0.75)
        typos = [e for title in dict.fromkeys(close) for e in index if e["title"] == title]
        best = typos + [e for e in best if e not in typos]
    return best[:limit]


def _cut(text: str) -> str:
    if len(text) <= MAX_CHARS:
        return text
    return text[:MAX_CHARS].rsplit("\n", 1)[0] + "\n(La scheda continua: qui c'è solo l'inizio.)"


def _heading(entry: dict) -> str:
    card = entry["card"]
    return f"# {card['title']} ({card['section']})"


def consult(query: str, kind: str = ANY) -> str:
    """The answer for the master: the best card, whole, and the titles of the others."""
    if kind not in KINDS:
        kind = ANY
    found = search(query, kind)
    if not found:
        return (f"Nel manuale non c'è niente su «{query}». Il manuale contiene solo le regole gratuite di D&D: "
                "decidi tu, con buon senso, e vai avanti.")
    first, *others = found
    # The same name can be two things: Scudo is a spell and a shield. Both, whole.
    same = [e for e in others if e["title"] == first["title"]][:2]
    answer = "\n\n".join(f"{_heading(e)}\n{_cut(e['card']['text'])}" for e in [first, *same])
    rest = [f"{e['card']['title']} ({e['kind'].replace('_', ' ')})" for e in others if e not in same][:OTHER_TITLES]
    if rest:
        answer += "\n\nAltre schede vicine: " + ", ".join(rest) + "."
    return answer


def monster(name: str) -> dict | None:
    """The stat block with this exact name, or with this name but the plural or an accent. Never a guess."""
    asked, words = _plain(name).strip(), set(_words(name))
    beasts = [e for e in _index() if e["kind"] == "mostro"]
    exact = next((e["card"] for e in beasts if e["title"] == asked), None)
    return exact or next((e["card"] for e in beasts if words and e["in_title"] == words), None)


def magic_item(name: str) -> dict | None:
    asked, words = _plain(name).strip(), set(_words(name))
    items = [e for e in _index() if e["kind"] == "oggetto_magico"]
    exact = next((e["card"] for e in items if e["title"] == asked), None)
    return exact or next((e["card"] for e in items if words and e["in_title"] == words), None)


def spell(name: str) -> dict | None:
    asked = _plain(name).strip()
    return next((e["card"] for e in _index() if e["kind"] == "incantesimo" and e["title"] == asked), None)


def class_feature(class_key: str, level: int, name: str) -> dict | None:
    return next((e["card"] for e in _index() if e["kind"] == "classe" and e["card"].get("of") == class_key
                 and e["card"].get("level") == level and e["card"]["title"] == name), None)


@lru_cache(maxsize=1)
def progression() -> dict:
    """The tables for the sums: experience, levels, slots (see app/growth.py)."""
    return json.loads((FOLDER / "progression.json").read_text(encoding="utf-8"))
