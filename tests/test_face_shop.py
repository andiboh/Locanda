"""The Bottega dei Volti: questions, portraits, the common limit and the door."""

import asyncio
import base64
import time

import httpx
import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import face_shop, portraits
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


def new(client, limit=10):
    return client.post("/api/botteghe", json={"name": "Pranzo", "limit": limit}).json()["code"]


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
    monkeypatch.setattr(face_shop, "CLAUDE_SECONDS", 0.01)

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
    left_behind = face_shop.start(code, "Miryam", "zero")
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
