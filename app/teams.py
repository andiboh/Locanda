"""Playing in teams: up to twenty people around one table, with few phones.

With many people (a family lunch) not everybody has a phone, and twenty
voices at once would drown the master. So the people are split into teams:

- before the game the TV says how many people are playing, from three to
  twenty;
- the program makes the teams: at most four people each (a fixed rule), and
  as few teams as possible, never more than five. Thirteen people become four
  teams, one of four and three of three;
- or the TV draws the teams: Andrea writes everybody's name, one line per
  group of people who must stay together (a small child with a parent), and
  the program draws the teams keeping each group whole;
- every team has one phone. The people of the team pass it around once to add
  themselves: their name and their character. Then the team says it is ready
  and the master draws a captain at random, who keeps the phone and speaks
  for the team;
- the master speaks to the teams by name. Sometimes he asks one person
  directly, and that person answers through the team phone.

This module has only the rules, with no network and no screens: who is in
which team, how many seats, the captain, and what the master must know.
"""

import math
import random

MAX_PER_TEAM = 4      # the fixed rule: never more than four people in a team
MAX_TEAMS = 5
MIN_PEOPLE, MAX_PEOPLE = 3, MAX_PER_TEAM * MAX_TEAMS

# The teams have colours: easy to say aloud and to see on the TV.
COLOURS = [
    ("rossa", "Squadra Rossa", "#c0392b"),
    ("blu", "Squadra Blu", "#2e6fb5"),
    ("verde", "Squadra Verde", "#2f8a4c"),
    ("gialla", "Squadra Gialla", "#d4a017"),
    ("viola", "Squadra Viola", "#7d4fa8"),
]

# How long the master waits for an answer before going on (0: forever).
ANSWER_TIMES = (0, 60, 120, 180)
DEFAULT_ANSWER_SECONDS = 120


def sizes(people: int) -> list[int]:
    """How many people in each team: as few teams as possible, as even as possible.

    sizes(13) == [4, 3, 3, 3]: thirteen people need at least four teams (three
    teams of four make only twelve), and the remainder goes to the first ones.
    """
    if not MIN_PEOPLE <= people <= MAX_PEOPLE:
        raise ValueError("Si gioca a squadre da tre a venti persone.")
    count = math.ceil(people / MAX_PER_TEAM)
    base, extra = divmod(people, count)
    return [base + 1 if i < extra else base for i in range(count)]


def make(people: int, old: list[dict] | None = None) -> list[dict]:
    """The teams for that many people. With old teams, whoever had joined stays.

    If the number changes after some people have already added themselves, a
    team that still exists keeps its members (up to its new seats); the others
    must add themselves again.
    """
    previous = {t["id"]: t for t in old or []}
    teams = []
    for (team_id, name, colour), seats in zip(COLOURS, sizes(people)):
        team = {"id": team_id, "nome": name, "colore": colour, "posti": seats,
                "membri": [], "capogruppo": None, "pronta": False}
        if team_id in previous:
            team["membri"] = previous[team_id]["membri"][:MAX_PER_TEAM]
        teams.append(team)
    return teams


def draw(groups: list[list[str]], rng: random.Random | None = None) -> list[dict]:
    """The teams drawn at random from the names, keeping each group together.

    groups: [["Andrea"], ["Lucia", "Marco", "Sofia"], ...]: a group is a few
    people who must be in the same team (a small child with the parents).
    Each team gets "persone", the names drawn for it, and "posti" as many.

    The bigger groups are placed first, each in the team with the most room
    left (ties broken at random): so the teams come out as even as possible.
    If the groups do not fit (five groups of three in four teams of four
    seats), one more team is opened, up to five.
    """
    rng = rng or random
    groups = [[n for n in g if n] for g in groups]
    groups = [g for g in groups if g]
    if any(len(g) > MAX_PER_TEAM for g in groups):
        raise ValueError("Un gruppo che sta insieme ha al massimo quattro persone.")
    people = sum(len(g) for g in groups)
    every_name = [n.casefold() for g in groups for n in g]
    if len(set(every_name)) != len(every_name):
        raise ValueError("Ci sono due nomi uguali: aggiungete una lettera per distinguerli.")
    count = len(sizes(people))           # raises if fewer than three or more than twenty
    order = groups[:]
    rng.shuffle(order)                   # random among the groups of the same size...
    order.sort(key=len, reverse=True)    # ...but the big ones first (the sort is stable)
    for count in range(count, MAX_TEAMS + 1):
        seats: list[list[str]] = [[] for _ in range(count)]
        for group in order:
            room = max(MAX_PER_TEAM - len(s) for s in seats)
            if room < len(group):
                break
            best = [s for s in seats if MAX_PER_TEAM - len(s) == room]
            rng.choice(best).extend(group)
        else:
            break
    else:
        raise ValueError("Questi gruppi non entrano in cinque squadre da quattro: provate a dividere un gruppo.")
    seats = [s for s in seats if s]
    rng.shuffle(seats)                   # which colour each team gets is random too
    teams = []
    for (team_id, name, colour), names in zip(COLOURS, seats):
        teams.append({"id": team_id, "nome": name, "colore": colour, "posti": len(names),
                      "persone": names, "membri": [], "capogruppo": None, "pronta": False})
    return teams


