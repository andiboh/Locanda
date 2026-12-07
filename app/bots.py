"""Bot players: try any adventure alone, before playing it for real.

Before a big evening (a family lunch with fifteen people) it is good to know
three things: whether the adventure runs from start to end, how the master
tells it, and how much it costs. Trying it with fifteen real people is not
possible, so the Locanda can fill the table with bots:

- the adventure is copied first (see campagne.crea_prova): the real one stays
  untouched, and the test can be repeated as many times as wanted;
- the table is filled: alone (one phone each, up to five) or in teams (from
  three to twenty people), with some small children if we want to test them
  too. If the adventure has fewer characters than people, the missing ones
  are made on the spot with the rules of creazione.py, with no cost;
- the master is the real one (Claude, full or cheap), with the real tools;
- when it is the bots' turn, a small and cheap model (the cheap master's)
  writes the actions of everybody it waits for, in one call, as real players
  would write them on a phone; the dice the master asks for are rolled by the
  Locanda after a couple of seconds;
- the test stops by itself after a number of master turns, when the
  adventure ends, or when someone presses "Ferma i bot" on the TV. Then the
  Locanda writes the bill: master turns, cost of the master, cost of the
  bots (kept apart: they are not part of a real evening), cost per turn.

This module has only the rules: who sits where, who answers now, what to ask
the bot model and how to write the report. The network part (sending the
actions as if they came from the phones) is in main.py.
"""

import random
from datetime import datetime

from app import creazione, teams as squadre

MODES = ("single", "teams")
MAX_SINGLE = 5
TURN_CHOICES = (5, 10, 20, 40)
DEFAULT_TURNS = 10
# How long the bots "think" before answering, and before rolling a die asked
# by the master: enough to follow the game on the TV, not so much to get bored.
PAUSE_S = 3.0
ROLL_S = 2.0
# After this many master errors in a row the test stops: something is wrong.
MAX_ERRORS = 3
# The fallback action when the bot model does not answer: the test goes on.
FALLBACK = "Resto con il gruppo e mi guardo intorno con attenzione."

# Names for the characters made on the spot, when the adventure has fewer
# characters than people at the table.
NAMES = ["Arlo", "Bianca", "Cosimo", "Dalia", "Ettore", "Fiamma", "Gualtiero", "Iris", "Lapo", "Mirta",
         "Nemo", "Ortensia", "Pio", "Quirina", "Rocco", "Selva", "Tobia", "Ulma", "Vasco", "Zelda"]


def check(mode: str, people: int, children: int, turns: int) -> None:
    """The choices of a test, checked before spending anything."""
    if mode not in MODES:
        raise ValueError("Scegliete: un telefono a testa o a squadre.")
    if mode == "single" and not 1 <= people <= MAX_SINGLE:
        raise ValueError("Con un telefono a testa si gioca da uno a cinque.")
    if mode == "teams" and not squadre.MIN_PEOPLE <= people <= squadre.MAX_PEOPLE:
        raise ValueError("A squadre si gioca da tre a venti persone.")
    if not 0 <= children <= min(2 * squadre.MAX_TEAMS, people):
        raise ValueError("Troppi bambini per questo tavolo.")
    if turns not in TURN_CHOICES:
        raise ValueError("Numero di turni non previsto.")


def make_character(characters: dict, rng: random.Random) -> str:
    """A level one character made only with the rules (no API, no cost). Returns its key."""
    used = {p["nome"] for p in characters.values()}
    name = next((n for n in NAMES if n not in used), f"Viandante {len(characters) + 1}")
    sheet = creazione.scheda_di_base({
        "nome": name, "specie": rng.choice(list(creazione.SPECIE)),
        "classe": rng.choice(list(creazione.CLASSI)), "origine": rng.choice(list(creazione.ORIGINI)),
    })
    sheet["bot"] = True
    key = creazione.chiave_libera(name, characters)
    characters[key] = sheet
    return key


