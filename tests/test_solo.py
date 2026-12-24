"""The solo game: the rules, the master that may be missing, the money and the doors."""

import asyncio
import json
import random
import time

import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import personal_shop, solo_game, solo_master, solo_routes, solo_store


class Dice:
    """Dice that fall as told, then in the middle."""
    def __init__(self, *numbers):
        self.numbers = list(numbers)

    def randint(self, low, high):
        return min(high, self.numbers.pop(0)) if self.numbers else (low + high) // 2


TOLD = {"story": "La piuma ride, a modo suo.", "pieraldo": "«Ah, ecco.»", "scene_done": False, "asked_help": False,
        "suggestions": [{"text": f"Provo la strada {i}", "approach": "arcano", "difficulty": "facile"} for i in range(3)]}


class Claude:
    """Answers what it is told to, by the shape of the question; keeps what it was asked."""
    def __init__(self, tell=TOLD, judge={"approach": "furtivita", "difficulty": "facile"}, cost=0.001):
        self.tell, self.judge, self.cost, self.asked = tell, judge, cost, []

    async def risposta_json(self, bill, model, instructions, content, schema, max_tokens, effort):
        self.asked.append((model, instructions, json.loads(content)))
        answer = self.tell if "story" in schema["properties"] else self.judge
        if isinstance(answer, Exception):
            raise answer
        if answer == "never":
            await asyncio.sleep(60)
        bill.costi["dollari"] += self.cost
        return answer


@pytest.fixture
def chapter():
    return solo_game.load_chapter()


@pytest.fixture
def game(chapter):
    return solo_game.new_game("Nives", chapter, solo_game.load_hero())


def play(game, chapter, choice=0, die=15, told=None, damage=()):
    solo_game.choose(game, chapter, game["step"], choice)
    if game["phase"] == solo_game.ROLLING:
        solo_game.roll(game, chapter, game["step"], Dice(die, *damage))
    solo_game.tell(game, chapter, told)


def last(game, who):
    return next(line["text"] for line in reversed(game["log"]) if line["who"] == who)


# The rules ----------------------------------------------------------------------

def test_the_chapter_is_whole(chapter):
    """A missing sentence would only be found by who reaches it."""
    for scene in chapter["scenes"]:
        assert len(scene["choices"]) == 3 and scene["face"] in solo_routes.FACES
        for choice in [*scene["choices"], scene["other"]]:
            assert choice["approach"] in [*solo_game.APPROACHES, solo_game.NO_ROLL]
            assert choice["difficulty"] in solo_game.DIFFICULTIES
            assert choice["success"]
            assert choice["approach"] == solo_game.NO_ROLL or choice["failure"]
        if scene.get("enemy"):
            assert scene["other"]["approach"] != solo_game.NO_ROLL and scene["closing_won"] and scene["closing_spent"]
    assert chapter["scenes"][-1]["promise"] and chapter["scenes"][-1]["opening_carried"]


@pytest.mark.parametrize("seed", range(150))
def test_the_chapter_always_ends_without_a_master(chapter, seed):
    rng = random.Random(seed)
    game = solo_game.new_game("Nives", chapter, solo_game.load_hero())
    for _ in range(20):
        if game["phase"] == solo_game.ENDED:
            break
        if rng.random() < 0.3:
            solo_game.choose(game, chapter, game["step"], words="Faccio una capriola")
        else:
            solo_game.choose(game, chapter, game["step"], rng.randrange(3))
        if game["phase"] == solo_game.JUDGING:
            solo_game.judge(game, chapter, None)
        if game["phase"] == solo_game.ROLLING:
            solo_game.roll(game, chapter, game["step"], rng)
        solo_game.tell(game, chapter, None)
        assert game["hero"]["pf"] > 0 or game["carried"]
    assert game["phase"] == solo_game.ENDED and game["promise"] and game["xp"] == 100
    assert game["hero"]["pe"] == 100 and all(line["text"] for line in game["log"])


def test_the_bonus_comes_from_the_sheet():
    hero = solo_game.load_hero()
    assert solo_game.bonus(hero, "spada") == 5       # Intelligence and training
    assert solo_game.bonus(hero, "atletica") == 1    # weak, but he was a soldier
    assert solo_game.bonus(hero, "percezione") == 1


def test_a_twenty_works_and_a_one_does_not(game, chapter):
    solo_game.choose(game, chapter, 0, 1)
    solo_game.roll(game, chapter, 1, Dice(1))
    assert not game["action"]["facts"]["success"]
    for die, success in ((20, True), (2, False), (3, True)):   # Arcano, easy: 8 with +5
        again = solo_game.new_game("Nives", chapter, solo_game.load_hero())
        solo_game.choose(again, chapter, 0, 1)
        solo_game.roll(again, chapter, 1, Dice(die))
        assert again["action"]["facts"]["success"] is success


