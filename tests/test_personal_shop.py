"""The personal shops: the key, the memory, the decoration, the money and the separate address."""

import json
import re
import sqlite3

import pytest
from starlette.websockets import WebSocketDisconnect

import app.main as server
from app import face_shop, personal_shop, portraits
from tests.test_face_shop import PHOTO, Claude, client, google, options  # noqa: F401 (fixtures)

PASSWORD = "stella-marina"
SHOP = "/api/di/anna"


@pytest.fixture(autouse=True)
def clean_doors():
    personal_shop.addresses.clear()
    personal_shop._wrong.clear()


@pytest.fixture
def shop(client):  # noqa: F811
    """Anna's shop, entered and with the memory on."""
    made = client.post("/api/personali", json={"owner": "Anna", "keeper": "Bruno", "password": PASSWORD, "limit": 5})
    assert made.status_code == 200, made.text
    assert client.post(f"{SHOP}/entra", json={"password": PASSWORD}).status_code == 200
    client.post(f"{SHOP}/benvenuto", json={"on": True})
    return client


def trail(role="Chi legge le stelle", how="choice"):
    return [{"question": "role", "offered": [role, "Pirata", "Fornaio"], "chosen": role, "how": how}]


def order(client, **request):  # noqa: F811
    return client.post(f"{SHOP}/ritratti", json={"name": "Nives", "style": "acquerello", "trail": trail(), **request})


def finished(client, key):  # noqa: F811
    import time
    for _ in range(300):
        found = next(p for p in client.get(SHOP).json()["portraits"] if p["id"] == key)
        if found["state"] != "waiting":
            return found
        time.sleep(0.01)
    raise AssertionError("the portrait never ended")


def make_one(client, **request):  # noqa: F811
    answer = order(client, **request)
    assert answer.status_code == 200, answer.text
    return finished(client, answer.json()["id"])


def rows(query):
    with personal_shop.database("anna") as db:
        return [dict(row) for row in db.execute(query)]


def wait_for(condition):
    import time
    for _ in range(300):
        if condition():
            return
        time.sleep(0.01)
    raise AssertionError("it never happened")


def test_nothing_opens_without_the_password(client, google, monkeypatch):  # noqa: F811
    monkeypatch.setenv("LOCANDA_PAROLA_DORDINE", "segreta")
    assert client.get("/api/personali").status_code == 401
    assert client.get("/personali", follow_redirects=False).status_code == 303
    personal_shop.create("Anna", "Bruno", PASSWORD, 5)
    assert client.get("/di/anna").status_code == 200   # the empty page with the door
    for method, path in (("GET", ""), ("GET", "/gusti"), ("GET", "/dati"), ("GET", "/desideri"), ("GET", "/domanda"),
                         ("GET", "/stili"), ("GET", "/ritratti/1"), ("GET", "/aspetto.css"), ("DELETE", "/memoria"),
                         ("DELETE", "/ritratti/1"), ("DELETE", "/gusti/1"), ("POST", "/esci")):
        assert client.request(method, SHOP + path).status_code == 401, path
    assert order(client).status_code == 401
    assert client.post(f"{SHOP}/entra", json={"password": "sbagliata"}).status_code == 401
    assert client.post(f"{SHOP}/entra", json={"password": PASSWORD}).status_code == 200
    assert client.get(SHOP).json()["owner"] == "Anna"
    # The key of the shop is not a key of the Locanda.
    assert client.get("/api/campagne").status_code == 401
    # A new password throws out who was in.
    personal_shop.update("anna", password="un-altra-parola")
    assert client.get(SHOP).status_code == 401
    for wrong in ("nessuna", "..%2F_bottega", "_personali"):
        assert client.get(f"/api/di/{wrong}").status_code == 404


def test_guessing_the_password_gets_slow(shop, monkeypatch):
    for _ in range(personal_shop.MAX_ATTEMPTS):
        assert shop.post(f"{SHOP}/entra", json={"password": "a caso"}).status_code == 401
    assert shop.post(f"{SHOP}/entra", json={"password": PASSWORD}).status_code == 429
    assert shop.get(SHOP).status_code == 200    # who is already in does not notice
    monkeypatch.setattr(personal_shop, "ATTEMPTS_SECONDS", 0)
    assert shop.post(f"{SHOP}/entra", json={"password": PASSWORD}).status_code == 200


