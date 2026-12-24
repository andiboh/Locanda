"""Experience, levels, rests and treasure: the sums the program does, not the master.

Claude tells the story, but numbers are not its job: a model that adds up
experience in its head sooner or later gets it wrong, and nobody at the table
notices. So here everything is a table or a sum, with the official numbers of
app/srd/progression.json (see app/rulebook.py).

How it goes at the table:

1. an enemy in play is worth its experience (from the manual); when the fight
   is over the total is divided among the characters at the table;
2. the master can reward what is not a fight (a mystery solved, an oath kept):
   it says how big the step is, small, medium or big, and the sum is ours;
3. when a character has enough experience the phone shows "Sali di livello".
   The player makes the choices (they are the character's, so they are never
   made by the master or by us) and the sheet is rewritten here.

Sheets made before 24/12 have no level or class in a field, only the sentence
"Alto elfo, ranger di primo livello": we read it from there, so Franco and
Luna grow like everybody else. Nothing is written on a sheet until something
really changes.
"""

import random
import re

from app import rulebook
from app.creazione import ABILITA, CLASSI, NOMI, ORDINE, con_segno, mod

MAX_LEVEL = 20
ORDINALS = ["primo", "secondo", "terzo", "quarto", "quinto", "sesto", "settimo", "ottavo", "nono", "decimo",
            "undicesimo", "dodicesimo", "tredicesimo", "quattordicesimo", "quindicesimo", "sedicesimo",
            "diciassettesimo", "diciottesimo", "diciannovesimo", "ventesimo"]
# How the sentence of a sheet may name each class: guerriero, guerriera, maga...
CLASS_WORDS = {"barbaro": "barbar[oa]", "bardo": "bard[oa]", "chierico": "chieric[oa]", "druido": "druid[oa]",
               "guerriero": "guerrier[oa]", "ladro": "ladr[oa]", "mago": "mag[oa]", "monaco": "monac[oa]",
               "paladino": "paladin[oa]", "ranger": "ranger", "stregone": "stregon[ea]", "warlock": "warlock"}

# Rewards outside a fight, as a part of the road to the next level. The SRD has no
# table for this: it is a rule of ours, the same at every level. With a chapter
# worth a third, three chapters without a single fight are a level.
STEPS = {"piccolo": 1 / 20, "medio": 1 / 10, "grande": 1 / 5}
CHAPTER = 1 / 3

# Treasure: the SRD has no table for this either. Dice and multiplier, in gold pieces.
TREASURE = {"piccolo": (2, 1), "medio": (3, 3), "grande": (6, 5)}  # (how many d6, times)
TREASURE_GROWS = ((17, 200), (11, 50), (5, 10), (1, 1))  # from this level, times this
# The rarest magic item that makes sense to find, by level.
RARITIES = ["comune", "non comune", "raro", "molto raro", "leggendario"]
RAREST = ((17, 4), (11, 3), (5, 2), (1, 1))


# Reading a sheet ----------------------------------------------------------

def class_of(p: dict) -> str | None:
    """The class of a character, or None if the sheet does not say one we know."""
    if p.get("classe") in CLASS_WORDS:
        return p["classe"]
    text = str(p.get("descrizione", "")).lower()
    found = [(m.start(), key) for key, word in CLASS_WORDS.items() if (m := re.search(rf"\b{word}\b", text))]
    return min(found)[1] if found else None


def level_of(p: dict) -> int:
    if isinstance(p.get("livello"), int):
        return max(1, min(MAX_LEVEL, p["livello"]))
    text = str(p.get("descrizione", "")).lower()
    number = re.search(r"livello (\d+)|(\d+)[°º]? livello", text)
    if number:
        return max(1, min(MAX_LEVEL, int(number.group(1) or number.group(2))))
    word = re.search(r"\b(\w+) livello", text)
    return ORDINALS.index(word.group(1)) + 1 if word and word.group(1) in ORDINALS else 1


def xp_of(p: dict) -> int:
    """At least what the level asks: a level five character brought here did not start from zero."""
    return max(int(p.get("pe", 0)), rulebook.progression()["xp_for_level"][level_of(p) - 1])


