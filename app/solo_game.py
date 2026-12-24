"""The solo game: one player, one phone, one short chapter with Andiboh and Pieraldo.

This file is the rules and nothing else: no web, no files being saved, no Claude.
A game is a plain dictionary that goes in and comes out changed, so the same rules
will work wherever the games are kept (today SQLite, app/solo_store.py; one day a
database online) and whoever tells the story (app/solo_master.py).

A chapter (esempi/solo/<id>.json) is a chain of scenes, written by hand. Each one has
its opening, three choices with their outcome, and what the master may know. Claude
only improvises between one opening and the next, and the numbers never belong to it:
dice, wounds, the strength of an enemy and the end of a fight are all decided here.
Without Claude (no key, no money left, too slow) the written outcomes take its place,
and the chapter can always be finished.

The phases of a game:

    choosing -> judging -> rolling -> telling -> choosing ... -> ended
                (only for words    (only if there
                 of the player)     is a roll)

"judging" and "telling" wait for the master; the others wait for the player.
"""

import copy
import json
import random
from pathlib import Path

from app import dadi, growth

FOLDER = Path(__file__).resolve().parent.parent / "esempi" / "solo"
CHAPTER = "notte-della-piuma"
MAX_WORDS = 300   # characters of an action written by the player

CHOOSING, JUDGING, ROLLING, TELLING, ENDED = "choosing", "judging", "rolling", "telling", "ended"

# How an action can be tried: the word on the phone and the ability behind it.
# The sword uses Intelligence: Andiboh fights with the spell "Colpo accurato".
APPROACHES = {
    "spada": ("Spada", "INT"), "magia": ("Magia", "INT"), "arcano": ("Arcano", "INT"),
    "indagare": ("Indagare", "INT"), "atletica": ("Atletica", "FOR"), "acrobazia": ("Acrobazia", "DES"),
    "furtivita": ("Furtività", "DES"), "percezione": ("Percezione", "SAG"), "intuizione": ("Intuizione", "SAG"),
    "persuadere": ("Persuadere", "CAR"), "intimidire": ("Intimidire", "CAR"),
}
NO_ROLL = "nessuno"
DIFFICULTIES = {"facile": 8, "normale": 12, "difficile": 15}


def _load(name: str) -> dict:
    return json.loads((FOLDER / f"{name}.json").read_text(encoding="utf-8"))


def load_chapter(name: str = CHAPTER) -> dict:
    return _load(name)


def load_hero() -> dict:
    return _load("andiboh")


def bonus(hero: dict, approach: str) -> int:
    ability = APPROACHES[approach][1]
    proficiency = 2 + (growth.level_of(hero) - 1) // 4
    return (hero["caratteristiche"][ability] - 10) // 2 + (proficiency if approach in hero["competenze_solo"] else 0)


# A new game --------------------------------------------------------------------

def new_game(player: str, chapter: dict, hero: dict) -> dict:
    game = {"chapter": chapter["id"], "player": player, "hero": copy.deepcopy(hero), "scene": 0, "turn": 0,
            # Grows at every step: a tap that arrives twice, or late, names an old one.
            "step": 0,
            "phase": CHOOSING, "action": None, "strength": None, "feather": True, "carried": False,
            "asked_help": False, "promise": "", "xp": 0, "suggestions": [], "log": []}
    _enter(game, chapter, 0)
    return game


def scene_of(game: dict, chapter: dict) -> dict:
    return chapter["scenes"][game["scene"]]


def _say(game: dict, who: str, text: str, **more) -> None:
    if text:
        game["log"].append({"who": who, "text": text, **more})


def _authored(scene: dict) -> list[dict]:
    return [{key: choice[key] for key in ("id", "text", "approach", "difficulty")} for choice in scene["choices"]]


def _enter(game: dict, chapter: dict, index: int) -> None:
    scene = chapter["scenes"][index]
    game.update(scene=index, turn=0, strength=scene.get("enemy", {}).get("strength"), suggestions=_authored(scene))
    _say(game, "scene", scene["title"], place=scene["place"], moment=scene["moment"], weather=scene["weather"],
         face=scene["face"])
    _say(game, "story", scene["opening_carried"] if game["carried"] and "opening_carried" in scene else scene["opening"])
    _say(game, "pieraldo", scene["pieraldo"])