def test_the_password_is_not_written_anywhere(shop):
    assert PASSWORD.encode() not in (personal_shop.folder("anna") / "shop.db").read_bytes()


def test_from_the_address_of_the_shop_the_locanda_does_not_exist(shop):
    assert shop.post("/api/personali/anna", json={"address": "https://Bottega.Example.com/"}).status_code == 200
    here = {"host": "bottega.example.com"}
    assert shop.get("/", headers=here, follow_redirects=False).headers["location"] == "/di/anna"
    assert shop.get("/di/anna", headers=here).status_code == 200
    assert shop.get(SHOP, headers=here).status_code in (200, 401)
    assert shop.get("/static/personale.js", headers=here).status_code == 200
    for path in ("/bottega", "/personali", "/api/personali", "/api/campagne", "/accesso", "/di/annabella", "/api/di/altra", "/pixel"):
        assert shop.get(path, headers=here).status_code == 404, path
    with pytest.raises(WebSocketDisconnect) as closed:
        with shop.websocket_connect("/ws/ABCD", headers=here):
            pass
    assert closed.value.code == 1008
    assert shop.get("/bottega").status_code == 200   # from every other address nothing changed
    personal_shop.addresses.clear()
    personal_shop.recover()
    assert personal_shop.addresses == {"bottega.example.com": "anna"}
    assert shop.post("/api/personali/anna", json={"address": "non un indirizzo"}).status_code == 422


def test_a_portrait_leaves_a_trace_of_the_choices(shop, google, monkeypatch):  # noqa: F811
    claude = Claude({"title": "La lanterna", "line": "Sussurra.", "description": "A star reader with a lantern."})
    monkeypatch.setattr(server, "master", claude)
    done = make_one(shop, source="foto", image=PHOTO)
    assert (done["state"], done["title"], done["verdict"]) == ("ready", "La lanterna", "")
    sent = google.sent[0]["contents"][0]["parts"][0]["text"]
    assert "watercolour" in sent and "star reader" in sent and face_shop.FROM_PHOTO[:30] in sent
    assert shop.get(f"{SHOP}/ritratti/{done['id']}").content == b"drawn"
    saved = rows("SELECT * FROM portraits")[0]
    assert (saved["style"], saved["source"], saved["description"]) == ("acquerello", "foto", "A star reader with a lantern")
    choice = rows("SELECT * FROM choices")[0]
    assert (choice["chosen"], json.loads(choice["offered"])[1], choice["how"]) == ("Chi legge le stelle", "Pirata", "choice")
    # The photo is nowhere on disk.
    assert all(b"photo" != f.read_bytes() for f in personal_shop.folder("anna").rglob("*") if f.is_file())


def test_nothing_is_recorded_before_the_welcome_or_with_the_memory_off(client, google):  # noqa: F811
    personal_shop.create("Anna", "Bruno", PASSWORD, 5)
    client.post(f"{SHOP}/entra", json={"password": PASSWORD})
    assert client.get(SHOP).json()["welcomed"] is False
    done = make_one(client)
    client.post(f"{SHOP}/ritratti/{done['id']}", json={"verdict": "discarded", "reason": "I colori"})
    client.post(f"{SHOP}/aspetto", json={"palette": "rosa"})
    saved = rows("SELECT * FROM portraits")[0]
    assert (saved["verdict"], saved["style"], saved["source"], saved["description"], saved["reason"]) == ("discarded", "", "", "", "")
    assert not rows("SELECT * FROM choices") and not rows("SELECT * FROM look_changes")


def lesson(*tastes):
    return {"tastes": list(tastes), "ideas": [{"emoji": "🌊", "text": f"Idea {i}"} for i in range(6)]}


CARD = {"title": "T", "line": "L", "description": "D"}


def judged_portraits(shop, verdict="kept"):
    for _ in range(personal_shop.LESSON_EVERY):
        assert shop.post(f"{SHOP}/ritratti/{make_one(shop)['id']}", json={"verdict": verdict}).status_code == 200


