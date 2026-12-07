"""What a character can do in a fight, and how far it reaches: for the phone's battle page.

The sheets say "Arco lungo, +5, 1d8+3 perforanti": for whoever has never played
that is almost a foreign language (Andrea, 7/12). The battle page of the phone
turns every attack and spell into a card in plain words, green when it reaches
the chosen enemy and red, with how much closer to go, when it does not.

For that it needs the RANGE of every weapon and spell, which the sheets mostly
do not write. This file holds them, from the 2024 Player's Handbook, converted
from feet to metres the way the Italian books do: five feet, one square, one
metre and a half. The names are the Italian ones the sheets use, with the usual
variants and the English name; a weapon or spell the table does not know is
still shown, only without the green or red.

Every action is a dict for the phone:

    nome      the name on the sheet
    tipo      "mischia" (next to you), "distanza" (thrown or shot), "magia"
    bersaglio "nemico", "compagno", "se" (yourself) or "area"
    portata   metres it reaches in melee (1.5, or 3 for reach weapons)
    gittata   normal range in metres, 0 if none
    lunga     long range (disadvantage), 0 if none
    colpire   the attack bonus, if any
    danni     the dice of the damage, if any
    spiega    one sentence in plain words
"""

import re
import unicodedata

SQUARE = 1.5

# Weapons: (melee reach in metres or 0, normal range, long range). 2024 PHB.
# A melee weapon with a range is a thrown one.
WEAPONS = {
    # simple melee
    "randello pesante": (1.5, 0, 0), "randello": (1.5, 0, 0), "clava": (1.5, 0, 0),
    "pugnale": (1.5, 6, 18), "accetta": (1.5, 6, 18), "ascia da lancio": (1.5, 6, 18),
    "giavellotto": (1.5, 9, 36), "martello leggero": (1.5, 6, 18), "mazza": (1.5, 0, 0),
    "bastone ferrato": (1.5, 0, 0), "bastone": (1.5, 0, 0), "falcetto": (1.5, 0, 0),
    "lancia": (1.5, 6, 18),
    # simple ranged
    "balestra leggera": (0, 24, 96), "arco corto": (0, 24, 96), "fionda": (0, 9, 36),
    # martial melee
    "ascia da battaglia": (1.5, 0, 0), "ascia da guerra": (1.5, 0, 0), "ascia bipenne": (1.5, 0, 0),
    "ascia grande": (1.5, 0, 0), "mazzafrusto": (1.5, 0, 0), "falcione": (3, 0, 0), "spadone": (1.5, 0, 0),
    "alabarda": (3, 0, 0), "lancia da cavaliere": (3, 0, 0), "lancia da torneo": (3, 0, 0),
    "spada lunga": (1.5, 0, 0), "maglio": (1.5, 0, 0), "morning star": (1.5, 0, 0),
    "mazza chiodata": (1.5, 0, 0), "picca": (3, 0, 0), "stocco": (1.5, 0, 0), "scimitarra": (1.5, 0, 0),
    "spada corta": (1.5, 0, 0), "tridente": (1.5, 6, 18), "martello da guerra": (1.5, 0, 0),
    "piccone da guerra": (1.5, 0, 0), "frusta": (3, 0, 0), "spada": (1.5, 0, 0), "ascia": (1.5, 0, 0),
    # martial ranged
    "cerbottana": (0, 7.5, 30), "balestra a mano": (0, 9, 36), "balestra pesante": (0, 30, 120),
    "arco lungo": (0, 45, 180), "moschetto": (0, 12, 36), "pistola": (0, 9, 27), "balestra": (0, 24, 96),
    "arco": (0, 24, 96),
    # bodies
    "colpo senz'armi": (1.5, 0, 0), "pugno": (1.5, 0, 0), "artigli": (1.5, 0, 0), "morso": (1.5, 0, 0),
}