def _row(class_key: str, level: int) -> dict:
    return rulebook.progression()["classes"][class_key]["levels"][level - 1]


def next_level_at(p: dict) -> int | None:
    level = level_of(p)
    return rulebook.progression()["xp_for_level"][level] if level < MAX_LEVEL else None


def ready(p: dict) -> bool:
    """Enough experience for the next level, and a class we know how to grow."""
    needed = next_level_at(p)
    return needed is not None and xp_of(p) >= needed and class_of(p) is not None


def slots(p: dict) -> dict:
    """The spell slots: {"1": {"totali": 4, "usati": 1}}."""
    class_key = class_of(p)
    if class_key is None:
        return {}
    used = p.get("slot_usati") or {}
    return {lv: {"totali": n, "usati": min(n, int(used.get(lv, 0)))}
            for lv, n in _row(class_key, level_of(p))["slots"].items()}


def hit_dice(p: dict) -> dict:
    class_key, level = class_of(p), level_of(p)
    faces = rulebook.progression()["classes"][class_key]["hit_die"] if class_key else 8
    return {"facce": faces, "totali": level, "usati": min(level, int(p.get("dadi_vita_usati", 0)))}


def view(p: dict) -> dict:
    """What the phone shows of all this."""
    level = level_of(p)
    return {"livello": level, "pe": xp_of(p), "pe_da": rulebook.progression()["xp_for_level"][level - 1],
            "pe_a": next_level_at(p), "pronto": ready(p), "slot": slots(p), "dadi_vita": hit_dice(p)}


def for_master(p: dict) -> str:
    """One line for the state the master reads at every turn."""
    parts = [f"livello {level_of(p)}"]
    left = [f"{s['totali'] - s['usati']} su {s['totali']} di livello {lv}" for lv, s in slots(p).items()]
    if left:
        parts.append("slot incantesimo rimasti: " + ", ".join(left))
    if p.get("oro") is not None:
        parts.append(f"{p['oro']} monete d'oro")
    if p.get("inventario"):
        parts.append("ha con sé: " + ", ".join(p["inventario"]))
    if ready(p):
        parts.append("può salire di livello dal telefono")
    return "; ".join(parts) + "."


# Experience ---------------------------------------------------------------

def give(p: dict, amount: int) -> bool:
    """Adds experience. True if this makes the character ready for a new level."""
    before = ready(p)
    p["pe"] = xp_of(p) + max(0, int(amount))
    return ready(p) and not before


def reward(p: dict, share: float) -> int:
    """How much a step of the story is worth for this character: a part of the road to the next level."""
    needed = next_level_at(p)
    if needed is None:
        return 0
    return max(1, round((needed - rulebook.progression()["xp_for_level"][level_of(p) - 1]) * share))


def enemy_xp(challenge: str) -> int:
    """The experience of a creature that is not in the manual, from its challenge rating."""
    return rulebook.progression()["xp_for_challenge"].get(str(challenge).strip(), 0)


# Growing a level ----------------------------------------------------------

