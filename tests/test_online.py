"""The shops on Cloudflare and Supabase: same answers as at home, and closed doors.

They need a real Supabase in Docker, so they run only when asked:
    LOCANDA_ONLINE=1 python -m pytest tests/test_online.py
"""

import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

if not os.environ.get("LOCANDA_ONLINE"):
    pytest.skip("LOCANDA_ONLINE=1 to run them: they need Docker", allow_module_level=True)

import app.main as home
from app import face_ideas, personal_ideas, personal_shop
from tests import cloudflare_local as cloudflare
from tests import supabase_local as supabase
from tests.cloudflare_local import CARD, Google, pass_of

PHOTO = {"tipo": "image/jpeg", "dati": "data:image/jpeg;base64,cGhvdG8="}
PASSWORD = "lanterna-blu"
KEEPER = "Cf-Access-Jwt-Assertion"


@pytest.fixture(scope="module", autouse=True)
def the_internet():
    supabase.start()
    google = cloudflare.open_google()
    yield
    google.shutdown()
    supabase.stop()


@pytest.fixture(autouse=True)
def clean():
    supabase.sql("truncate botteghe.places, botteghe.sessions, botteghe.people, botteghe.devices cascade")
    cloudflare.claude.clear()
    cloudflare.asked.clear()
    Google.answers, Google.requests = [], []


@pytest.fixture
def browser():
    """A new browser at every call, as many as needed."""
    opened = []

    def new(**headers):
        client = TestClient(cloudflare.site, base_url="https://shops.test", headers=headers)
        opened.append(client.__enter__())
        return opened[-1]
    yield new
    for client in opened:
        client.__exit__(None, None, None)


@pytest.fixture
def keeper(browser):
    return browser(**{KEEPER: pass_of()})


@pytest.fixture
def anna(browser, keeper):
    """The browser of Anna, inside her place."""
    made = keeper.post("/api/personali", json={"owner": "Anna", "keeper": "Luca", "password": PASSWORD, "limit": 5})
    assert made.status_code == 200, made.text
    client = browser()
    assert client.post("/api/di/anna/entra", json={"password": PASSWORD}).status_code == 200
    client.post("/api/di/anna/benvenuto", json={"on": True})
    return client


def drawn(client, path: str, portrait: str) -> dict:
    """The portrait, when it is no longer waiting."""
    for _ in range(100):
        found = next(p for p in client.get(path).json()["portraits"] if p["id"] == portrait)
        if found["state"] != "waiting":
            return found
        time.sleep(0.1)
    raise AssertionError("The portrait never arrived")


def order(client, **extra) -> str:
    answer = client.post("/api/di/anna/ritratti", json={"name": "Zia Pina", "trail": [
        {"question": "role", "offered": ["Pirata", "Maga"], "chosen": "Maga", "how": "choice"}], **extra})
    assert answer.status_code == 200, answer.text
    return answer.json()["id"]


# The key ----------------------------------------------------------------------------------

def as_the_shops(method: str, url: str, **options) -> httpx.Response:
    return httpx.request(method, url, headers={"Authorization": f"Bearer {supabase.token('botteghe_app')}",
                                               **options.pop("headers", {})}, **options)


def test_the_key_of_the_shops_does_not_open_the_other_apps():
    table = f"{supabase.REST}/secrets_of_another_app"
    service = {"Authorization": f"Bearer {supabase.token('service_role')}"}
    assert httpx.get(table, headers=service).json() == [{"id": 1, "amount": 42}]   # the test would see it
    assert as_the_shops("GET", table).status_code == 403
    assert as_the_shops("POST", table, json={"id": 2}).status_code == 403
    assert as_the_shops("PATCH", f"{table}?id=eq.1", json={"amount": 0}).status_code == 403
    assert as_the_shops("DELETE", f"{table}?id=eq.1").status_code == 403