# Spells: (range in metres, target, kind). 0 metres: touch (next to you) when the
# target is someone, else the caster themself. kind: "attacco" (a roll to hit),
# "salvezza" (the target tries to resist), "auto" (never misses), "cura",
# "aiuto", "controllo" (holds, charms, slows), "utile" (useful, not for fighting).
T, S = "tocco", "se"
SPELLS = {
    # cantrips
    "fiotto acido": (18, "nemico", "salvezza"), "spruzzo acido": (18, "nemico", "salvezza"),
    "interdizione alle lame": (0, S, "aiuto"), "tocco gelido": (0, "nemico", "attacco"),
    "luci danzanti": (36, "area", "utile"), "arte druidica": (9, "area", "utile"),
    "deflagrazione occulta": (36, "nemico", "attacco"), "dardo di fuoco": (36, "nemico", "attacco"),
    "fiotto di fuoco": (36, "nemico", "attacco"), "amicizia": (3, "nemico", "controllo"),
    "guida": (0, "compagno", "aiuto"), "luce": (0, "compagno", "utile"), "mano magica": (9, "area", "utile"),
    "riparare": (0, "compagno", "utile"), "messaggio": (36, "compagno", "utile"),
    "scheggia mentale": (18, "nemico", "salvezza"), "illusione minore": (9, "area", "utile"),
    "spruzzo velenoso": (9, "nemico", "salvezza"), "prestidigitazione": (3, "area", "utile"),
    "produrre fiamma": (18, "nemico", "attacco"), "raggio di gelo": (18, "nemico", "attacco"),
    "resistenza": (0, "compagno", "aiuto"), "fiamma sacra": (18, "nemico", "salvezza"),
    "randello incantato": (0, S, "aiuto"), "stretta folgorante": (0, "nemico", "attacco"),
    "esplosione stregonesca": (36, "nemico", "attacco"), "salvare i morenti": (4.5, "compagno", "cura"),
    "taumaturgia": (9, "area", "utile"), "frusta di spine": (9, "nemico", "attacco"),
    "rintocco funebre": (18, "nemico", "salvezza"), "rintocco dei morti": (18, "nemico", "salvezza"),
    "colpo accurato": (0, S, "aiuto"), "beffa crudele": (18, "nemico", "salvezza"),
    "parola radiosa": (1.5, "area", "salvezza"), "battito di tuono": (1.5, "area", "salvezza"),
    # first level
    "benedizione": (9, "compagno", "aiuto"), "anatema": (9, "nemico", "salvezza"),
    "mani brucianti": (4.5, "area", "salvezza"), "charme su persone": (9, "nemico", "controllo"),
    "affascinare persone": (9, "nemico", "controllo"), "sfera cromatica": (27, "nemico", "attacco"),
    "spruzzo colorato": (4.5, "area", "controllo"), "comando": (18, "nemico", "controllo"),
    "cura ferite": (0, "compagno", "cura"), "individuazione del magico": (0, S, "utile"),
    "intralciare": (27, "area", "controllo"), "luminescenza": (18, "area", "controllo"),
    "fuoco fatato": (18, "area", "controllo"), "nube di nebbia": (36, "area", "utile"),
    "dardo guida": (36, "nemico", "attacco"), "dardo tracciante": (36, "nemico", "attacco"),
    "parola guaritrice di massa": (18, "compagno", "cura"),
    "parola guaritrice": (18, "compagno", "cura"), "intimorire infernale": (18, "nemico", "salvezza"),
    "rimprovero infernale": (18, "nemico", "salvezza"), "eroismo": (0, "compagno", "aiuto"),
    "maleficio": (27, "nemico", "aiuto"), "marchio del cacciatore": (27, "nemico", "aiuto"),
    "coltello di ghiaccio": (18, "nemico", "attacco"), "infliggi ferite": (0, "nemico", "salvezza"),
    "dardo incantato": (36, "nemico", "auto"), "scudo della fede": (18, "compagno", "aiuto"),
    "scudo": (0, S, "aiuto"), "sonno": (18, "area", "controllo"), "onda tonante": (4.5, "area", "salvezza"),
    "risata incontenibile": (9, "nemico", "controllo"), "dardo stregato": (18, "nemico", "attacco"),
    "sussurri dissonanti": (18, "nemico", "salvezza"), "punizione divina": (0, S, "aiuto"),
    "punizione accecante": (0, S, "aiuto"), "punizione ardente": (0, S, "aiuto"),
    "punizione tonante": (0, S, "aiuto"), "armatura magica": (0, "compagno", "aiuto"),
    "ritirata rapida": (0, S, "aiuto"), "passo veloce": (0, S, "aiuto"),
    # second level
    "blocca persone": (18, "nemico", "controllo"), "passo velato": (0, S, "aiuto"),
    "raggio rovente": (36, "nemico", "attacco"), "frantumare": (18, "area", "salvezza"),
    "arma spirituale": (18, "nemico", "attacco"), "preghiera di guarigione": (9, "compagno", "cura"),
    "ristorare inferiore": (0, "compagno", "cura"), "ragnatela": (18, "area", "controllo"),
    "raggio lunare": (36, "area", "salvezza"), "sfera infuocata": (18, "area", "salvezza"),
    "nube di pugnali": (18, "area", "salvezza"), "invisibilita": (0, "compagno", "aiuto"),
    "oscurita": (18, "area", "utile"), "riscaldare il metallo": (18, "nemico", "salvezza"),
    "immagine speculare": (0, S, "aiuto"), "sfocatura": (0, S, "aiuto"), "freccia acida": (27, "nemico", "attacco"),
    "aiuto": (9, "compagno", "aiuto"), "crescita di spine": (45, "area", "controllo"),
    "silenzio": (36, "area", "controllo"), "raggio di indebolimento": (18, "nemico", "attacco"),
    # third level
    "palla di fuoco": (45, "area", "salvezza"), "fulmine": (30, "area", "salvezza"),
    "controincantesimo": (18, "nemico", "controllo"), "trama ipnotica": (36, "area", "controllo"),
    "guardiani spirituali": (4.5, "area", "salvezza"), "rianimare": (0, "compagno", "cura"),
    "lentezza": (36, "area", "controllo"), "velocita": (9, "compagno", "aiuto"),
    "invocare il fulmine": (36, "area", "salvezza"), "paura": (9, "area", "controllo"),
    "dissolvi magie": (36, "nemico", "controllo"), "tocco del vampiro": (0, "nemico", "attacco"),
    "volare": (0, "compagno", "aiuto"), "tempesta di nevischio": (45, "area", "controllo"),
    "nube maleodorante": (27, "area", "controllo"), "scagliare maledizione": (0, "nemico", "salvezza"),
    # fourth and fifth level, the ones met most often
    "tempesta di ghiaccio": (90, "area", "salvezza"), "muro di fuoco": (36, "area", "salvezza"),
    "metamorfosi": (18, "nemico", "controllo"), "confusione": (27, "area", "controllo"),
    "esilio": (18, "nemico", "controllo"), "cono di freddo": (18, "area", "salvezza"),
    "colpo infuocato": (18, "area", "salvezza"), "cura ferite di massa": (18, "compagno", "cura"),
    "blocca mostri": (27, "nemico", "controllo"),
}