def seat(stanza, mode: str, people: int, children: int, rng: random.Random | None = None) -> None:
    """Fills the table: characters, players ("Bot 1"), teams and captains.

    The characters of the adventure come first, in their order; the missing
    ones are made on the spot. In teams the children go one per team, as a
    family would sit (a child with the parents), starting from the first team.
    """
    rng = rng or random.Random()
    keys = list(stanza.personaggi)[:people]
    while len(keys) < people:
        keys.append(make_character(stanza.personaggi, rng))
    for i, key in enumerate(keys, start=1):
        stanza.personaggi[key]["giocatore"] = f"Bot {i}"
        stanza.personaggi[key]["piccolo"] = False
    stanza.play_mode, stanza.partecipanti = mode, []
    if mode == "single":
        stanza.people, stanza.teams = None, []
        stanza.giocatori_attesi = people
        for key in keys:
            stanza.siede(key)
        for key in keys[:children]:
            stanza.personaggi[key]["piccolo"] = True
        return
    stanza.people = people
    stanza.teams = squadre.make(people)
    queue = iter(keys)
    for team in stanza.teams:
        for _ in range(team["posti"]):
            squadre.add_member(stanza.teams, team, next(queue))
    for i in range(children):
        team = stanza.teams[i % len(stanza.teams)]
        small = [k for k in team["membri"] if not stanza.personaggi[k]["piccolo"]]
        if small:
            stanza.personaggi[small[-1]]["piccolo"] = True
    for team in stanza.teams:
        squadre.draw_captain(team, rng)
        for key in team["membri"]:
            stanza.siede(key)


def who_answers(stanza, rng: random.Random | None = None) -> list[tuple[str, str]]:
    """Who must answer now: (the key the master waits for, the character who speaks).

    The key is a character ("brina") or, in teams, a team ("squadra:rossa"),
    spoken for by its captain. When the master waits for nobody in particular,
    or the first answer is enough, one of them answers, chosen at random.
    """
    rng = rng or random.Random()
    teams = stanza.play_mode == "teams"
    if stanza.attesi:
        waiting = [k for k in stanza.attesi if k not in stanza.hanno_scritto]
        if stanza.turn_mode == "first" and waiting:
            waiting = [rng.choice(waiting)]
    elif teams:
        waiting = [rng.choice([squadre.actor(t) for t in squadre.playing(stanza.teams)])]
    else:
        waiting = [rng.choice(stanza.chi_al_tavolo())]
    answers = []
    for key in waiting:
        if key.startswith("squadra:"):
            team = squadre.find(stanza.teams, key.split(":", 1)[1])
            if team and team["membri"]:
                answers.append((key, team["capogruppo"] or team["membri"][0]))
        elif key in stanza.personaggi:
            answers.append((key, key))
    return answers


INSTRUCTIONS = """Sei un simulatore di giocatori: servi a provare un'avventura di Dungeons and \
Dragons prima di giocarla davvero con persone vere. Il master e' un'altra intelligenza \
artificiale, e tu scrivi le azioni dei giocatori che lui sta aspettando.

Come scrivi:
- Per ogni giocatore in attesa scrivi l'azione come la scriverebbe una persona vera sul \
telefono: in italiano, in prima persona, una o due frasi brevi. A volte basta una parola.
- Rispondi a quello che il master ha appena chiesto o raccontato, e resta nella storia.
- Varia i caratteri: c'e' chi e' prudente, chi impulsivo, chi parla con i PNG, chi fa domande, \
chi scherza. Ogni tanto, circa una volta su dieci, un giocatore scrive qualcosa di poco chiaro \
o fuori tema, come succede al tavolo: serve a vedere come reagisce il master.
- I bambini piccoli scrivono pochissime parole, semplici, a volte buffe.
- Scrivi solo l'intenzione: niente esiti, niente numeri, niente tiri di dado, niente narrazione \
al posto del master.
- Quando risponde una squadra, scrive il suo capogruppo per tutta la squadra, e puo' dire cosa \
fanno anche gli altri membri.

Rispondi con un'azione per ognuno di quelli in attesa, nel campo azioni, usando in chi \
esattamente la chiave indicata."""


def schema(answers: list[tuple[str, str]]) -> dict:
    """The JSON the bot model must answer with: one action per key, keys from the list."""
    return {
        "type": "object",
        "properties": {"azioni": {"type": "array", "items": {
            "type": "object",
            "properties": {"chi": {"type": "string", "enum": [key for key, _ in answers]},
                           "testo": {"type": "string"}},
            "required": ["chi", "testo"], "additionalProperties": False}}},
        "required": ["azioni"], "additionalProperties": False,
    }