def test_the_key_of_the_shops_does_not_open_the_other_images():
    png = {"Content-Type": "image/png"}
    service = {"Authorization": f"Bearer {supabase.token('service_role')}", **png}
    assert httpx.post(f"{supabase.STORAGE}/object/another/a.png", content=b"x", headers=service).is_success
    assert not as_the_shops("GET", f"{supabase.STORAGE}/object/authenticated/another/a.png").is_success
    assert not as_the_shops("POST", f"{supabase.STORAGE}/object/another/b.png", content=b"x", headers=png).is_success
    as_the_shops("DELETE", f"{supabase.STORAGE}/object/another", json={"prefixes": ["a.png"]})
    assert httpx.get(f"{supabase.STORAGE}/object/authenticated/another/a.png", headers=service).content == b"x"
    assert as_the_shops("GET", f"{supabase.STORAGE}/bucket/botteghe").is_success


@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_without_the_key_the_shops_are_closed(role):
    headers = {"Authorization": f"Bearer {supabase.token(role)}", "Accept-Profile": "botteghe", "Content-Profile": "botteghe"}
    assert not httpx.get(f"{supabase.REST}/places", headers=headers).is_success
    assert not httpx.post(f"{supabase.REST}/rpc/enter_place", headers=headers,
                          json={"place_id": "anna", "password": "x"}).is_success


# The doors ----------------------------------------------------------------------------------

MANAGEMENT = ["/gestione", "/personali", "/bottega", "/api/gestione", "/api/personali", "/api/botteghe"]


def test_the_management_is_only_for_whoever_access_let_in(browser, keeper):
    stranger = browser()
    for path in MANAGEMENT:
        assert stranger.get(path).status_code == 403, path
        assert keeper.get(path).status_code == 200, path
    for bad in (pass_of(audience="another"), pass_of(team="x.cloudflareaccess.com"), pass_of(seconds=-5),
                pass_of(algorithm="none"), pass_of()[:-8] + "AAAAAAAA", "a.b.c", ""):
        assert browser(**{KEEPER: bad}).get("/api/personali").status_code == 403
    for method, path in (("POST", "/api/personali/anna"), ("DELETE", "/api/personali/anna"),
                         ("DELETE", "/api/botteghe/0123456789abcdef/1"), ("GET", "/api/botteghe/0123456789abcdef/ritratti/1")):
        assert stranger.request(method, path, json={}).status_code == 403


def test_every_address_of_the_shops_at_home_is_also_online():
    def addresses(app) -> set:
        return {(method, re.sub(r"{\w+}", "{}", path)) for path, methods in app.openapi()["paths"].items() for method in methods
                if re.match(r"/(api/)?(di|bottega|botteghe|personali|gestione)(/|$)", path)}
    assert len(addresses(home.app)) > 40
    missing = addresses(home.app) - addresses(cloudflare.worker.app)
    # Portraits from before people had a wall exist only at home.
    assert missing == {("post", "/api/bottega/{}/ritratti/{}/mio")}


def test_every_file_the_pages_ask_for_travels_with_them(browser):
    client = browser()
    public = cloudflare.ONLINE / "public"
    text = "".join(f.read_text(encoding="utf-8") for f in public.rglob("*") if f.suffix in (".html", ".js", ".css"))
    wanted = set(re.findall(r"/static/[\w./-]+\.\w+", text))
    assert len(wanted) >= 10
    assert [path for path in wanted if client.get(path).status_code != 200] == []


def test_the_address_of_a_place_opens_it(anna, keeper, browser):
    keeper.post("/api/personali/anna", json={"address": "https://Anna.example.com/"})
    there = TestClient(cloudflare.site, base_url="https://anna.example.com", follow_redirects=False)
    assert there.get("/").headers["location"] == "/di/anna"
    assert browser().get("/", follow_redirects=False).headers["location"] == "/gestione"


# A personal shop ------------------------------------------------------------------------------

