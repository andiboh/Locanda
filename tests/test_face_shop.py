"""The Bottega dei Volti: questions, portraits, the common limit and the door."""

import asyncio
import base64
import time

import httpx
import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import face_ideas, face_shop, portraits
from tests.test_portraits import image_answer

PHOTO = {"tipo": "image/jpeg", "dati": "data:image/jpeg;base64," + base64.b64encode(b"photo").decode()}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "prova")
    monkeypatch.delenv("LOCANDA_PAROLA_DORDINE", raising=False)
    with TestClient(server.app) as c:
        yield c


@pytest.fixture
def google(monkeypatch):
    """Gemini that draws at once; `sent` keeps the requests, `answers` can change the outcome."""
    class Google:
        sent, answers = [], []

    async def ask(body):
        Google.sent.append(body)
        outcome = Google.answers.pop(0) if Google.answers else httpx.Response(200, json=image_answer(b"drawn"))
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    Google.sent, Google.answers = [], []
    monkeypatch.setattr(portraits, "ask_google", ask)
    return Google


class Claude:
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    async def risposta_json(self, bill, model, instructions, content, schema, max_tokens, effort):
        self.asked.append(content)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        bill.costi["dollari"] += 0.001
        return answer


def new(client, limit=10, person="Andrea"):
    code = client.post("/api/botteghe", json={"name": "Pranzo", "limit": limit}).json()["code"]
    if person:
        assert say(client, code, person).status_code == 200
    return code


def say(client, code, name):
    return client.post(f"/api/bottega/{code}/persona", json={"name": name})


def shop(client, code):
    return client.get(f"/api/bottega/{code}").json()


def wait(client, code, key):
    for _ in range(200):
        found = next(p for p in client.get(f"/api/bottega/{code}").json()["portraits"] if p["id"] == key)
        if found["state"] != "waiting":
            return found
        time.sleep(0.01)
    raise AssertionError("the portrait never ended")


def order(client, code, **request):
    return client.post(f"/api/bottega/{code}/ritratti", json={"name": "Andrea", **request})


def options(text):
    return [{"emoji": "🥖", "text": f"{text} {i}"} for i in range(3)]


def test_from_the_questions_to_the_wall(client, google, monkeypatch):
    claude = Claude({"mood": options("umore"), "detail": options("oggetto")},
                    {"title": "Il forno volante", "line": "Impasta nuvole.", "description": "A baker with a flying oven."})
    monkeypatch.setattr(server, "master", claude)
    code = new(client)
    first = client.get(f"/api/bottega/{code}/domanda").json()
    assert first["key"] == "role" and len(first["options"]) == 3
    questions = client.post(f"/api/bottega/{code}/domande", json={"role": "Fornaio"}).json()["questions"]
    assert [q["key"] for q in questions] == ["mood", "detail"]
    assert questions[1]["options"][0]["text"] == "oggetto 0" and "Fornaio" in claude.asked[0]

    key = order(client, code, source="foto", image=PHOTO, answers={"role": "Fornaio"}).json()["id"]
    done = wait(client, code, key)
    assert (done["state"], done["title"]) == ("ready", "Il forno volante")
    parts = google.sent[0]["contents"][0]["parts"]
    assert "flying oven" in parts[0]["text"] and face_shop.FROM_PHOTO[:30] in parts[0]["text"]
    assert base64.b64decode(parts[1]["inline_data"]["data"]) == b"photo"
    assert client.get(f"/api/bottega/{code}/ritratti/{key}").content == b"drawn"
    # The photo is nowhere on disk, and the bill counts Google and Claude.
    assert all(b"photo" != f.read_bytes() for f in face_shop.folder(code).iterdir())
    assert face_shop.read(code)["spent"] == pytest.approx(face_shop.portrait_cost() + 0.002)


def test_without_claude_the_shop_goes_on(client, google, monkeypatch):
    # An expired key: every call fails.
    monkeypatch.setattr(server, "master", Claude(RuntimeError("401"), RuntimeError("401")))
    code = new(client)
    questions = client.post(f"/api/bottega/{code}/domande", json={"role": "Fornaio"}).json()["questions"]
    assert all(len(q["options"]) == 3 for q in questions)
    # "Mostramelo tu" at the first question: no answers at all.
    done = wait(client, code, order(client, code).json()["id"])
    assert done["state"] == "ready" and done["title"]


def test_a_slow_claude_does_not_keep_people_waiting(monkeypatch):
    monkeypatch.setattr(face_ideas, "CLAUDE_SECONDS", 0.01)

    async def slow(*_):
        await asyncio.sleep(5)
    questions = asyncio.run(face_shop.next_questions("Fornaio", slow))
    assert len(questions[0]["options"]) == 3