def _short(text: str, limit: int = 360) -> str:
    """The first sentences, whole: a sheet is not the manual."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind(": "))
    return (cut[:end + 1] if end > 80 else cut.rsplit(" ", 1)[0] + "…") + " (Il resto lo sa il master.)"


def _spell_text(card: dict) -> str:
    body = card["text"].split("\nDurata:", 1)[-1].split("\n", 1)[-1].split("\nUtilizzo di uno slot")[0]
    level = "Trucchetto" if card["level"] == 0 else f"{ORDINALS[card['level'] - 1].capitalize()} livello"
    return f"{level}. {_short(body, 260)}"


def _is_scores(name: str) -> bool:
    # At level 19 the "epic boon": the free rules have a few, all of them talents. Raising
    # the scores is always allowed in its place.
    return name.startswith(("Aumento dei punteggi", "Dono epico"))


def _features(class_key: str, level: int) -> list[dict]:
    """The new features of this level, as they go on the sheet."""
    found = []
    for f in rulebook.progression()["classes"][class_key]["features"]:
        if f["level"] != level or _is_scores(f["name"]) or f["name"].startswith("Sottoclasse de"):
            continue
        card = rulebook.class_feature(class_key, level, f["name"])
        found.append({"nome": f["name"], "descrizione": _short(card["text"]) if card else ""})
    return found


def _known(p: dict) -> set[str]:
    return {m["nome"].lower() for m in p.get("magie", [])}


def _new_spells(p: dict, class_key: str, level: int) -> tuple[int, int]:
    """How many new cantrips and new spells at this level."""
    before, now = _row(class_key, level - 1), _row(class_key, level)
    spells = now["prepared"] - before["prepared"]
    if class_key == "mago":
        spells = max(2, spells)  # the wizard writes two in the book at every level
    return now["cantrips"] - before["cantrips"], max(0, spells)


def options(p: dict) -> dict:
    """What the next level brings and what the player must choose."""
    if not ready(p):
        raise ValueError("Non c'è ancora abbastanza esperienza per salire di livello.")
    class_key, level = class_of(p), level_of(p) + 1
    book = rulebook.progression()["classes"][class_key]
    cantrips, spells = _new_spells(p, class_key, level)
    highest = max(map(int, _row(class_key, level)["slots"]), default=0)
    known = _known(p)

    def of_level(numbers) -> list[dict]:
        cards = [rulebook.spell(name) for n in numbers for name in book["spells"].get(str(n), [])]
        return [{"nome": c["title"], "livello": c["level"], "descrizione": _spell_text(c)}
                for c in cards if c and c["title"].lower() not in known]

    return {
        "livello": level, "classe": book["name"],
        "sottoclasse": book["subclass"] if level == 3 else "",
        "privilegi": _features(class_key, level),
        "punteggi": any(f["level"] == level and _is_scores(f["name"]) for f in book["features"]),
        "caratteristiche": {k: p.get("caratteristiche", {}).get(k, 10) for k in ORDINE},
        "trucchetti": {"quanti": cantrips, "scelte": of_level([0]) if cantrips else []},
        "incantesimi": {"quanti": spells, "scelte": of_level(range(highest, 0, -1)) if spells else []},
    }


def _check(choices: dict, offer: dict) -> tuple[dict, list[dict]]:
    """The player's choices, if they follow the rules; otherwise an error to read."""
    raised = {}
    if offer["punteggi"]:
        raw = choices.get("punteggi")
        raised = {k: int(v) for k, v in raw.items() if k in ORDINE and int(v)} if isinstance(raw, dict) else {}
        if sorted(raised.values()) not in ([2], [1, 1]):
            raise ValueError("Scegli una caratteristica da aumentare di 2, oppure due da aumentare di 1.")
        if any(offer["caratteristiche"][k] + v > 20 for k, v in raised.items()):
            raise ValueError("Nessuna caratteristica può superare 20.")
    learned = []
    for field, one, many in (("trucchetti", "trucchetto", "trucchetti"),
                             ("incantesimi", "incantesimo", "incantesimi")):
        by_name = {s["nome"]: s for s in offer[field]["scelte"]}
        wanted = min(offer[field]["quanti"], len(by_name))
        raw = choices.get(field)
        names = list(dict.fromkeys(str(n) for n in raw)) if isinstance(raw, list) else []
        if len(names) != wanted or any(n not in by_name for n in names):
            raise ValueError(f"Scegli {wanted} {one if wanted == 1 else many}.")
        learned += [by_name[n] for n in names]
    return raised, learned