def test_nothing_opens_without_the_password(anna, browser):
    stranger = browser()
    assert stranger.get("/di/anna").status_code == 200   # the page is empty
    for path in ("", "/domanda", "/stili", "/gusti", "/dati", "/desideri", "/ritratti/1", "/aspetto.css"):
        assert stranger.get(f"/api/di/anna{path}").status_code == 401, path
    assert stranger.get("/api/di/nobody").status_code == 404
    assert stranger.get("/api/di/anna,id.neq.x").status_code == 404   # not a way to talk to the archive


def test_guessing_the_password_gets_slow_even_all_together(anna, browser):
    def attempt(_):
        return cloudflare.httpx.post(f"{supabase.REST}/rpc/enter_place", json={"place_id": "anna", "password": "x"}, headers={
            "Authorization": f"Bearer {supabase.token('botteghe_app')}", "Content-Profile": "botteghe"}).json()["refused"]
    with ThreadPoolExecutor(20) as crowd:
        assert sorted(crowd.map(attempt, range(30))) == ["attempts"] * 20 + ["password"] * 10
    assert browser().post("/api/di/anna/entra", json={"password": PASSWORD}).status_code == 429
    assert anna.get("/api/di/anna").status_code == 200   # who is inside does not notice


def test_a_new_password_closes_every_door(anna, keeper, browser):
    assert keeper.post("/api/personali/anna", json={"password": "another-word"}).status_code == 200
    assert anna.get("/api/di/anna").status_code == 401
    assert browser().post("/api/di/anna/entra", json={"password": PASSWORD}).status_code == 401
    assert browser().post("/api/di/anna/entra", json={"password": "another-word"}).status_code == 200


def test_from_the_questions_to_the_wall(anna):
    cloudflare.claude[:] = [CARD]
    portrait = order(anna, source="foto", image=PHOTO, style="olio")
    found = drawn(anna, "/api/di/anna", portrait)
    assert (found["state"], found["title"], found["line"]) == ("ready", CARD["title"], CARD["line"])
    image = anna.get(f"/api/di/anna/ritratti/{portrait}")
    assert (image.content, image.headers["content-type"]) == (Google.picture, "image/png")
    assert image.headers["cache-control"] == "private, max-age=86400"
    text, photo = Google.requests[0]["contents"][0]["parts"]
    assert CARD["description"] in text["text"] and personal_ideas.STYLES["olio"][2] in text["text"]
    assert photo["inline_data"] == {"mime_type": "image/jpeg", "data": "cGhvdG8="}
    status = anna.get("/api/di/anna").json()
    assert status["left"] == int(5 / 0.0804) - 1   # one portrait, and a little for Claude
    assert "token" not in str(status) and "password" not in str(status)


def test_google_refuses_and_the_money_comes_back(anna):
    before = anna.get("/api/di/anna").json()["left"]
    Google.answers = [500]
    found = drawn(anna, "/api/di/anna", order(anna, source="disegno", image=PHOTO))
    assert found["state"] == "failed" and "500" in found["error"]
    assert anna.get("/api/di/anna").json()["left"] == before


def test_a_busy_google_gets_a_second_question(anna):
    Google.answers = [429]
    assert drawn(anna, "/api/di/anna", order(anna, source="disegno", image=PHOTO))["state"] == "ready"
    assert len(Google.requests) == 2


def test_the_painter_is_not_there(anna, monkeypatch):
    monkeypatch.setattr(cloudflare.env, "DRAW_SECRET", "wrong")
    before = anna.get("/api/di/anna").json()["left"]
    found = drawn(anna, "/api/di/anna", order(anna, source="disegno", image=PHOTO))
    assert found["state"] == "failed" and "pittore" in found["error"]
    assert anna.get("/api/di/anna").json()["left"] == before


def test_a_portrait_removed_while_it_is_drawn_leaves_nothing(anna):
    Google.answers = ["slow"]
    portrait = order(anna, source="disegno", image=PHOTO)
    assert anna.delete(f"/api/di/anna/ritratti/{portrait}").status_code == 200
    time.sleep(3)
    assert supabase.sql("select count(*) from storage.objects where bucket_id = 'botteghe' and name like 'places/anna/%'"
                        f" and name like '%{portrait}%'").strip() == "0"