def test_a_late_or_double_tap_does_nothing(game, chapter):
    solo_game.choose(game, chapter, 0, 1)
    before = json.dumps(game)
    for tap in (lambda: solo_game.choose(game, chapter, 0, 1), lambda: solo_game.roll(game, chapter, 0)):
        with pytest.raises(ValueError):
            tap()
    assert json.dumps(game) == before


def test_the_master_can_keep_a_scene_open_but_not_forever(game, chapter):
    for _ in range(2):
        play(game, chapter, 0, told=TOLD)
        assert game["scene"] == 0 and game["suggestions"][0]["text"] == "Provo la strada 0"
    play(game, chapter, 0, told=TOLD)
    assert game["scene"] == 1 and game["suggestions"][0]["id"] == "tracce"


def to_the_fight(game, chapter):
    solo_game._enter(game, chapter, 3)


def test_only_the_numbers_end_a_fight(game, chapter):
    to_the_fight(game, chapter)
    play(game, chapter, told={**TOLD, "scene_done": True, "suggestions": []})
    assert game["scene"] == 3 and game["strength"] == 2 and len(game["suggestions"]) == 3
    play(game, chapter, die=20)   # a 20 is worth two
    assert game["scene"] == 4 and chapter["scenes"][3]["closing_won"] in [line["text"] for line in game["log"]]


def test_the_feather_lifts_him_once_then_pieraldo_carries_him(game, chapter):
    to_the_fight(game, chapter)
    game["hero"]["pf"] = 2
    play(game, chapter, die=2, damage=(4,))
    assert game["hero"]["pf"] == 4 and not game["feather"] and last(game, "event") == chapter["feather_event"]
    play(game, chapter, die=2, damage=(4,))
    assert game["carried"] and game["scene"] == 4 and last(game, "event") == chapter["carried_event"]
    assert chapter["scenes"][4]["opening_carried"] == last(game, "story")
    play(game, chapter)
    assert game["phase"] == solo_game.ENDED and chapter["ending_carried"] in [line["text"] for line in game["log"]]


def test_a_bramble_never_knocks_him_down(game, chapter):
    solo_game._enter(game, chapter, 1)
    game["hero"]["pf"] = 1
    play(game, chapter, die=2, damage=(4,))
    assert game["hero"]["pf"] == 1 and game["feather"]


def test_asking_for_help_is_remembered(game, chapter):
    solo_game._enter(game, chapter, 1)
    play(game, chapter, 2)
    assert game["asked_help"]


def test_nothing_is_free_in_a_fight(game, chapter):
    to_the_fight(game, chapter)
    solo_game.choose(game, chapter, 0, words="Aspetto")
    solo_game.judge(game, chapter, {"approach": "nessuno", "difficulty": "facile"})
    assert game["phase"] == solo_game.ROLLING


def test_a_strange_answer_of_the_master_is_not_used():
    assert solo_master.clean(None) is None
    assert solo_master.clean({**TOLD, "story": " "}) is None
    assert solo_master.clean({**TOLD, "story": "a" * 2000}) is None
    assert solo_master.clean(TOLD)["pieraldo"] == "Ah, ecco."


# The doors -------------------------------------------------------------------------

@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("LOCANDA_PAROLA_DORDINE", raising=False)
    with TestClient(server.app) as c:
        yield c


def evening(client, **request):
    return client.post("/api/solo-serate", json={"name": "Pranzo", **request}).json()["sessions"][0]["code"]


def start(client, code, player="Nives"):
    answer = client.post(f"/api/solo/{code}/partite", json={"player": player})
    assert answer.status_code == 200, answer.text
    return f"/api/solo/{code}/partite/{answer.json()['id']}"


def settled(client, where):
    for _ in range(300):
        state = client.get(where).json()
        if state["phase"] not in ("judging", "telling"):
            return state
        time.sleep(0.01)
    raise AssertionError("the master never finished")


def act(client, where, **move):
    step = client.get(where).json()["step"]
    answer = client.post(f"{where}/azione", json={"step": step, **move})
    assert answer.status_code == 200, answer.text
    state = settled(client, where)
    if state["phase"] == "rolling":
        assert client.post(f"{where}/tiro", json={"step": state["step"]}).status_code == 200
        state = settled(client, where)
    return state


def test_a_whole_game_without_claude(client):
    where = start(client, evening(client))
    for _ in range(12):
        state = act(client, where, choice=0)
        if state["phase"] == "ended":
            break
    assert state["phase"] == "ended" and state["xp"] == 100