# The player acts -----------------------------------------------------------------

def _expect(game: dict, phase: str, step: int) -> None:
    if game["phase"] != phase or game["step"] != step:
        raise ValueError("La storia è già andata avanti.")
    game["step"] += 1


def choose(game: dict, chapter: dict, step: int, choice: int | None = None, words: str = "") -> None:
    """One of the three suggestions, or the player's own words."""
    words = " ".join(words.split())[:MAX_WORDS]
    if choice is None and not words:
        raise ValueError("Scrivi che cosa fai.")
    if choice is not None and not 0 <= choice < len(game["suggestions"]):
        raise ValueError("Questa scelta non c'è.")
    _expect(game, CHOOSING, step)
    scene = scene_of(game, chapter)
    if choice is None:
        action = {"id": "", "text": words}
        # Words written on the register of the last scene are never put to the test.
        game["phase"] = TELLING if scene.get("promise") else JUDGING
    else:
        suggestion = game["suggestions"][choice]
        action = {"id": suggestion.get("id", ""), "text": suggestion["text"]}
    game["action"] = action
    _say(game, "player", action["text"])
    if choice is not None:
        _set_check(game, scene, suggestion["approach"], suggestion["difficulty"])
    if game["phase"] == TELLING:
        _settle(game, chapter)


def judge(game: dict, chapter: dict, verdict: dict | None) -> None:
    """How the player's own words are put to the test. None: the master is not there."""
    scene = scene_of(game, chapter)
    verdict = verdict or {}
    approach, difficulty = verdict.get("approach"), verdict.get("difficulty")
    if approach not in APPROACHES and approach != NO_ROLL or difficulty not in DIFFICULTIES:
        approach, difficulty = scene["other"]["approach"], scene["other"]["difficulty"]
    game["step"] += 1
    _set_check(game, scene, approach, difficulty)
    if game["phase"] == TELLING:
        _settle(game, chapter)


def _set_check(game: dict, scene: dict, approach: str, difficulty: str) -> None:
    if approach == NO_ROLL and scene.get("enemy"):
        approach = scene["other"]["approach"]   # in a fight nothing is free
    if approach == NO_ROLL:
        game["phase"] = TELLING
        return
    game["action"]["check"] = {"approach": approach, "label": APPROACHES[approach][0],
                               "bonus": bonus(game["hero"], approach), "target": DIFFICULTIES[difficulty]}
    game["phase"] = ROLLING


def roll(game: dict, chapter: dict, step: int, rng: random.Random | None = None) -> None:
    _expect(game, ROLLING, step)
    check = game["action"]["check"]
    die = dadi.tira(20, check["bonus"], rng=rng)
    # A 20 always works and a 1 never does, also outside a fight: it is quicker to
    # explain than the rule of the manual, and a 20 that fails is no fun.
    success = die["tiro"] == 20 or die["tiro"] != 1 and die["totale"] >= check["target"]
    game["action"]["roll"] = {"die": die["tiro"], "bonus": check["bonus"], "total": die["totale"],
                              "target": check["target"], "success": success}
    _say(game, "roll", check["label"], **game["action"]["roll"])
    game["phase"] = TELLING
    _settle(game, chapter, rng)


def _settle(game: dict, chapter: dict, rng: random.Random | None = None) -> None:
    """All the consequences in numbers, before a word is told: the master receives facts.

    They are saved with the game, so an interruption never means rolling again."""
    scene, action, hero = scene_of(game, chapter), game["action"], game["hero"]
    result = action.get("roll")
    success = result is None or result["success"]
    game["turn"] += 1
    facts = {"success": success, "hurt": 0, "fell": None, "won": False,
             "last": game["turn"] >= scene["turns"]}   # last: this answer closes the scene
    if not success and scene.get("harm"):
        faces, plus = scene["harm"]
        hurt = (rng or random).randint(1, faces) + plus   # not a die of the manual: a scratch is 1 or 2
        # Only a fight can knock him down: a bramble leaves him standing.
        left = max(0 if scene.get("enemy") else 1, hero["pf"] - hurt)
        facts["hurt"], hero["pf"] = hero["pf"] - left, left
    if scene.get("enemy") and success:
        game["strength"] = max(0, game["strength"] - (2 if result["die"] == 20 else 1))
        facts["won"] = game["strength"] == 0
        facts["last"] = facts["last"] or facts["won"]
    if hero["pf"] == 0:
        if game["feather"]:
            game["feather"], hero["pf"], facts["fell"] = False, hero["pf_max"] // 2, "feather"
        else:
            game["carried"], facts["fell"], facts["last"] = True, "carried", True
    if scene.get("promise"):
        game["promise"] = action["text"]
    action["facts"] = facts