def test_the_shop_learns_and_uses_what_it_learned(shop, google, monkeypatch):  # noqa: F811
    claude = Claude(CARD, CARD, CARD, lesson("Ami l'acquerello", "Ti piacciono le stelle"),
                    {"mood": options("umore"), "detail": options("oggetto")}, CARD)
    monkeypatch.setattr(server, "master", claude)
    judged_portraits(shop)
    wait_for(lambda: len(shop.get(f"{SHOP}/gusti").json()["tastes"]) == 2)
    assert "tenuto" in claude.asked[3] and "Chi legge le stelle" in claude.asked[3]
    memory = shop.get(f"{SHOP}/gusti").json()
    assert memory["styles"] == [{"text": "Acquerello", "kept": 3, "discarded": 0}] and memory["judged"] == 3

    first = shop.get(f"{SHOP}/domanda").json()["options"]
    assert [o["text"][:4] for o in first[:2]] == ["Idea", "Idea"] and first[2]["outside"]
    questions = shop.post(f"{SHOP}/domande", json={"text": "Idea 1"}).json()["questions"]
    assert "Ami l'acquerello" in claude.asked[4]
    assert [bool(o.get("outside")) for o in questions[0]["options"]] == [False, False, True]
    assert shop.get(f"{SHOP}/stili").json()["options"][0]["id"] == "acquerello"
    make_one(shop)
    assert "Ti piacciono le stelle" in claude.asked[5]


def test_the_owner_corrects_and_a_wrong_taste_does_not_come_back(shop, google, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, "master", Claude(CARD, CARD, CARD, lesson("Ami il viola", "Ami il mare"),
                                                 CARD, CARD, CARD, lesson("ami il viola", "Ami i gatti")))
    judged_portraits(shop)
    wait_for(lambda: len(shop.get(f"{SHOP}/gusti").json()["tastes"]) == 2)
    wrong = next(t for t in shop.get(f"{SHOP}/gusti").json()["tastes"] if t["text"] == "Ami il viola")
    after = shop.delete(f"{SHOP}/gusti/{wrong['id']}").json()
    assert [t["text"] for t in after["tastes"]] == ["Ami il mare"]
    shop.post(f"{SHOP}/gusti", json={"text": "Amo le lanterne"})
    judged_portraits(shop)
    wait_for(lambda: "Ami i gatti" in str(shop.get(f"{SHOP}/gusti").json()))
    assert {t["text"] for t in shop.get(f"{SHOP}/gusti").json()["tastes"]} == {"Amo le lanterne", "Ami i gatti"}


def test_forgetting_leaves_the_portraits_and_no_words_in_the_file(shop, google, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, "master", Claude(CARD, CARD, CARD, lesson("Ami il turchese segreto")))
    judged_portraits(shop)
    wait_for(lambda: shop.get(f"{SHOP}/gusti").json()["tastes"])
    file = personal_shop.folder("anna") / "shop.db"
    assert b"turchese segreto" in file.read_bytes() and b"Chi legge le stelle" in file.read_bytes()
    memory = shop.delete(f"{SHOP}/memoria").json()
    assert not memory["tastes"] and memory["choices"] == memory["judged"] == 0
    assert b"turchese segreto" not in file.read_bytes() and b"Chi legge le stelle" not in file.read_bytes()
    assert [p["verdict"] for p in shop.get(SHOP).json()["portraits"]] == ["kept"] * 3


def test_a_lesson_that_comes_back_after_forgetting_leaves_nothing(shop, google):  # noqa: F811
    import asyncio
    judged_portraits(shop)

    async def slow(*_):
        personal_shop.forget("anna")
        return lesson("Ami il viola")
    asyncio.run(personal_shop.learn("anna", slow))
    assert not rows("SELECT * FROM tastes")


def test_the_limit_is_for_the_month(shop, google, monkeypatch):  # noqa: F811
    personal_shop.update("anna", limit=0.5)
    left = shop.get(SHOP).json()["left"]
    assert left == 6
    for _ in range(left):
        make_one(shop)
    assert order(shop).status_code == 409 and len(google.sent) == left
    monkeypatch.setattr(personal_shop, "_month", lambda: "2099-01")
    assert shop.get(SHOP).json()["left"] == left