def test_a_lost_portrait_is_given_up(anna):
    supabase.sql("insert into botteghe.portraits (place, id, name) values ('anna', 1000, 'Lost')")
    assert anna.get("/api/di/anna").json()["portraits"][0]["state"] == "failed"
    assert supabase.sql("select state from botteghe.portraits").strip() == "failed"


def test_many_requests_together_do_not_pass_the_limit(anna):
    supabase.sql("update botteghe.places set monthly_limit = 0.5")
    def start(_):
        return httpx.post(f"{supabase.REST}/rpc/start_portrait", headers={
            "Authorization": f"Bearer {supabase.token('botteghe_app')}", "Content-Profile": "botteghe"}, json={
            "place_id": "anna", "name": "x", "source": "zero", "style": "olio", "trail": [], "cost": 0.08,
            "longest_queue": 100}).json()
    with ThreadPoolExecutor(20) as crowd:
        answers = list(crowd.map(start, range(30)))
    assert sum("id" in a for a in answers) == 6   # 0.48 euros
    assert len({a["id"] for a in answers if "id" in a}) == 6


def test_the_queue_of_the_painter(anna):
    supabase.sql("insert into botteghe.portraits (place, id, name) select 'anna', extract(epoch from now()) * 1000 + n, 'x'"
                 " from generate_series(1, 3) n")
    answer = anna.post("/api/di/anna/ritratti", json={"source": "zero"})
    assert (answer.status_code, "mani piene" in answer.json()["detail"]) == (409, True)


def test_the_shop_learns_and_uses_what_it_learned(anna):
    lesson = {"tastes": ["Ami il viola", "Ami il mare"], "ideas": [{"emoji": "🌊", "text": f"Idea {n}"} for n in range(6)]}
    cloudflare.claude[:] = [CARD, CARD, CARD, lesson]
    for number in range(3):
        portrait = order(anna, style="olio")
        drawn(anna, "/api/di/anna", portrait)
        anna.post(f"/api/di/anna/ritratti/{portrait}", json={"verdict": "discarded" if number else "kept", "reason": "scuro"})
    for _ in range(50):
        memory = anna.get("/api/di/anna/gusti").json()
        if memory["tastes"]:
            break
        time.sleep(0.1)
    assert {t["text"] for t in memory["tastes"]} == {"Ami il viola", "Ami il mare"}
    assert memory["styles"] == [{"text": "Olio antico", "kept": 1, "discarded": 2}]
    assert (memory["choices"], memory["judged"]) == (3, 3)
    read = cloudflare.asked[-1]["messages"][0]["content"]
    assert "scuro" in read and "Maga" in read
    assert sum(o["text"].startswith("Idea") for o in anna.get("/api/di/anna/domanda").json()["options"]) == 2
    # A learned taste sent away is remembered as wrong, and the next question knows the rest.
    memory = anna.delete(f"/api/di/anna/gusti/{next(t['id'] for t in memory['tastes'] if 'viola' in t['text'])}").json()
    assert [t["text"] for t in memory["tastes"]] == ["Ami il mare"]
    anna.post("/api/di/anna/gusti", json={"text": "Mi piace il rosso"})
    anna.post("/api/di/anna/domande", json={"text": "Maga"})
    assert "Ami il mare" in (asked := cloudflare.asked[-1]["messages"][0]["content"])
    assert "rosso" in asked and "viola" not in asked


def test_forgetting(anna):
    cloudflare.claude[:] = [CARD]
    portrait = order(anna)
    drawn(anna, "/api/di/anna", portrait)
    anna.post("/api/di/anna/gusti", json={"text": "Mi piace il rosso"})
    assert "Maga" in anna.get("/api/di/anna/dati").text
    memory = anna.delete("/api/di/anna/memoria").json()
    assert (memory["tastes"], memory["choices"], memory["judged"]) == ([], 0, 0)
    data = anna.get("/api/di/anna/dati").json()
    assert data["portraits"][0]["description"] == "" and data["portraits"][0]["title"] == CARD["title"]