def test_own_words_with_claude(client, monkeypatch):
    claude = Claude()
    monkeypatch.setattr(server, "master", claude)
    code = evening(client)
    where = start(client, code)
    state = act(client, where, words="Striscio dietro la piuma")
    assert [line["text"] for line in state["log"] if line["who"] == "roll"] == ["Furtività"]
    assert state["suggestions"] == ["Provo la strada 0", "Provo la strada 1", "Provo la strada 2"]
    assert claude.asked[0][2]["azione_del_giocatore"] == "Striscio dietro la piuma"
    assert "riuscito" in claude.asked[1][2]["esito"] and len(claude.asked) == 2
    assert claude.asked[0][0] == server.MODELLI["economico"]
    assert solo_store.session(code)["spent"] == pytest.approx(0.002)


@pytest.mark.parametrize("broken", [RuntimeError("no"), {**TOLD, "story": ""}])
def test_the_story_goes_on_if_claude_breaks(client, monkeypatch, broken):
    monkeypatch.setattr(server, "master", Claude(tell=broken))
    state = act(client, start(client, evening(client)), choice=0)
    assert state["phase"] == "choosing" and state["scene"] == 2


def test_a_slow_claude_is_left_behind_and_paid(client, monkeypatch):
    monkeypatch.setattr(server, "master", Claude(tell="never"))
    monkeypatch.setitem(solo_routes.SECONDS, "economico", 0.05)
    code = evening(client)
    assert act(client, start(client, code), choice=0)["scene"] == 2
    assert solo_store.session(code)["spent"] == pytest.approx(solo_routes.RESERVE["economico"])


def test_the_limit_holds_and_the_story_does_not_stop(client, monkeypatch):
    claude = Claude(cost=0.09)
    monkeypatch.setattr(server, "master", claude)
    code = evening(client, limit=0.5, master="pieno")
    for player in ("Nives", "Tullio", "Ada"):
        where = start(client, code, player)
        for _ in range(4):
            assert act(client, where, choice=0)["phase"] == "choosing"
    assert len(claude.asked) == 5 and solo_store.session(code)["spent"] <= 0.5
    assert claude.asked[0][0] == server.MODELLI["pieno"]


def test_an_interrupted_game_starts_again(client, chapter):
    code = evening(client)
    where = start(client, code)
    key = where.split("/")[-1]
    game = solo_store.load(key)
    solo_game.choose(game, chapter, 0, 0)
    solo_game.roll(game, chapter, 1, Dice(15))
    solo_store.save(key, game)   # and here the server stops
    assert settled(client, where)["scene"] == 2


def test_everybody_has_their_own_game(client):
    code = evening(client)
    where = start(client, code)
    start(client, code, "Tullio")
    assert {g["player"] for g in client.get(f"/api/solo/{code}").json()["games"]} == {"Nives", "Tullio"}
    other = TestClient(server.app)
    assert other.get(f"/api/solo/{code}").json()["games"] == []
    assert other.get(where).status_code == 404
    assert other.post(f"{where}/azione", json={"step": 0, "choice": 0}).status_code == 404
    assert client.get(where.replace(code, evening(client))).status_code == 404


def test_a_double_tap_is_told_so(client):
    where = start(client, evening(client))
    move = {"step": 0, "choice": 0}
    assert client.post(f"{where}/azione", json=move).status_code == 200
    assert client.post(f"{where}/azione", json=move).status_code == 409


def test_a_closed_evening_spends_nothing_and_lets_finish(client, monkeypatch):
    claude = Claude()
    monkeypatch.setattr(server, "master", claude)
    code = evening(client)
    where = start(client, code)
    client.post(f"/api/solo-serate/{code}", json={"open": False})
    assert client.post(f"/api/solo/{code}/partite", json={"player": "Ada"}).status_code == 409
    assert act(client, where, choice=0)["scene"] == 2 and not claude.asked


def test_the_password_guards_the_keeper_only(client, monkeypatch):
    code = evening(client)
    monkeypatch.setenv("LOCANDA_PAROLA_DORDINE", "segreta")
    assert client.get("/solo", follow_redirects=False).status_code == 303
    for method, path in (("GET", ""), ("POST", ""), ("POST", f"/{code}"), ("GET", f"/{code}/qr")):
        assert client.request(method, f"/api/solo-serate{path}", json={}).status_code == 401
    assert client.get(f"/solo/{code}").status_code == 200
    assert client.get(f"/api/solo/{code}").status_code == 200
    assert client.get(f"/api/solo/{code}/volti/locandiere").headers["content-type"] == "image/jpeg"
    assert client.get("/api/solo/0000000000000000").status_code == 404


def test_the_atelier_does_not_show_it(client, monkeypatch):
    code = evening(client)
    monkeypatch.setitem(personal_shop.addresses, "atelier.example.com", "anna")
    assert client.get(f"/api/solo/{code}", headers={"host": "atelier.example.com"}).status_code == 404


def test_a_portrait_put_in_the_folder_is_shown(client):
    code = evening(client)
    assert client.get(f"/api/solo/{code}").json()["hero"]["face"] is False
    (solo_store.root() / "andiboh.png").write_bytes(b"image")
    assert client.get(f"/api/solo/{code}/volti/andiboh").content == b"image"