def level_up(p: dict, choices: dict) -> dict:
    """One level more: checks the choices and rewrites the sheet. Returns what changed."""
    offer = options(p)
    raised, learned = _check(choices if isinstance(choices, dict) else {}, offer)
    class_key, level = class_of(p), offer["livello"]
    xp = xp_of(p)  # before the level changes: it depends on it
    old_bonus, bonus = _row(class_key, level - 1)["proficiency"], _row(class_key, level)["proficiency"]

    # The proficiency first, with the old scores, then the scores: each attack is
    # recognised from its numbers, and they must still be the ones we know.
    before = dict(p.get("caratteristiche") or {})
    after = {k: before.get(k, 10) + raised.get(k, 0) for k in ORDINE}
    change = {k: mod(after[k]) - mod(before.get(k, 10)) for k in ORDINE}
    _raise_bonuses(p, class_key, before, change, old_bonus, bonus)
    if raised:
        p["caratteristiche"] = after

    # Hit points: the fixed value of the manual (half the die plus one), never less than one.
    die = rulebook.progression()["classes"][class_key]["hit_die"]
    gained = max(1, die // 2 + 1 + mod(after["COS"]))
    names = {c["nome"].lower() for c in p.get("capacita", [])}
    gained += sum(extra for name, extra in (("robustezza nanica", 1), ("robusto", 2)) if name in names)
    gained += change["COS"] * (level - 1)  # a better Constitution counts for the past levels too
    p["pf_max"] = p.get("pf_max", 1) + gained
    p["pf"] = min(p["pf_max"], p.get("pf", 0) + gained)

    p["livello"], p["classe"], p["pe"] = level, class_key, xp
    p["descrizione"] = _new_sentence(str(p.get("descrizione", "")), level)
    p["capacita"] = [*p.get("capacita", []), *offer["privilegi"]]
    if learned:
        p["magie"] = [*p.get("magie", []), *({"nome": s["nome"], "descrizione": s["descrizione"]} for s in learned)]
    _write_values(p, class_key, level)
    _write_slots(p, class_key, level, bonus)
    return {"livello": level, "pf": gained, "privilegi": [f["nome"] for f in offer["privilegi"]],
            "punteggi": raised, "magie": [s["nome"] for s in learned], "sottoclasse": offer["sottoclasse"]}


def _new_sentence(text: str, level: int) -> str:
    """"ranger di primo livello" -> "ranger di secondo livello"; a number stays a number."""
    ordinal = "|".join(ORDINALS)
    new, found = re.subn(rf"\b({ordinal}) livello", f"{ORDINALS[level - 1]} livello", text, count=1)
    if not found:
        new, found = re.subn(r"livello \d+", f"livello {level}", text, count=1)
    if not found:
        new, found = re.subn(r"\d+([°º]?) livello", rf"{level}\1 livello", text, count=1)
    return new if found else f"{text.rstrip('. ')}, livello {level}".lstrip(", ")


RANGED = re.compile(r"\b(arco|balestra|fionda|cerbottana|moschetto|pistola)\b")
FINESSE = re.compile(r"\b(pugnal[ei]|stocco|scimitarra|spada corta|frusta)\b")
HEAVY = re.compile(r"cotta di maglia|corazza ad anelli|corazza a strisce|armatura a piastre|armatura completa")
MEDIUM = re.compile(r"armatura di pelle|giaco|corazza|mezza armatura|cotta di scaglie")


def _is_magic(attack: dict, p: dict) -> bool:
    """An attack made with a spell: it is among the spells of the sheet, or of the manual."""
    return attack["nome"].lower() in _known(p) or rulebook.spell(attack["nome"]) is not None


def _is_cantrip(attack: dict, p: dict) -> bool:
    own = next((m for m in p.get("magie", []) if m["nome"].lower() == attack["nome"].lower()), None)
    if own:
        return own["descrizione"].lower().startswith("trucchetto")
    card = rulebook.spell(attack["nome"])
    return card is not None and card["level"] == 0


def _ability_of_attack(attack: dict, p: dict, class_key: str, scores: dict) -> str:
    """Which score an attack uses. A cantrip the caster's one, a bow Dexterity, and so on."""
    name = attack["nome"].lower()
    caster = CLASSI[class_key].get("incantatore")
    if caster and _is_magic(attack, p):
        return caster
    if RANGED.search(name):
        return "DES"
    if FINESSE.search(name) or (class_key == "monaco" and ("colpo senz" in name or "lancia" in name)):
        return "DES" if scores.get("DES", 10) >= scores.get("FOR", 10) else "FOR"
    return "FOR"


def _raise_bonuses(p: dict, class_key: str, scores: dict, change: dict, old_bonus: int, bonus: int) -> None:
    """Everything on the sheet that contains the proficiency or a score, moved by how much they change.

    Moved, not worked out again from zero: a sheet can have a +1 sword or a gift
    of the master inside its numbers, and that must survive.
    """
    grown = bonus - old_bonus
    initials = {name: key for key, name in NOMI.items()}
    for name in p.get("tiri_salvezza", {}):
        p["tiri_salvezza"][name] += grown + change.get(initials.get(name, name), 0)
    for name, value in p.get("abilita", {}).items():
        score = ABILITA.get(name, "DES")  # not a skill: the thieves' tools, which use Dexterity
        expert = value - mod(scores.get(score, 10)) >= 2 * old_bonus
        p["abilita"][name] = value + grown * (2 if expert else 1) + change[score]
    for attack in p.get("attacchi", []):
        score = _ability_of_attack(attack, p, class_key, scores)
        attack["colpire"] = attack.get("colpire", 0) + grown + change[score]
        if change[score] and not _is_magic(attack, p):
            attack["danni"] = _more_damage(attack.get("danni", ""), change[score])
    p["iniziativa"] = p.get("iniziativa", 0) + change["DES"]
    if any(c["nome"].lower() == "allerta" for c in p.get("capacita", [])):
        p["iniziativa"] += grown
    p["ca"] = p.get("ca", 10) + _more_armor(p, class_key, scores, change)
    level = level_of(p) + 1
    if level in (5, 11, 17):
        _stronger_cantrips(p, level)


def _more_damage(damage: str, change: int) -> str:
    found = re.match(r"(\d+d\d+)(?:\s*([+-]\s*\d+))?(.*)", damage)
    if not found:
        return damage
    fixed = int((found.group(2) or "0").replace(" ", "")) + change
    return f"{found.group(1)}{con_segno(fixed) if fixed else ''}{found.group(3)}"


def _more_armor(p: dict, class_key: str, scores: dict, change: dict) -> int:
    worn = " ".join(p.get("inventario", [])).lower()
    if HEAVY.search(worn):
        return 0
    if MEDIUM.search(worn):
        old = mod(scores.get("DES", 10))
        return min(2, old + change["DES"]) - min(2, old)
    if "armatura" not in worn:
        other = {"barbaro": "COS", "monaco": "SAG"}.get(class_key)
        return change["DES"] + (change[other] if other else 0)
    return change["DES"]


def _stronger_cantrips(p: dict, level: int) -> None:
    """At levels 5, 11 and 17 an attack cantrip rolls one die more."""
    dice = {5: 2, 11: 3, 17: 4}[level]
    for attack in p.get("attacchi", []):
        if not _is_cantrip(attack, p):
            continue
        if attack["nome"].lower() == "deflagrazione occulta":
            attack["danni"] = re.sub(r"( per raggio, \d raggi)?$", f" per raggio, {dice} raggi", attack["danni"], count=1)
        else:
            attack["danni"] = re.sub(r"^\d+d", f"{dice}d", attack["danni"])


VALUES = "Valori di classe"
SLOTS = "Spazi incantesimo"


def _write_values(p: dict, class_key: str, level: int) -> None:
    """The columns of the class table (rages, sneak attack dice), always the ones of today."""
    extra = _row(class_key, level)["extra"]
    p["capacita"] = [c for c in p.get("capacita", []) if c["nome"] != VALUES]
    if extra:
        values = ", ".join(f"{name} {value}" for name, value in extra.items())
        p["capacita"].append({"nome": VALUES, "descrizione": f"Al livello {level}: {values}."})
    for attack in p.get("attacchi", []):
        if class_key == "monaco" and "colpo senz" in attack["nome"].lower():
            attack["danni"] = re.sub(r"^\d+d\d+", extra["Arti marziali"], attack["danni"])


def _write_slots(p: dict, class_key: str, level: int, bonus: int) -> None:
    row, caster = _row(class_key, level)["slots"], CLASSI[class_key].get("incantatore")
    if not row or not caster:
        return
    power = bonus + mod(p.get("caratteristiche", {}).get(caster, 10))
    text = (", ".join(f"{n} di livello {lv}" for lv, n in row.items())
            + f". Classe difficoltà degli incantesimi {8 + power}, attacco con incantesimo {con_segno(power)}.")
    p["magie"] = [m for m in p.get("magie", []) if m["nome"] != SLOTS] + [{"nome": SLOTS, "descrizione": text}]


# Slots and rests ----------------------------------------------------------

def use_slot(p: dict, level: int, give_back: bool = False) -> dict:
    """Spends a slot (or gives one back, for the features that do it). Returns what is left."""
    here, key = slots(p), str(level)
    if key not in here:
        have = ", ".join(here) or "nessuno"
        raise ValueError(f"{p['nome']} non ha slot di livello {level}. Livelli che ha: {have}.")
    used = here[key]["usati"]
    if not give_back and used >= here[key]["totali"]:
        raise ValueError(f"{p['nome']} ha finito gli slot di livello {level}: l'incantesimo non parte.")
    used = max(0, used - 1) if give_back else used + 1
    p["slot_usati"] = {**(p.get("slot_usati") or {}), key: used}
    return slots(p)


def rest(p: dict, long: bool, rng: random.Random | None = None) -> dict:
    """A rest, with the rules of the manual. Returns what the character got back."""
    before = p.get("pf", 0)
    if long:
        p["pf"] = p.get("pf_max", before)
        for field in ("slot_usati", "dadi_vita_usati"):
            p.pop(field, None)
        return {"pf_recuperati": p["pf"] - before, "pf": p["pf"], "slot": "tutti recuperati" if slots(p) else "nessuno"}
    if class_of(p) == "warlock":
        p.pop("slot_usati", None)  # the pact gives its slots back after a short rest
    # The hit dice: one at a time, until the next one would be mostly wasted.
    rng = rng or random.Random()
    dice = hit_dice(p)
    bonus = mod(p.get("caratteristiche", {}).get("COS", 10))
    average = max(1, dice["facce"] / 2 + 0.5 + bonus)
    rolled = []
    while dice["usati"] + len(rolled) < dice["totali"] and 0 < p.get("pf", 0) <= p.get("pf_max", 0) - average:
        roll = rng.randint(1, dice["facce"])
        rolled.append(roll)
        p["pf"] = min(p["pf_max"], p["pf"] + max(1, roll + bonus))
    if rolled:
        p["dadi_vita_usati"] = dice["usati"] + len(rolled)
    return {"pf_recuperati": p.get("pf", 0) - before, "pf": p.get("pf", 0), "dadi_vita_tirati": rolled,
            "dadi_vita_rimasti": dice["totali"] - dice["usati"] - len(rolled)}


# Treasure -----------------------------------------------------------------

def _from_level(table: tuple, level: int):
    return next(value for start, value in table if level >= start)


def gold(size: str, level: int, rng: random.Random | None = None) -> int:
    dice, times = TREASURE[size]
    rng = rng or random.Random()
    return sum(rng.randint(1, 6) for _ in range(dice)) * times * _from_level(TREASURE_GROWS, level)


def check_item(name: str, level: int) -> None:
    """A magic item too strong for this level is stopped, with a word for the master."""
    card = rulebook.magic_item(name)
    if card is None:
        return  # an ordinary object, or one invented for the story
    kind = card["section"].lower()
    rarity = next((n for n, word in ((4, "leggendari"), (3, "molto rar"), (1, "non comun"), (2, "rar"), (0, "comun"))
                   if re.search(rf"\b{word}", kind)), 0)
    allowed = _from_level(RAREST, level)
    if "rarità variabile" not in kind and rarity > allowed:
        raise ValueError(f"{card['title']} è un oggetto {RARITIES[rarity]}: al livello {level} si trova al massimo "
                         f"un oggetto {RARITIES[allowed]}. Scegline un altro.")