def test_with_the_memory_off_nothing_is_recorded(anna):
    anna.post("/api/di/anna/memoria", json={"on": False})
    drawn(anna, "/api/di/anna", order(anna, style="olio"))
    data = anna.get("/api/di/anna/dati").json()
    assert data["choices"] == [] and data["portraits"][0]["style"] == ""


def test_decoration_and_wishes(anna, keeper):
    look = anna.post("/api/di/anna/aspetto", json={"palette": "notte", "name": "Il mio posto", "frame": "nonsense"}).json()
    assert (look["palette"], look["name"], look["frame"]) == ("notte", "Il mio posto", "cartolina")
    anna.post("/api/di/anna/desideri", json={"text": "Vorrei la neve"})
    page = keeper.get("/api/gestione").json()
    assert page["places"] == [{"shop": "anna", "title": "Il mio posto", "address": "", "wishes": 1}]
    wish = keeper.get("/api/personali").json()["shops"][0]["wishes"][0]
    keeper.post(f"/api/personali/anna/desideri/{wish['id']}", json={"done": True, "reply": "Fatto"})
    assert anna.get("/api/di/anna/desideri").json()[0]["reply"] == "Fatto"


def test_the_keeper_changes_and_deletes(anna, keeper):
    again = keeper.post("/api/personali", json={"owner": "ANNA", "password": PASSWORD})
    assert again.status_code == 422 and "già un posto" in again.json()["detail"]
    assert keeper.post("/api/personali", json={"owner": "Bea", "password": "short"}).status_code == 422
    keeper.post("/api/personali/anna", json={"kind": "atelier", "limit": 900, "address": "a.example.com"})
    shop = keeper.get("/api/personali").json()["shops"][0]
    assert (shop["kind"], shop["limit"], shop["title"]) == ("atelier", 50, "L'atelier di Anna")
    keeper.post("/api/personali", json={"owner": "Bea", "password": PASSWORD})
    taken = keeper.post("/api/personali/bea", json={"address": "a.example.com"})
    assert taken.status_code == 422 and "indirizzo" in taken.json()["detail"]
    portrait = order(anna, source="disegno", image=PHOTO)
    drawn(anna, "/api/di/anna", portrait)
    assert keeper.request("DELETE", "/api/personali/anna", json={"owner": "Bea"}).status_code == 422
    assert keeper.request("DELETE", "/api/personali/anna", json={"owner": "anna"}).status_code == 200
    assert supabase.sql(f"select count(*) from storage.objects where name like '%{portrait}%'").strip() == "0"
    assert supabase.sql("select count(*) from botteghe.costs").strip() == "0"
    assert anna.get("/api/di/anna").status_code == 404


# An evening of the Bottega dei Volti --------------------------------------------------------------

@pytest.fixture
def code(keeper):
    return keeper.post("/api/botteghe", json={"name": "Pranzo", "limit": 1}).json()["code"]


def guest(browser, code: str, name: str):
    client = browser()
    assert client.post(f"/api/bottega/{code}/persona", json={"name": name}).status_code == 200
    return client


def ask_face(client, code: str, **extra):
    return client.post(f"/api/bottega/{code}/ritratti", json={"source": "zero", "answers": {"role": "Pirata"}, **extra})