def test_money_comes_back_if_nothing_was_drawn(shop, google):  # noqa: F811
    google.answers.append(portraits.PortraitError("Google ha detto no"))
    failed = make_one(shop)
    assert (failed["state"], failed["error"]) == ("failed", "Google ha detto no")
    assert not rows("SELECT * FROM costs")


def test_removing_a_portrait_and_restarting(shop, google):  # noqa: F811
    done = make_one(shop)
    assert shop.delete(f"{SHOP}/ritratti/{done['id']}").status_code == 200
    assert shop.get(f"{SHOP}/ritratti/{done['id']}").status_code == 404
    assert not rows("SELECT * FROM choices") and not list((personal_shop.folder("anna") / "ritratti").iterdir())
    left_behind = personal_shop.start("anna", "Nives", "zero", "olio", [])
    personal_shop.recover()
    assert finished(shop, left_behind)["state"] == "failed"


def test_the_decoration_takes_only_what_it_knows(shop):
    look = shop.post(f"{SHOP}/aspetto", json={"name": "Il Faro", "palette": "rosa", "frame": "<script>", "accent": "red;}"}).json()
    assert (look["name"], look["palette"], look["frame"], look["accent"]) == ("Il Faro", "rosa", "cartolina", "")
    assert shop.post(f"{SHOP}/aspetto", json={"accent": "#12ABef"}).json()["accent"] == "#12abef"
    assert len(rows("SELECT * FROM look_changes")) == 2
    (personal_shop.folder("anna") / "aspetto.css").write_text("h1 { rotate: 2deg }", encoding="utf-8")
    assert shop.get(f"{SHOP}/aspetto.css").text == "h1 { rotate: 2deg }"


def test_every_decoration_exists_in_the_stylesheet():
    css = (server.CARTELLA_STATIC / "personale.css").read_text(encoding="utf-8")
    for key, choices in personal_shop.LOOK_CHOICES.items():
        drawn = set(re.findall(rf'\[data-{key}="(\w+)"\]', css))
        assert drawn | ({"cartolina"} if key == "frame" else set()) == set(choices), key


def test_wishes_go_to_the_keeper_and_come_back_answered(shop):
    assert shop.post(f"{SHOP}/desideri", json={"text": "  "}).status_code == 422
    wish = shop.post(f"{SHOP}/desideri", json={"text": "Vorrei la neve"}).json()[0]
    keeper = shop.get("/api/personali").json()["shops"][0]
    assert keeper["wishes"][0]["text"] == "Vorrei la neve" and "portraits" not in keeper
    shop.post(f"/api/personali/anna/desideri/{wish['id']}", json={"done": True, "reply": "Eccola"})
    assert shop.get(f"{SHOP}/desideri").json()[0]["reply"] == "Eccola"


def test_the_download_has_everything_but_the_keys(shop, google):  # noqa: F811
    make_one(shop)
    text = shop.get(f"{SHOP}/dati").text
    assert "Chi legge le stelle" in text and "token" not in text and "password" not in text


def test_creating_twice_or_badly(shop):
    again = {"owner": "Anna", "keeper": "Bruno", "password": PASSWORD}
    assert shop.post("/api/personali", json=again).status_code == 422
    assert shop.post("/api/personali", json={**again, "owner": "Lea", "password": "corta"}).status_code == 422
    assert shop.post("/api/personali", json={**again, "owner": "!!!"}).status_code == 422
    assert personal_shop.shops() == ["anna"]
    with pytest.raises(sqlite3.OperationalError):   # an error inside leaves the database as it was
        with personal_shop.database("anna") as db:
            personal_shop.put(db, "owner", "Altra")
            db.execute("SELECT nothing FROM nowhere")
    assert shop.get(SHOP).json()["owner"] == "Anna"