def request(stanza, answers: list[tuple[str, str]]) -> str:
    """What the bot model reads: the table, the last moments of the story, who must answer."""
    lines = ["# Al tavolo"]
    for key in stanza.chi_al_tavolo():
        p = stanza.personaggi[key]
        line = f"- {p['nome']}: {p.get('descrizione', '')}"
        team = squadre.team_of(stanza.teams, key) if stanza.play_mode == "teams" else None
        if team:
            line += f" {team['nome']}."
        if p.get("piccolo"):
            line += " Giocato da un bambino piccolo."
        lines.append(line)
    lines.append("\n# Gli ultimi momenti della partita")
    for voce in [v for v in stanza.diario if v.get("tipo") in ("master", "azione")][-6:]:
        who = "Master" if voce["tipo"] == "master" else voce.get("autore", "")
        lines.append(f"{who}: {voce.get('testo', '')}")
    lines.append("\n# Chi deve rispondere adesso")
    for key, speaker in answers:
        name = stanza.personaggi[speaker]["nome"]
        if key.startswith("squadra:"):
            lines.append(f"- chi={key}: {squadre.who(stanza.teams, stanza.personaggi, key)}, scrive {name}")
        else:
            lines.append(f"- chi={key}: {name}")
    return "\n".join(lines)


def actions(answer: dict, answers: list[tuple[str, str]]) -> dict[str, str]:
    """From the bot model's JSON to one text per key. Whoever is missing gets the fallback."""
    written = {}
    for item in answer.get("azioni", []) if isinstance(answer, dict) else []:
        text = str(item.get("testo", "")).strip()
        if item.get("chi") in dict(answers) and text:
            written.setdefault(item["chi"], text[:500])
    return {key: written.get(key, FALLBACK) for key, _ in answers}


def new_run(source_name: str, mode: str, people: int, children: int, turns: int, master: str, model: str,
            voice: str, empty_costs: dict, style: str = "variabile") -> dict:
    """The state of a test, kept in the room while it runs (not saved)."""
    return {"attivi": True, "sorgente": source_name, "modo": mode, "persone": people, "bambini": children,
            "max_turni": turns, "turni": 0, "errori": 0, "master": master, "modello": model, "voce": voice,
            "stile": style,
            "costi": empty_costs, "inizio": datetime.now().isoformat(timespec="seconds"), "fine": None}


def public(run: dict | None, master_costs: dict) -> dict | None:
    """What the screens show while the bots play: turn, limit and the bill so far."""
    if run is None:
        return None
    return {"attivi": run["attivi"], "turni": run["turni"], "max_turni": run["max_turni"],
            "modo": run["modo"], "persone": run["persone"], "fine": run["fine"],
            "dollari_master": round(master_costs.get("dollari", 0.0), 4),
            "dollari_bot": round(run["costi"].get("dollari", 0.0), 4)}


def report(run: dict, master_costs: dict, room_code: str) -> dict:
    """The bill of a finished test: one row of the history of the tests."""
    master_cost = round(master_costs.get("dollari", 0.0), 4)
    turns = run["turni"]
    per_turn = round(master_cost / turns, 4) if turns else 0.0
    return {
        "data": run["inizio"], "avventura": run["sorgente"], "codice": room_code,
        "modo": run["modo"], "persone": run["persone"], "bambini": run["bambini"],
        "master": run["master"], "modello": run["modello"], "voce": run["voce"],
        "stile": run.get("stile", "variabile"),
        "turni": turns, "chiamate_master": master_costs.get("chiamate", 0),
        "dollari_master": master_cost, "dollari_bot": round(run["costi"].get("dollari", 0.0), 4),
        "dollari_per_turno": per_turn, "dollari_ogni_dieci_turni": round(per_turn * 10, 2),
        "fine": run["fine"],
    }


def in_words(row: dict) -> str:
    """The report as one sentence, for the TV at the end of the test."""
    table = (f"{row['persone']} a squadre" if row["modo"] == "teams"
             else f"{row['persone']} con un telefono a testa")
    return (f"Prova finita ({row['fine']}). {row['turni']} turni del master, {table}. "
            f"Master: {row['dollari_master']:.2f} dollari, circa {row['dollari_per_turno']:.3f} a turno, "
            f"{row['dollari_ogni_dieci_turni']:.2f} ogni dieci turni. "
            f"Bot: {row['dollari_bot']:.3f} dollari, che in una partita vera non ci sono.")