def test_everybody_has_a_wall(browser, keeper, code):
    cloudflare.claude[:] = [CARD]
    zia, nonno = guest(browser, code, "Zia"), guest(browser, code, "Nonno")
    portrait = ask_face(zia, code).json()["id"]
    assert drawn(zia, f"/api/bottega/{code}", portrait)["title"] == CARD["title"]
    assert zia.get(f"/api/bottega/{code}/ritratti/{portrait}").content == Google.picture
    assert nonno.get(f"/api/bottega/{code}").json()["portraits"] == []
    assert nonno.get(f"/api/bottega/{code}/ritratti/{portrait}").status_code == 404
    assert nonno.post(f"/api/bottega/{code}/ritratti/{portrait}/nome", json={"name": "x"}).status_code == 404
    assert browser().get(f"/api/bottega/{code}/ritratti/{portrait}").status_code == 409
    assert [p["name"] for p in keeper.get(f"/api/botteghe/{code}/ritratti").json()["portraits"]] == ["Zia"]
    assert keeper.get(f"/api/botteghe/{code}/ritratti/{portrait}").content == Google.picture
    row = keeper.get("/api/botteghe").json()["sessions"][0]
    assert (row["ready"], row["left"]) == (1, 11) and abs(row["created"] - time.time()) < 60
    # The same person at another evening finds the same wall.
    other = keeper.post("/api/botteghe", json={}).json()["code"]
    assert len(zia.get(f"/api/bottega/{other}").json()["portraits"]) == 1


def test_a_tablet_for_many(browser, code):
    tablet = guest(browser, code, "Zia")
    first = tablet.get(f"/api/bottega/{code}").json()["person"]
    tablet.post(f"/api/bottega/{code}/persona", json={"name": "Nonno"})
    assert [p["name"] for p in tablet.get(f"/api/bottega/{code}").json()["people"]] == ["Zia", "Nonno"]
    assert tablet.post(f"/api/bottega/{code}/persona", json={"name": "zia"}).json()["id"] == first["id"]
    assert tablet.post(f"/api/bottega/{code}/persona", json={"id": "nobody"}).status_code == 404
    portrait = ask_face(tablet, code).json()["id"]
    named = ask_face(tablet, code, name="Capitan Zia").json()["id"]
    drawn(tablet, f"/api/bottega/{code}", portrait)
    drawn(tablet, f"/api/bottega/{code}", named)
    tablet.post(f"/api/bottega/{code}/persona/nome", json={"name": "Zia Pina"})
    status = tablet.get(f"/api/bottega/{code}").json()
    assert status["person"]["name"] == "Zia Pina"
    assert [p["name"] for p in status["portraits"]] == ["Capitan Zia", "Zia Pina"]


def test_made_again_the_old_one_goes_to_the_drafts_only_if_the_new_one_is_there(browser, code):
    zia = guest(browser, code, "Zia")
    old = ask_face(zia, code, source="disegno", image=PHOTO).json()["id"]
    drawn(zia, f"/api/bottega/{code}", old)
    Google.answers = [500]
    drawn(zia, f"/api/bottega/{code}", ask_face(zia, code, source="disegno", image=PHOTO, replaces=old).json()["id"])
    assert not drawn(zia, f"/api/bottega/{code}", old)["draft"]
    drawn(zia, f"/api/bottega/{code}", ask_face(zia, code, source="disegno", image=PHOTO, replaces=old).json()["id"])
    assert drawn(zia, f"/api/bottega/{code}", old)["draft"]
    zia.post(f"/api/bottega/{code}/ritratti/{old}/bozza", json={"draft": False})
    assert not drawn(zia, f"/api/bottega/{code}", old)["draft"]


def test_closed_and_out_of_money(browser, keeper, code):
    zia = guest(browser, code, "Zia")
    keeper.post(f"/api/botteghe/{code}", json={"open": False})
    assert "chiusa" in ask_face(zia, code).json()["detail"]
    keeper.post(f"/api/botteghe/{code}", json={"open": True})
    supabase.sql("update botteghe.sessions set spent = 0.95")
    assert "colori" in ask_face(zia, code).json()["detail"]
    zia.post(f"/api/bottega/{code}/domande", json={"role": "Pirata"})
    assert cloudflare.asked == []   # not even Claude, then


def test_a_place_is_not_reached_without_its_code(browser):
    client = browser()
    assert client.get("/api/bottega/0123456789abcdef").status_code == 404
    assert client.get("/api/bottega/x").status_code == 404