def test_an_atelier_has_its_words_its_look_and_its_clothes(client, google, monkeypatch):  # noqa: F811
    client.post("/api/personali", json={"owner": "Anna", "keeper": "Bruno", "password": PASSWORD, "kind": "atelier"})
    door = client.get("/di/anna/manifest.webmanifest").json()   # open to everyone: no names in it
    assert door["name"] == "Il mio atelier" and door["first_look"]["palette"] == "avorio" and "Anna" not in str(door)
    client.post(f"{SHOP}/entra", json={"password": PASSWORD})
    seen = client.get(SHOP).json()
    assert (seen["kind"], seen["look"]["name"], seen["look"]["palette"]) == ("atelier", "L'atelier di Anna", "avorio")
    questions = client.post(f"{SHOP}/domande", json={"text": "Regina"}).json()["questions"]   # no Claude: the ready-made list
    assert {o["text"] for o in questions[1]["options"]} <= {text for _, text in personal_shop.GARMENTS}
    make_one(client, style="figurino")
    sent = google.sent[0]["contents"][0]["parts"][0]["text"]
    assert "fashion designer's sketch" in sent and "fabric: " in sent


def test_becoming_an_atelier_keeps_the_choices_of_the_owner(shop):
    shop.post(f"{SHOP}/aspetto", json={"palette": "rosa", "name": "Il mio posto"})
    assert shop.post("/api/personali/anna", json={"kind": "castello"}).status_code == 422
    assert shop.post("/api/personali/anna", json={"kind": "atelier"}).status_code == 200
    look = shop.get(SHOP).json()["look"]
    assert (look["name"], look["palette"], look["lettering"], look["sign"]) == ("Il mio posto", "rosa", "sartoria", "🪡")
    # A shop made before the kinds existed is a bottega.
    with personal_shop.database("anna") as db:
        db.execute("DELETE FROM settings WHERE key = 'kind'")
    assert shop.get(SHOP).json()["kind"] == "bottega"


def test_every_first_look_can_be_chosen():
    for kind in personal_shop.KINDS:
        look = personal_shop.first_look(kind, "Anna")
        assert all(look[key] in choices for key, choices in personal_shop.LOOK_CHOICES.items())


def test_deleting_needs_the_name_and_leaves_nothing(shop, google):  # noqa: F811
    personal_shop.update("anna", address="anna.example.com")
    make_one(shop)
    for wrong in ("", "Lea"):
        assert shop.request("DELETE", "/api/personali/anna", json={"owner": wrong}).status_code == 422
    assert shop.get(SHOP).status_code == 200
    assert shop.request("DELETE", "/api/personali/anna", json={"owner": " anna "}).json()["shops"] == []
    assert not list(personal_shop.root().iterdir()) and not personal_shop.addresses
    assert shop.get(SHOP).status_code == 404
    # The same name can be used again, and the old cookie does not open the new place.
    personal_shop.create("Anna", "Bruno", PASSWORD, 5)
    assert shop.get(SHOP).status_code == 401


def test_a_portrait_on_its_way_does_not_bring_a_deleted_place_back(shop, monkeypatch):
    import asyncio
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    key = personal_shop.start("anna", "Nives", "zero", "olio", [])

    async def late(parts):
        personal_shop.delete("anna", "Anna")
        return b"drawn", "image/png"
    monkeypatch.setattr(portraits, "request_image", late)
    asyncio.run(personal_shop.draw("anna", key, "Nives", "zero", "olio", {}, None, "", None))
    assert not list(personal_shop.root().iterdir())


def test_one_page_with_every_door(shop, monkeypatch):
    shop.post(f"{SHOP}/desideri", json={"text": "Vorrei la neve"})
    state = shop.get("/api/gestione").json()
    assert state["places"] == [{"shop": "anna", "title": "La bottega di Anna", "address": "", "wishes": 1}]
    assert "la chiave di Claude" in state["missing"]
    page = shop.get("/gestione").text
    for door in re.findall(r'class="porta" href="([^"]+)"', page):
        assert shop.get(door).status_code == 200, door
    monkeypatch.setenv("LOCANDA_PAROLA_DORDINE", "segreta")
    assert shop.get("/api/gestione").status_code == 401
    assert shop.get("/gestione", follow_redirects=False).headers["location"] == "/accesso?dopo=/gestione"