def test_a_drawing_is_kept_and_needs_no_questions(client, google, monkeypatch):
    claude = Claude()
    monkeypatch.setattr(server, "master", claude)
    code = new(client)
    assert order(client, code, source="disegno").status_code == 422
    assert wait(client, code, order(client, code, source="disegno", image=PHOTO).json()["id"])["state"] == "ready"
    assert "drawing of this character" in google.sent[0]["contents"][0]["parts"][0]["text"] and not claude.asked


def test_the_limit_is_for_everybody_together(client, google):
    code = new(client, limit=0.5)
    left = client.get(f"/api/bottega/{code}").json()["left"]
    assert left == 6
    answers = [order(client, code) for _ in range(left + 2)]
    assert [a.status_code for a in answers] == [200] * left + [409, 409]
    for answer in answers[:left]:
        wait(client, code, answer.json()["id"])
    assert len(google.sent) == left and face_shop.read(code)["spent"] <= 0.5


def test_money_comes_back_only_if_nothing_was_drawn(client, google):
    code = new(client)
    refused = httpx.Response(500, json={})
    lost = portraits.PortraitError("Google non risponde")
    lost.__cause__ = httpx.ReadTimeout("late")
    unreachable = portraits.PortraitError("Google non risponde")
    unreachable.__cause__ = httpx.ConnectError("no line")
    for outcome, spent in ((refused, 0), (unreachable, 0), (lost, face_shop.portrait_cost())):
        google.answers.append(outcome)
        assert wait(client, code, order(client, code).json()["id"])["state"] == "failed"
        assert face_shop.read(code)["spent"] == pytest.approx(spent)


def test_the_code_opens_the_shop_and_nothing_else(client, google, monkeypatch):
    code = new(client)
    monkeypatch.setenv("LOCANDA_PAROLA_DORDINE", "segreta")
    assert client.get(f"/bottega/{code}").status_code == 200
    assert client.get(f"/api/bottega/{code}").status_code == 200
    assert "locanda_accesso" not in client.cookies
    for path in ("/api/botteghe", f"/api/botteghe/{code}/qr", "/api/campagne"):
        assert client.get(path).status_code == 401
    assert client.post("/api/botteghe", json={}).status_code == 401
    assert client.post(f"/api/botteghe/{code}", json={"open": True}).status_code == 401
    assert client.get("/bottega", follow_redirects=False).status_code == 303
    for wrong in ("0" * 16, "nemo", "..%2F_pixel"):
        assert client.get(f"/api/bottega/{wrong}").status_code == 404


def test_closing_removing_and_restarting(client, google):
    code = new(client)
    key = order(client, code).json()["id"]
    wait(client, code, key)
    client.post(f"/api/botteghe/{code}", json={"open": False})
    assert order(client, code).status_code == 409
    assert client.get(f"/api/bottega/{code}/ritratti/{key}").status_code == 200   # still there to be saved
    assert client.delete(f"/api/botteghe/{code}/{key}").status_code == 200
    assert client.get(f"/api/bottega/{code}/ritratti/{key}").status_code == 404

    face_shop.set_open(code, True)
    left_behind = face_shop.start(code, "Miryam", "zero", "someone")
    face_shop.recover()
    assert face_shop.read(code)["portraits"][left_behind]["state"] == "failed"


def test_qr_and_host_page(client, google, monkeypatch):
    addresses = []
    make_qr = server.immagine_qr
    monkeypatch.setattr(server, "immagine_qr", lambda a: addresses.append(a) or make_qr(a))
    code = new(client)
    assert client.get(f"/api/botteghe/{code}/qr").headers["content-type"] == "image/svg+xml"
    assert addresses == [f"http://testserver/bottega/{code}"]
    assert client.get("/bottega").status_code == 200
    assert client.get("/api/botteghe").json()["sessions"][0]["left"] == 124