def test_without_claude_the_shop_goes_on(browser, code):
    zia = guest(browser, code, "Zia")
    questions = zia.post(f"/api/bottega/{code}/domande", json={"role": "Pirata"}).json()["questions"]
    assert [len(q["options"]) for q in questions] == [3, 3]
    assert {o["text"] for o in questions[0]["options"]} <= {text for _, text in face_ideas.MOODS}


def test_the_qr_leads_to_the_evening(keeper, code):
    assert keeper.get(f"/api/botteghe/{code}/qr").headers["content-type"] == "image/svg+xml"


# The tools of the keeper ----------------------------------------------------------------------------

sys.path.insert(0, str(cloudflare.ONLINE / "tools"))
import backup  # noqa: E402
import desk  # noqa: E402
import move_in  # noqa: E402


@pytest.fixture
def archive(monkeypatch):
    real = httpx.request
    monkeypatch.setattr(desk.httpx, "request", lambda method, url, **o: real(method, supabase.address(url), **o))
    return desk.Desk({"SUPABASE_URL": "https://project.test", "SUPABASE_PUBLISHABLE_KEY": "publishable",
                      "BOTTEGHE_KEY": supabase.token("botteghe_app")})


def everything_in(archive) -> dict:
    """Every row of the archive, without the numbers given by the database."""
    return {table: [{k: v for k, v in row.items() if k != "id" or table not in backup.NUMBERED}
                    for row in archive.rows(table, order)] for table, order in backup.TABLES.items()}


def test_a_copy_comes_back_as_it_was(anna, browser, code, archive, tmp_path):
    portrait = order(anna, style="olio")
    drawn(anna, "/api/di/anna", portrait)
    anna.post(f"/api/di/anna/ritratti/{portrait}", json={"verdict": "kept"})
    anna.post("/api/di/anna/gusti", json={"text": "Mi piace il rosso"})
    anna.post("/api/di/anna/desideri", json={"text": "Vorrei la neve"})
    anna.post("/api/di/anna/aspetto", json={"palette": "notte"})
    zia = guest(browser, code, "Zia")
    face = ask_face(zia, code).json()["id"]
    drawn(zia, f"/api/bottega/{code}", face)
    supabase.sql("insert into botteghe.costs (place, what, amount) select 'anna', 'claude', 0.001 from generate_series(1, 1200)")
    before = everything_in(archive)
    assert len(before["costs"]) > 1200 and all(before.values())
    path, lost = backup.backup(archive, tmp_path)
    assert lost == []
    with pytest.raises(SystemExit):
        backup.restore(archive, path)   # never over living data
    supabase.sql("truncate botteghe.places, botteghe.sessions, botteghe.people, botteghe.devices cascade")
    archive.delete_images(sorted(backup.images_of(before)))
    assert backup.restore(archive, path) == []
    assert everything_in(archive) == before
    assert anna.get(f"/api/di/anna/ritratti/{portrait}").content == Google.picture   # even the open door
    assert zia.get(f"/api/bottega/{code}/ritratti/{face}").content == Google.picture
    anna.post("/api/di/anna/gusti", json={"text": "Mi piace il blu"})   # new numbers do not collide


def test_a_deleted_portrait_leaves_the_copies_too(anna, archive, tmp_path, monkeypatch):
    monkeypatch.setattr(backup, "KEEP", 2)
    portrait = order(anna)
    drawn(anna, "/api/di/anna", portrait)
    def pictures():
        return [f.name for f in (tmp_path / "ritratti").rglob("*") if f.is_file()]
    backup.backup(archive, tmp_path, date(2026, 1, 1))
    assert pictures() == [f"{portrait}.png"]
    anna.delete(f"/api/di/anna/ritratti/{portrait}")
    backup.backup(archive, tmp_path, date(2026, 1, 2))
    assert len(pictures()) == 1   # the copy of yesterday still needs it
    backup.backup(archive, tmp_path, date(2026, 1, 3))
    assert pictures() == [] and [c.name for c in backup.copies(tmp_path)] == [
        "botteghe-2026-01-02.json", "botteghe-2026-01-03.json"]