# The master answers ----------------------------------------------------------------

def _written(game: dict, scene: dict) -> str:
    """The outcome written in the chapter, for when the master is not there."""
    action = game["action"]
    source = next((c for c in scene["choices"] if c["id"] == action["id"]), scene["other"])
    key = "success" if action["facts"]["success"] else "failure"
    text = source.get(key) or scene["other"][key]
    # In a fight the same choice comes back: a different sentence every round.
    return text if isinstance(text, str) else text[(game["turn"] - 1) % len(text)]


def tell(game: dict, chapter: dict, told: dict | None) -> None:
    """The answer of the master (or None), then the next step of the story."""
    scene, action = scene_of(game, chapter), game["action"]
    facts = action["facts"]
    written_help = any(c["id"] == action["id"] and c.get("asks_help") for c in scene["choices"])
    game["asked_help"] = game["asked_help"] or written_help or bool(told and told["asked_help"])
    _say(game, "story", told["story"] if told else _written(game, scene))
    if told:
        _say(game, "pieraldo", told["pieraldo"])
    if facts["fell"]:
        _say(game, "event", chapter[f"{facts['fell']}_event"])
    if scene.get("enemy") and facts["last"] and facts["fell"] != "carried":
        # The end of the fight is written too: the lantern of Lumilla must light up again.
        _say(game, "story", scene["closing_won" if facts["won"] else "closing_spent"])
    # In a fight only the numbers can end the scene; elsewhere the master can too. A
    # written outcome always closes its scene, because it already says how it went.
    closed = facts["last"] or not scene.get("enemy") and (told is None or told["scene_done"])
    game["action"] = None
    game["step"] += 1
    if not closed:
        game["phase"] = CHOOSING
        game["suggestions"] = told["suggestions"] if told and len(told["suggestions"]) == 3 else _authored(scene)
    elif game["carried"] and not scene.get("promise"):
        game["phase"] = CHOOSING
        _enter(game, chapter, len(chapter["scenes"]) - 1)
    elif game["scene"] + 1 < len(chapter["scenes"]):
        game["phase"] = CHOOSING
        _enter(game, chapter, game["scene"] + 1)
    else:
        _end(game, chapter)


def _end(game: dict, chapter: dict) -> None:
    memory = "ending_carried" if game["carried"] else "ending_helped" if game["asked_help"] else "ending_alone"
    _say(game, "story", chapter[memory])
    _say(game, "story", chapter["ending"])
    game["xp"] = growth.reward(game["hero"], growth.CHAPTER)
    growth.give(game["hero"], game["xp"])
    game["hero"]["pf"] = game["hero"]["pf_max"]
    game.update(phase=ENDED, suggestions=[])


# What the phone sees -------------------------------------------------------------

def view(game: dict, chapter: dict) -> dict:
    hero, scene = game["hero"], scene_of(game, chapter)
    return {"title": chapter["title"], "player": game["player"], "phase": game["phase"], "step": game["step"],
            "log": game["log"], "suggestions": [s["text"] for s in game["suggestions"]],
            "check": (game["action"] or {}).get("check"),
            "hp": hero["pf"], "hp_max": hero["pf_max"], "feather": game["feather"],
            "enemy": {**scene["enemy"], "left": game["strength"]} if scene.get("enemy") else None,
            "scene": game["scene"] + 1, "scenes": len(chapter["scenes"]), "promise": game["promise"],
            "xp": game["xp"], "growth": {k: growth.view(hero)[k] for k in ("livello", "pe", "pe_a")}}