# The English names, for sheets written in English or half and half.
ENGLISH = {
    "fire bolt": "dardo di fuoco", "eldritch blast": "deflagrazione occulta", "ray of frost": "raggio di gelo",
    "sacred flame": "fiamma sacra", "vicious mockery": "beffa crudele", "magic missile": "dardo incantato",
    "healing word": "parola guaritrice", "cure wounds": "cura ferite", "guiding bolt": "dardo guida",
    "fireball": "palla di fuoco", "longbow": "arco lungo", "shortbow": "arco corto",
    "light crossbow": "balestra leggera", "heavy crossbow": "balestra pesante", "dagger": "pugnale",
    "javelin": "giavellotto", "handaxe": "accetta", "longsword": "spada lunga", "shortsword": "spada corta",
    "rapier": "stocco", "greatsword": "spadone", "greataxe": "ascia bipenne", "quarterstaff": "bastone ferrato",
    "sling": "fionda", "dart": "dardo", "thorn whip": "frusta di spine", "toll the dead": "rintocco dei morti",
    "hold person": "blocca persone", "sleep": "sonno", "shield": "scudo", "bless": "benedizione",
}
WEAPONS["dardo"] = (0, 6, 18)   # the thrown dart: after the spells "dardo di fuoco" etc., see find()

SKIP = ("spazi incantesimo", "slot")


def normal(text: str) -> str:
    """Lowercase, no accents, single spaces: "Invisibilità" and "invisibilita" are the same."""
    text = unicodedata.normalize("NFKD", text.lower())
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())


def find(table: dict, name: str) -> tuple[str, tuple] | None:
    """The longest key of the table inside the name: "Arco lungo +1" is an arco lungo, not an arco."""
    n = normal(name)
    for english, italian in ENGLISH.items():
        if english in n and italian in table:
            return italian, table[italian]
    keys = [k for k in table if re.search(rf"(?<![a-z]){re.escape(k)}(?![a-z])", n)]
    if not keys:
        return None
    key = max(keys, key=len)
    return key, table[key]


DICE = re.compile(r"(\d+)d(\d+)\s*(?:([+-])\s*(\d+))?")


def damage_range(text: str) -> tuple[int, int] | None:
    """From "1d8+3 perforanti" to (4, 11): the least and the most damage."""
    m = DICE.search(text or "")
    if not m:
        return None
    count, faces = int(m.group(1)), int(m.group(2))
    bonus = int(m.group(4) or 0) * (-1 if m.group(3) == "-" else 1)
    return max(1, count + bonus), max(1, count * faces + bonus)


def aim(bonus) -> str:
    """The attack bonus in words. Most enemies of the first levels have armour 12 to 15."""
    try:
        b = int(bonus)
    except (TypeError, ValueError):
        return ""
    words = "ottima" if b >= 7 else "molto buona" if b >= 5 else "buona" if b >= 3 else "così così"
    return f"Mira {words} ({b:+d})"


def metres(value: float) -> str:
    return f"{value:g}".replace(".", ",") + " m"