def actor(team: dict) -> str:
    """How a team appears among the ones the master is waiting for."""
    return f"squadra:{team['id']}"


def find(teams: list[dict], team_id: str) -> dict | None:
    return next((t for t in teams if t["id"] == team_id), None)


def team_of(teams: list[dict], character: str) -> dict | None:
    return next((t for t in teams if character in t["membri"]), None)


def add_member(teams: list[dict], team: dict, character: str) -> None:
    if team_of(teams, character) is not None:
        raise ValueError("Questo personaggio è già in una squadra.")
    if len(team["membri"]) >= MAX_PER_TEAM:
        raise ValueError("Una squadra ha al massimo quattro persone.")
    team["membri"].append(character)
    team["pronta"] = False


def remove_member(team: dict, character: str) -> None:
    if character in team["membri"]:
        team["membri"].remove(character)
        team["pronta"] = False
        if team["capogruppo"] == character:
            team["capogruppo"] = None


def draw_captain(team: dict, rng: random.Random | None = None) -> str:
    """The master picks the captain at random among the members."""
    if not team["membri"]:
        raise ValueError("La squadra è vuota.")
    team["capogruppo"] = (rng or random).choice(team["membri"])
    team["pronta"] = True
    return team["capogruppo"]


def playing(teams: list[dict]) -> list[dict]:
    return [t for t in teams if t["membri"]]


def names(teams: list[dict]) -> dict[str, str]:
    """From the team name to its actor key, for the "Tocca a" line."""
    return {t["nome"]: actor(t) for t in playing(teams)}


def who(teams: list[dict], characters: dict, key: str) -> str:
    """A key the master is waiting for, in words: a team name or a character name."""
    if key.startswith("squadra:"):
        team = find(teams, key.split(":", 1)[1])
        return team["nome"] if team else key
    return characters.get(key, {}).get("nome", key)


def person(character: dict) -> str:
    """"Lucia con Fosco, bambina piccola": who plays which character."""
    text = character["nome"]
    if character.get("giocatore"):
        text = f"{character['giocatore']} con {character['nome']}"
    if character.get("piccolo"):
        text += ", che è piccolo o piccola"
    return text


TEAM_RULES = """Come si gioca a squadre:
- Ogni squadra ha un solo telefono, tenuto dal capogruppo, che scrive per tutta la squadra. \
Le azioni ti arrivano come "Squadra Rossa, parla Nome: azione".
- Rivolgiti alle squadre per nome. Nella riga finale scrivi "Tocca a: Squadra Rossa" per una \
squadra sola, "Tocca a: tutte le squadre" quando ognuna deve dire cosa fa per conto suo, oppure \
"Tocca a: la prima squadra che risponde" per le scelte di tutto il gruppo, per esempio dove andare.
- Ogni tanto chiedi direttamente a un singolo personaggio, scrivendo il suo nome nella riga \
Tocca a: risponde lui o lei dal telefono della squadra. Fallo soprattutto con chi parla poco.
- Chiedi i tiri al personaggio che agisce, scelto tra i membri della squadra.
- Adatta la storia al numero di squadre: ogni squadra deve avere un compito suo e i suoi momenti \
di gloria. Nelle scene grandi dai a ogni squadra una parte diversa, per esempio chi esplora, chi \
parla e chi difende, poi riuniscile per il finale. Con molte squadre tieni le risposte brevi e fai \
girare i riflettori.
- In combattimento fai agire una squadra alla volta.
- Se una squadra non risponde in tempo, il messaggio te lo dice: decidi tu qualcosa di prudente \
per lei, senza punirla, e vai avanti."""

CHILDREN_RULES = """Al tavolo giocano anche bambini piccoli: {who}. Niente scene spaventose o \
crudeli: i cattivi sono buffi o si possono convincere, e nessuno si fa male davvero. Dai loro \
momenti tutti per loro, con domande semplici a cui si risponde con una parola o un gesto, e \
scelte vere che cambiano la storia. Per i loro tiri usa classi difficolta' basse. Spesso parlano \
a voce o scrivono poche parole: accogli quello che dicono, anche se e' breve o fuori tema, e \
trasformalo in qualcosa di bello."""


def for_master(teams: list[dict], characters: dict) -> str:
    """The part of the master's instructions about the teams."""
    team_list = playing(teams)
    if not team_list:
        return ""
    people = sum(len(t["membri"]) for t in team_list)
    lines = [f"Al tavolo ci sono {people} persone, divise in {len(team_list)} squadre."]
    for t in team_list:
        members = [person(characters[k]) for k in t["membri"] if k in characters]
        captain = characters.get(t["capogruppo"] or "", {}).get("nome")
        line = f"{t['nome']}: " + "; ".join(members) + "."
        if captain:
            line += f" Capogruppo: {captain}."
        lines.append(line)
    return "\n".join(lines) + "\n\n" + TEAM_RULES


def children(characters: dict, at_table: list[str]) -> str:
    """The part of the master's instructions about small children, if any play."""
    small = [person(characters[k]).replace(", che è piccolo o piccola", "")
             for k in at_table if characters.get(k, {}).get("piccolo")]
    return CHILDREN_RULES.format(who=", ".join(small)) if small else ""