@pytest.fixture
def shop_at_home():
    """A place made by the Locanda itself, with something in every drawer."""
    shop = personal_shop.create("Bea", "Luca", "old-password", 7, "bea.example.com", "atelier")
    personal_shop.welcome(shop, True)
    personal_shop.set_look(shop, {"palette": "notte", "name": "Da Bea"})
    personal_shop.add_taste(shop, "Mi piace il rosso")
    personal_shop.add_wish(shop, "Vorrei la neve")
    os.environ["GEMINI_API_KEY"] = "x"
    trail = [{"question": "role", "offered": ["Pirata", "Maga"], "chosen": "Maga", "how": "choice"}]
    ready, waiting = (personal_shop.start(shop, "Zia", "zero", "olio", trail) for _ in range(2))
    del os.environ["GEMINI_API_KEY"]
    folder = personal_shop.folder(shop)
    (folder / "ritratti" / f"{ready}.jpg").write_bytes(b"a face")
    personal_shop.finish(shop, ready, "ready", card={"title": "Volpe", "line": "Ride.", "description": "a fox"}, memory=0)
    personal_shop.judge(shop, ready, "kept")
    (folder / "aspetto.css").write_text("body { color: red }", encoding="utf-8")
    return folder, ready, waiting


def test_a_shop_moves_online_with_everything(shop_at_home, archive, browser, keeper):
    folder, ready, waiting = shop_at_home
    untouched = (folder / "shop.db").read_bytes()
    home_data = personal_shop.export("bea")
    moved = move_in.move(archive, folder, PASSWORD)
    assert (moved["portraits"], moved["images"], moved["choices"]) == (2, 1, 2)
    assert (folder / "shop.db").read_bytes() == untouched
    bea = browser()
    assert bea.post("/api/di/bea/entra", json={"password": PASSWORD}).status_code == 200
    status = bea.get("/api/di/bea").json()
    assert (status["look"]["name"], status["kind"], status["welcomed"], status["learning"]) == ("Da Bea", "atelier", True, True)
    assert {p["id"]: p["state"] for p in status["portraits"]} == {ready: "ready", waiting: "failed"}
    image = bea.get(f"/api/di/bea/ritratti/{ready}")
    assert (image.content, image.headers["content-type"]) == (b"a face", "image/jpeg")
    assert bea.get("/api/di/bea/aspetto.css").text == "body { color: red }"
    assert bea.get("/api/di/bea/gusti").json()["tastes"][0]["text"] == "Mi piace il rosso"
    data = bea.get("/api/di/bea/dati").json()
    assert data["choices"][0]["offered"] == ["Pirata", "Maga"] and data["portraits"][0]["description"] == "a fox"
    assert abs(datetime.fromisoformat(data["wishes"][0]["created"]).timestamp() - home_data["wishes"][0]["created"]) < 1
    shop = keeper.get("/api/personali").json()["shops"][0]
    assert (shop["limit"], shop["address"], round(shop["spent"], 4)) == (7, "bea.example.com", 0.1608)
    with pytest.raises(SystemExit):
        move_in.move(archive, folder, PASSWORD)   # never twice


def test_a_move_that_fails_leaves_nothing_behind(shop_at_home, archive, monkeypatch):
    folder, ready, _ = shop_at_home
    insert = archive.insert
    def broken(table, rows):
        if table == "wishes":
            raise RuntimeError("the line dropped")
        insert(table, rows)
    monkeypatch.setattr(archive, "insert", broken)
    with pytest.raises(RuntimeError):
        move_in.move(archive, folder, PASSWORD)
    assert archive.rows("places", "id") == []
    assert supabase.sql(f"select count(*) from storage.objects where name like '%/{ready}.%'").strip() == "0"
    monkeypatch.undo()


def test_the_counts_are_right_beyond_a_thousand_rows(anna, keeper):
    supabase.sql("insert into botteghe.portraits (place, id, name, state) select 'anna', n, 'x', 'ready' from generate_series(1, 1500) n")
    assert keeper.get("/api/personali").json()["shops"][0]["ready"] == 1500