def from_attack(attack: dict) -> dict:
    name = str(attack.get("nome") or "Attacco")
    text = str(attack.get("danni") or "")
    action = {"nome": name, "tipo": "mischia", "bersaglio": "nemico", "portata": 1.5, "gittata": 0,
              "lunga": 0, "colpire": attack.get("colpire"), "danni": text, "noto": False}
    weapon, spell = find(WEAPONS, name), find(SPELLS, name)
    # "Dardo di fuoco" is a spell, not a dart: the longer name wins.
    if spell and weapon and len(spell[0]) > len(weapon[0]):
        weapon = None
    elif weapon:
        spell = None
    written = re.search(r"(\d+(?:[.,]\d+)?)\s*metri", f"{name} {text}")
    if weapon:
        reach, normal_range, long_range = weapon[1]
        action |= {"portata": reach, "gittata": normal_range, "lunga": long_range, "noto": True,
                   "tipo": "distanza" if not reach else "mischia"}
    elif spell:
        reach, target, kind = spell[1]
        action |= {"tipo": "magia", "portata": 1.5 if not reach else 0, "gittata": reach, "noto": True,
                   "bersaglio": target if target != S else "se", "tipo_magia": kind}
    if written:
        action["gittata"] = float(written.group(1).replace(",", "."))
        action["noto"] = True
        if action["tipo"] == "mischia" and not weapon:
            action["tipo"], action["portata"] = "distanza", 0
    action["spiega"] = explain(action)
    return action


def from_spell(spell: dict) -> dict | None:
    name = str(spell.get("nome") or "")
    if not name or any(normal(name).startswith(s) for s in SKIP):
        return None
    text = str(spell.get("descrizione") or "")
    action = {"nome": name, "tipo": "magia", "bersaglio": "nemico", "portata": 0, "gittata": 0, "lunga": 0,
              "colpire": None, "danni": "", "noto": False, "descrizione": text[:200]}
    found = find(SPELLS, name)
    if found:
        reach, target, kind = found[1]
        action |= {"noto": True, "gittata": reach, "tipo_magia": kind,
                   "bersaglio": "se" if target == S else target,
                   "portata": 1.5 if reach == 0 and target != S else 0}
    m = DICE.search(text)
    if m:
        action["danni"] = m.group(0)
    if action.get("tipo_magia") == "utile":
        action["bersaglio"] = "utile"
    action["spiega"] = explain(action)
    return action


def explain(a: dict) -> str:
    """One or two short sentences, for someone at their first game."""
    parts = []
    kind = a.get("tipo_magia")
    if a["bersaglio"] == "se":
        parts.append("Su di te.")
    elif a["bersaglio"] == "utile":
        parts.append("Utile fuori dalla battaglia, o per un'idea furba.")
    elif a["bersaglio"] == "compagno":
        reach = "toccandolo" if not a["gittata"] else f"fino a {metres(a['gittata'])}"
        parts.append(f"Su un compagno, {reach}.")
    elif a["bersaglio"] == "area":
        parts.append(f"Su una zona, fino a {metres(a['gittata'])}: prende tutti quelli che ci sono dentro.")
    elif a["tipo"] == "mischia" and a["gittata"]:
        parts.append(f"Corpo a corpo, oppure lanciandolo fino a {metres(a['gittata'])}.")
    elif a["tipo"] == "mischia" or (a["portata"] and not a["gittata"]):
        parts.append("Corpo a corpo: devi essere accanto al nemico."
                     if a["portata"] <= SQUARE else f"Corpo a corpo, arriva fino a {metres(a['portata'])}.")
    elif a["gittata"]:
        parts.append(f"Da lontano, fino a {metres(a['gittata'])}.")
    if kind == "salvezza":
        parts.append("Il nemico prova a resistere.")
    elif kind == "auto":
        parts.append("Non sbaglia mai.")
    elif kind == "cura":
        parts.append("Ridà punti ferita.")
    elif kind == "controllo":
        parts.append("Non fa danni, ma ferma, rallenta o confonde.")
    words = aim(a.get("colpire"))
    if words:
        parts.append(words + ".")
    span = damage_range(a.get("danni", ""))
    if span and kind != "cura":
        parts.append(f"Danni: da {span[0]} a {span[1]}.")
    elif span:
        parts.append(f"Da {span[0]} a {span[1]} punti ferita.")
    return " ".join(parts)


def actions_for(character: dict) -> list[dict]:
    """The battle cards of a character: attacks first, then spells, no doubles."""
    actions, seen = [], set()
    for attack in character.get("attacchi") or []:
        if isinstance(attack, dict):
            a = from_attack(attack)
            actions.append(a)
            seen.add(normal(a["nome"]).split(",")[0])
    for spell in character.get("magie") or []:
        if isinstance(spell, dict):
            a = from_spell(spell)
            if a is not None and normal(a["nome"]).split(",")[0] not in seen:
                actions.append(a)
    return actions