def test_everybody_has_their_own_wall(client, google):
    code = new(client, person=None)
    assert shop(client, code)["person"] is None and order(client, code).status_code == 409
    assert say(client, code, "   ").status_code == 422
    assert "httponly" in say(client, code, "Pieraldo").headers["set-cookie"].lower()
    pieraldo = shop(client, code)["person"]
    first = order(client, code, name="").json()["id"]
    assert wait(client, code, first)["name"] == "Pieraldo"

    # The tablet goes to somebody else: an empty wall, and the image of the other is not theirs.
    say(client, code, "Franco")
    assert shop(client, code)["portraits"] == [] and len(shop(client, code)["people"]) == 2
    assert client.get(f"/api/bottega/{code}/ritratti/{first}").status_code == 404
    # Back again, by touching the name or by writing it: the same person, the same wall.
    for who in ({"id": pieraldo["id"]}, {"name": "pieraldo"}):
        client.post(f"/api/bottega/{code}/persona", json=who)
        assert [p["id"] for p in shop(client, code)["portraits"]] == [first]
    # The host sees everything.
    assert [p["id"] for p in client.get(f"/api/botteghe/{code}/ritratti").json()["portraits"]] == [first]
    assert client.get(f"/api/botteghe/{code}/ritratti/{first}").content == b"drawn"

    # The same evening from another phone: same name, but another person.
    phone = TestClient(server.app)
    assert say(phone, code, "Pieraldo").json()["id"] != pieraldo["id"]
    assert shop(phone, code)["portraits"] == []
    assert phone.post(f"/api/bottega/{code}/persona", json={"id": pieraldo["id"]}).status_code == 404
    assert phone.post(f"/api/bottega/{code}/ritratti/{first}/nome", json={"name": "Mio"}).status_code == 404
    # A cookie made up by somebody opens nothing.
    assert client.get(f"/api/bottega/{code}", headers={"cookie": "bottega_dispositivo=x"}).json()["person"] is None


def test_the_wall_follows_the_person_to_the_next_session(client, google):
    first = new(client)
    key = order(client, first).json()["id"]
    wait(client, first, key)
    second = client.post("/api/botteghe", json={"name": "Cena"}).json()["code"]
    assert [p["id"] for p in shop(client, second)["portraits"]] == [key]
    assert client.get(f"/api/bottega/{second}/ritratti/{key}").content == b"drawn"


def test_changing_name_keeps_the_wall(client, google):
    code = new(client, person="test")
    keys = [order(client, code, name=name).json()["id"] for name in ("test", "Capitan Biscotto")]
    for key in keys:
        wait(client, code, key)
    assert client.post(f"/api/bottega/{code}/persona/nome", json={"name": " andiboh "}).json()["name"] == "andiboh"
    names = {p["id"]: p["name"] for p in shop(client, code)["portraits"]}
    assert names == {keys[0]: "andiboh", keys[1]: "Capitan Biscotto"}
    client.post(f"/api/bottega/{code}/ritratti/{keys[1]}/nome", json={"name": "Capitan Torta"})
    assert shop(client, code)["portraits"][0]["name"] == "Capitan Torta"


def test_portraits_from_before_the_names_can_be_claimed_once(client, google):
    code = new(client)
    key = order(client, code).json()["id"]
    wait(client, code, key)
    session = face_shop.read(code)
    del session["portraits"][key]["person"]
    face_shop.write(session)
    state = shop(client, code)
    assert state["portraits"] == [] and [p["id"] for p in state["unclaimed"]] == [key]
    assert client.get(f"/api/bottega/{code}/ritratti/{key}").status_code == 200
    assert client.post(f"/api/bottega/{code}/ritratti/{key}/nome", json={"name": "Mio"}).status_code == 404
    assert client.post(f"/api/bottega/{code}/ritratti/{key}/mio").status_code == 200
    assert [p["id"] for p in shop(client, code)["portraits"]] == [key]
    say(client, code, "Franco")
    assert shop(client, code)["unclaimed"] == []
    assert client.post(f"/api/bottega/{code}/ritratti/{key}/mio").status_code == 404


def test_drafts_and_new_attempts(client, google):
    code = new(client)
    drafts = lambda: {p["id"]: p["draft"] for p in shop(client, code)["portraits"]}
    first = order(client, code).json()["id"]
    wait(client, code, first)
    assert drafts() == {first: False}
    for draft in (True, False):
        assert client.post(f"/api/bottega/{code}/ritratti/{first}/bozza", json={"draft": draft}).json() == {"draft": draft}
        assert drafts() == {first: draft}

    # Made again, but Google fails: the old one keeps its place. Then it works, and it steps aside.
    google.answers.append(httpx.Response(500, json={}))
    lost = order(client, code, replaces=first).json()["id"]
    assert wait(client, code, lost)["state"] == "failed" and drafts()[first] is False
    second = order(client, code, replaces=first).json()["id"]
    wait(client, code, second)
    assert drafts()[first] is True and drafts()[second] is False

    # Nobody moves the portraits of somebody else, not even by "making them again".
    say(client, code, "Franco")
    assert client.post(f"/api/bottega/{code}/ritratti/{second}/bozza", json={"draft": True}).status_code == 404
    assert wait(client, code, order(client, code, replaces=second).json()["id"])["state"] == "ready"
    say(client, code, "Andrea")
    assert drafts()[second] is False
