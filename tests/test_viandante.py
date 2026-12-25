"""The image factory of "Le avventure del viandante" (app/viandante/)."""

import base64
import io
import json
import re
import time
import zipfile
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageChops, ImageDraw, ImageFilter

import app.main as server
from app import portraits
from app.viandante import archive, cutout, mannequin, questions, rules
from app.viandante.bridge import FactoryError

MAGENTA, GREEN = (246, 8, 238), (12, 240, 20)
SKIN = (200, 72, 48)


def encoded(image, kind="JPEG"):
    out = io.BytesIO()
    image.save(out, kind, quality=92)
    return out.getvalue()


def figure(background=MAGENTA, kind="JPEG", box=(380, 200, 640, 900), colour=SKIN, side=1024):
    """What a model gives back: soft edges, compression, a key colour that is not exact."""
    image = Image.new("RGB", (side, side), background)
    ImageDraw.Draw(image).rounded_rectangle(box, 60, fill=colour)
    return encoded(image.filter(ImageFilter.GaussianBlur(1.2)), kind)


def ground(size=(1376, 768)):
    image = Image.new("RGB", size, MAGENTA)
    ImageDraw.Draw(image).rectangle((0, round(size[1] * 0.75), *size), fill=(196, 170, 120))
    return encoded(image)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "prova")
    with TestClient(server.app) as c:
        yield c


@pytest.fixture
def google(monkeypatch):
    """A Google that paints a figure, or a ground if asked for a wide picture. Keeps what it was sent."""
    sent = []

    async def ask(body, model=None):
        sent.append(body)
        if ask.answers:
            answer = ask.answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        wide = body["generationConfig"].get("imageConfig", {}).get("aspectRatio") == "16:9"
        data = base64.b64encode(ground() if wide else figure()).decode()
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [
            {"inlineData": {"mimeType": "image/jpeg", "data": data}}]}}]})

    ask.answers, ask.sent = [], sent
    monkeypatch.setattr(portraits, "ask_google", ask)
    return ask


def settle(client):
    for _ in range(200):
        state = client.get("/api/viandante").json()
        if not any(v["state"] == "waiting" for s in state["subjects"] for v in s["versions"].values()):
            return state
        time.sleep(0.03)
    raise AssertionError("still painting")


def paint(client, key, parts, **more):
    answer = client.post(f"/api/viandante/soggetti/{key}/dipingi", json={"parts": parts, **more})
    assert answer.status_code == 200, answer.text
    return next(s for s in settle(client)["subjects"] if s["key"] == key)


def with_base(client, name="Andiboh"):
    key = client.post("/api/viandante/pronti", json={"name": name}).json()["key"]
    base = "insieme" if name.startswith("Bosco") else "riposo"
    version = next(iter(paint(client, key, [base])["versions"]))
    assert client.post(f"/api/viandante/soggetti/{key}/{version}/usa").status_code == 200
    return key, version


# Cutting out --------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["PNG", "JPEG"])
@pytest.mark.parametrize("key,background", [("magenta", MAGENTA), ("green", GREEN)])
def test_a_figure_is_cut_without_a_coloured_border(kind, key, background):
    cut = cutout.figure(figure(background, kind), key)
    image = Image.open(io.BytesIO(cut.webp)).convert("RGBA")
    assert abs(image.width - 260) <= 8 and abs(image.height - 700) <= 8
    assert abs(cut.anchor - 0.5) < 0.03 and cut.warnings == []
    assert image.getpixel((2, 2))[3] < 40 and image.getpixel((130, 350))[3] == 255
    # Every point one can see has the colour of the figure, on the outline too.
    seen = [p for p in image.get_flattened_data() if p[3] > 120]
    assert max(abs(p[i] - SKIN[i]) for p in seen for i in range(3)) < 75
    assert not any(p[1] > p[0] or p[2] > p[0] for p in seen)  # no green, no magenta


def test_soft_strokes_do_not_keep_the_background_colour():
    """Mist and glows fade into the background over many points, far from the outline."""
    fade = Image.linear_gradient("L").resize((1376, 768))
    image = Image.composite(Image.new("RGB", fade.size, (120, 170, 110)), Image.new("RGB", fade.size, MAGENTA), fade)
    done = Image.open(io.BytesIO(cutout.layer(encoded(image), "magenta", True).webp)).convert("RGBA")
    assert not any(p[3] > 60 and min(p[0], p[2]) > p[1] + 40 for p in done.resize((100, 60)).get_flattened_data())


def test_a_picture_from_elsewhere_on_white_is_cut_too():
    white_inside = Image.open(io.BytesIO(figure((255, 255, 255), "PNG")))
    ImageDraw.Draw(white_inside).ellipse((470, 400, 550, 480), fill=(255, 255, 255))
    image = Image.open(io.BytesIO(cutout.figure(encoded(white_inside, "PNG"), "magenta").webp)).convert("RGBA")
    assert image.getpixel((1, 1))[3] < 40
    assert image.getpixel((130, 240))[3] == 255  # white, but part of the figure


def test_a_transparent_picture_stays_as_it_is():
    image = Image.new("RGBA", (500, 500), (0, 0, 0, 0))
    ImageDraw.Draw(image).rectangle((200, 100, 299, 399), fill=(*SKIN, 255))
    cut = cutout.figure(encoded(image, "PNG"), "magenta")
    assert abs(cut.height - 300 * 1024 / 500) <= 4


def test_problems_are_said():
    touching = cutout.figure(figure(box=(380, 200, 1100, 900)), "magenta")
    assert "bordo" in touching.warnings[0]
    noisy = Image.effect_noise((600, 600), 90).convert("RGB")
    with pytest.raises(FactoryError, match="Lo sfondo"):
        cutout.figure(encoded(noisy), "magenta")
    with pytest.raises(FactoryError, match="non si legge"):
        cutout.figure(b"non un'immagine", "magenta")


def test_layers_stay_aligned_and_light():
    cut = cutout.layer(ground((2752, 1536)), "magenta", True)
    image = Image.open(io.BytesIO(cut.webp)).convert("RGBA")
    assert image.size == cutout.PLACE_SIZE and len(cut.webp) < cutout.LAYER_BYTES
    assert image.getpixel((1000, 100))[3] == 0 and image.getpixel((1000, 1100))[3] == 255


# The words for Google ---------------------------------------------------------

def test_the_key_colour_is_never_one_of_the_subject():
    assert rules.key_colour("nemico", "Una medusa viola") == "green"
    assert rules.key_colour("nemico", "Una rana verde") == "magenta"
    assert rules.key_colour("ambiente", "Un prato di fiori rosa") == "magenta"


def test_a_pose_starts_from_the_chosen_picture(client, google):
    key, base = with_base(client)
    assert len(google.sent[0]["contents"][0]["parts"]) == 1
    subject = paint(client, key, ["attacco"])
    words, guide, sheet = google.sent[1]["contents"][0]["parts"]
    assert "Turn that mannequin into" in words["text"] and "attacking, caught" in words["text"]
    # Nothing says how tall it stands or lets it keep the stance of the first picture.
    assert "#FF00FF" in words["text"] and "upright" not in words["text"]
    # The mannequin comes first, already on the flat colour: that is the picture to paint over.
    size = round(archive.read(key)["versions"][base]["height"] * 100 / 1024)
    assert base64.b64decode(guide["inline_data"]["data"]) == mannequin.guide("attacco", (255, 0, 255), size)
    assert Image.open(io.BytesIO(base64.b64decode(sheet["inline_data"]["data"]))).size == (1536, 1024)
    made = subject["versions"][subject["in_use"]["attacco"]]
    assert made["base"] == base and not made["outdated"]


def test_nothing_is_painted_before_the_first_picture_is_chosen(client, google):
    key = client.post("/api/viandante/pronti", json={"name": "Andiboh"}).json()["key"]
    subject = paint(client, key, ["riposo"], count=2)
    assert len(subject["versions"]) == 2 and subject["in_use"] == {}
    answer = client.post(f"/api/viandante/soggetti/{key}/dipingi", json={"parts": ["attacco"]})
    assert answer.status_code == 409 and len(google.sent) == 2


def test_the_model_of_the_style_goes_with_every_picture_but_itself(client, google):
    key, base = with_base(client)
    state = client.put("/api/viandante/stile", json={"text": "Acquerello", "subject": key, "version": base}).json()
    assert state["style"] == "2" and state["styles"]["1"]["text"] == rules.FIRST_STYLE
    with_base(client, "Pieraldo")
    words, model = google.sent[-1]["contents"][0]["parts"]
    assert "The first attached picture is only the model of the style" in words["text"]
    assert base64.b64decode(model["inline_data"]["data"]) == archive.original(key, base).read_bytes()
    paint(client, key, ["magia"])
    assert len(google.sent[-1]["contents"][0]["parts"]) == 3  # the sheet of the base, which is the model already, and the mannequin
    # Going back to an old style does not make another one.
    assert client.put("/api/viandante/stile", json={"text": rules.FIRST_STYLE}).json()["style"] == "1"


def test_a_correction_changes_one_thing(client, google):
    key, base = with_base(client)
    subject = paint(client, key, [], correct=base, note="corna più corte")
    words, picture = google.sent[-1]["contents"][0]["parts"]
    assert "change only this: corna più corte" in words["text"]
    assert len(subject["versions"]) == 2 and subject["in_use"]["riposo"] == base  # one chooses it, or not


def test_a_gesture_in_ones_own_words_draws_the_pose_again(client, google):
    key, base = with_base(client)
    first = paint(client, key, ["difesa"])["in_use"]["difesa"]
    subject = paint(client, key, [], correct=first, note="spada davanti a sé, bastone in alto", gesture=True)
    parts = google.sent[-1]["contents"][0]["parts"]
    assert "new body position: spada davanti a sé, bastone in alto." in parts[0]["text"] and len(parts) == 2  # no mannequin
    made = subject["versions"][subject["in_use"]["difesa"]]
    assert made["base"] == base and "corrects" not in made
    paint(client, key, ["difesa"])  # it is remembered
    assert "bastone in alto" in google.sent[-1]["contents"][0]["parts"][0]["text"]
    refused = {"parts": [], "correct": base, "note": "seduto", "gesture": True}
    assert client.post(f"/api/viandante/soggetti/{key}/dipingi", json=refused).status_code == 409


def test_subjects_of_the_first_version_get_the_better_words():
    subject = archive.start_with("Andiboh")
    subject["parts"]["a-terra"]["words"] = "defeated and exhausted: down on the ground, eyes closed, peaceful, no wounds and no blood"
    assert "lying flat" in rules.pose_words(subject, "a-terra") and rules.guide_of(subject, "a-terra") == "a-terra"
    subject["parts"]["a-terra"]["words"] = "sleeping in a hammock"  # someone's own words are not touched
    assert rules.pose_words(subject, "a-terra") == "sleeping in a hammock" and rules.guide_of(subject, "a-terra") is None


def test_there_is_a_mannequin_for_every_pose():
    assert set(mannequin.POSES) >= set(rules.parts_of("personaggio")) - {"riposo"}
    for pose in mannequin.POSES:
        for size in (50, 90):  # whole, with some room around, whatever the size of the figure
            seen = ImageChops.difference(Image.open(io.BytesIO(mannequin.guide(pose, MAGENTA, size))),
                                         Image.new("RGB", (1024, 1024), MAGENTA)).getbbox()
            assert min(seen[0], seen[1], 1024 - seen[2], 1024 - seen[3]) > 8


@pytest.mark.parametrize("gesture,guide", [
    ("In ginocchio, stanco", "in-ginocchio"), ("seduto su un sasso", "seduto"), ("ginocchia piegate, spada in alto", None)])
def test_some_gestures_in_words_have_a_mannequin_too(gesture, guide):
    subject = archive.start_with("Andiboh")
    subject["parts"]["a-terra"]["gesture"] = gesture
    assert rules.guide_of(subject, "a-terra") == guide


def test_the_figure_lies_down_on_the_sheet_too():
    image = Image.new("RGBA", (100, 400), SKIN + (255,))
    standing, lying = (Image.open(io.BytesIO(mannequin.sheet(encoded(image, "WEBP"), lying))) for lying in (False, True))
    assert standing.getpixel((370, 60)) != standing.getpixel((5, 5)) and lying.getpixel((370, 60)) == lying.getpixel((5, 5))


def test_a_model_that_cannot_think_harder_is_asked_again(client, google):
    key, _ = with_base(client)
    google.answers.append(httpx.Response(400, json={"error": {"message": "Unknown name \"thinkingConfig\""}}))
    assert paint(client, key, ["magia"])["in_use"]["magia"]
    before, after = (b["generationConfig"] for b in google.sent[-2:])
    assert before["thinkingConfig"]["thinkingLevel"] == "high" and "thinkingConfig" not in after and "imageConfig" in after


def test_the_enemy_of_the_game_has_its_own_poses(client, google):
    key, _ = with_base(client, "Mangialumi")
    paint(client, key, ["bocca-spalancata"])
    assert "about to swallow the light" in google.sent[-1]["contents"][0]["parts"][0]["text"]
    assert "towards the left" in google.sent[-1]["contents"][0]["parts"][0]["text"]
    answer = client.post(f"/api/viandante/soggetti/{key}/pose", json={"label": "Che salta", "words": "jumping"})
    assert "che-salta" in answer.json()["subjects"][0]["parts"]


# Money --------------------------------------------------------------------------

def test_the_monthly_limit_holds(client, google):
    key = client.post("/api/viandante/pronti", json={"name": "Andiboh"}).json()["key"]
    client.put("/api/viandante/limite", json={"limit": 0.2})
    paint(client, key, ["riposo"], count=2)
    answer = client.post(f"/api/viandante/soggetti/{key}/dipingi", json={"parts": ["riposo"]})
    assert answer.status_code == 409 and "ne restano 0,04 €" in answer.json()["detail"]
    assert len(google.sent) == 2


def test_the_money_comes_back_only_if_nothing_was_painted(client, google):
    key = client.post("/api/viandante/pronti", json={"name": "Andiboh"}).json()["key"]
    google.answers = [httpx.Response(429, json={})]
    subject = paint(client, key, ["riposo"])
    assert archive.left() == archive.DEFAULT_LIMIT
    assert "429" in next(iter(subject["versions"].values()))["error"]
    # The line dropped while Google was painting: it may have been charged.
    lost = portraits.PortraitError("Google non risponde")
    lost.__cause__ = httpx.ReadTimeout("tempo scaduto")
    google.answers = [lost]
    paint(client, key, ["riposo"])
    assert archive.left() < archive.DEFAULT_LIMIT


def test_a_picture_that_cannot_be_cut_is_kept(client, google):
    key = client.post("/api/viandante/pronti", json={"name": "Andiboh"}).json()["key"]
    noisy = encoded(Image.effect_noise((600, 600), 90).convert("RGB"))
    google.answers = [httpx.Response(200, json={"candidates": [{"content": {"parts": [
        {"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(noisy).decode()}}]}}]})]
    version, info = next(iter(paint(client, key, ["riposo"])["versions"].items()))
    assert info["state"] == "failed" and archive.original(key, version).read_bytes() == noisy
    assert archive.left() < archive.DEFAULT_LIMIT


def test_places_are_asked_large_and_cost_more(client, google):
    key, _ = with_base(client, "Bosco delle luci")
    assert google.sent[0]["generationConfig"]["imageConfig"] == {"aspectRatio": "16:9", "imageSize": "2K"}
    assert archive.cost("ambiente") > archive.cost("nemico")
    # A model that refuses the size gets the same request without it.
    google.answers = [httpx.Response(400, text="unknown field imageSize")]
    subject = paint(client, key, ["terreno"])
    assert google.sent[-1]["generationConfig"]["imageConfig"] == {"aspectRatio": "16:9"}
    assert "terreno" in subject["in_use"]


# The archive ----------------------------------------------------------------------

def test_the_catalogue_explains_itself(client, google):
    key, version = with_base(client, "Mangialumi")
    client.post(f"/api/viandante/soggetti/{key}/{version}/punto", json={"name": "Luci", "x": 0.5, "y": 0.6, "r": 0.2})
    on_disk = json.loads((archive.bridge.data_folder() / "catalogue.json").read_text(encoding="utf-8"))
    assert on_disk == client.get("/api/viandante/catalogo").json()
    subject = on_disk["subjects"][0]
    assert subject["facing"] == "left" and "bosco" in subject["tags"]
    picture = subject["pictures"][0]
    assert picture["marks"] == {"luci": {"x": 0.5, "y": 0.6, "r": 0.2}} and picture["shows"] == "Mangialumi, riposo"
    assert (archive.bridge.data_folder() / picture["file"]).exists()
    package = zipfile.ZipFile(io.BytesIO(client.get("/api/viandante/pacchetto").content))
    assert set(package.namelist()) == {"mangialumi/riposo.webp", "catalogue.json"}


def test_a_version_set_aside_leaves_the_game_and_can_come_back(client, google):
    key, version = with_base(client)
    client.post(f"/api/viandante/soggetti/{key}/{version}/da-parte", json={"aside": True})
    assert archive.read(key)["in_use"] == {} and archive.ready(key, version).exists()
    client.post(f"/api/viandante/soggetti/{key}/{version}/usa")
    assert not archive.read(key)["versions"][version]["aside"]


def test_uploads_are_free(client):
    key = client.post("/api/viandante/soggetti", json={"name": "Oste", "kind": "personaggio", "description": "Un oste",
                                                       "tags": ["Locanda", " locanda "]}).json()["key"]
    data = base64.b64encode(figure((255, 255, 255), "PNG")).decode()
    state = client.post(f"/api/viandante/soggetti/{key}/carica",
                        json={"part": "riposo", "image": {"tipo": "image/png", "dati": data}}).json()
    subject = state["subjects"][0]
    assert next(iter(subject["versions"].values()))["state"] == "ready" and subject["tags"] == ["locanda"]
    assert state["left"] == archive.DEFAULT_LIMIT
    assert client.delete(f"/api/viandante/soggetti/{key}").status_code == 409  # it has pictures


def test_after_a_restart_nothing_waits_for_ever():
    key = archive.start_with("Andiboh")["key"]
    archive.add_version(key, "riposo")
    archive.recover()
    assert next(iter(archive.read(key)["versions"].values()))["state"] == "failed"


# The door and the borders of the module ---------------------------------------------

def test_the_factory_is_behind_the_password(client, monkeypatch):
    monkeypatch.setenv("LOCANDA_PAROLA_DORDINE", "sesamo")
    assert client.get("/api/viandante").status_code == 401
    assert client.get("/viandante", follow_redirects=False).status_code == 303


def test_no_paths_from_outside(client):
    for address in ("/viandante/static/..%2Froutes.py", "/api/viandante/immagini/..%2F..%2Fx/1.webp",
                    "/api/viandante/immagini/andiboh/..%2F1.webp"):
        assert client.get(address).status_code == 404
    with pytest.raises(LookupError):
        archive.folder("../andiboh")


def test_only_the_bridge_knows_the_locanda():
    """The factory must stay easy to move into a project of its own."""
    for file in Path(archive.__file__).parent.glob("*.py"):
        borrowed = re.findall(r"^\s*(?:from|import) app(?!\.viandante)\b.*", file.read_text(encoding="utf-8"), re.M)
        assert not borrowed or file.name == "bridge.py", f"{file.name}: {borrowed}"


# Inventing by answering questions ---------------------------------------------------

ANSWERS = [{"topic": "chi", "question": "Chi incontriamo?", "answer": "Una volpe mercante"},
           {"topic": "testa", "question": "E in testa?", "answer": "un cappello di carta."}]


@pytest.fixture
def claude(monkeypatch):
    """A Claude that gives back what the test wrote, and costs something."""
    class Fake:
        answers, asked = [], []

        async def risposta_json(self, bill, model, instructions, request, schema, **more):
            self.asked.append(json.loads(request))
            bill.costi["dollari"] += 0.01
            answer = self.answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

    fake = Fake()
    fake.answers, fake.asked = [], []
    monkeypatch.setattr(server, "master", fake)
    return fake


def test_the_ready_made_questions_cover_every_kind():
    for kind in rules.KINDS:
        mine = questions.BANK[kind]
        assert mine[0]["topic"] == "chi" and len({q["topic"] for q in mine}) == len(mine) >= 6
        assert all(q["question"] and len(set(q["ideas"])) == len(q["ideas"]) >= 5 for q in mine)


def test_claude_asks_only_what_is_not_decided(client, claude):
    claude.answers.append({"questions": [
        {"topic": "testa", "question": "Ancora la testa?", "ideas": ["Un elmo"]},
        {"topic": "colori", "question": "Quali colori?", "ideas": ["Già vista", " Blu  e oro ", "Blu e oro"]}]})
    found = client.post("/api/viandante/domande", json={"kind": "personaggio", "answers": ANSWERS, "seen": ["Già vista"]}).json()
    assert found["questions"] == [{"topic": "colori", "question": "Quali colori?", "ideas": ["Blu e oro"]}]
    assert "testa" not in claude.asked[0]["argomenti"] and claude.asked[0]["già_deciso"][0]["risposta"] == "Una volpe mercante"
    assert archive.left() == pytest.approx(3 - 0.01 * archive.MARGIN)


def test_other_ideas_for_the_same_question(client, claude):
    claude.answers.append({"questions": [{"topic": "chi", "question": "Chi?", "ideas": ["Un tasso", "Un riccio"]}]})
    found = client.post("/api/viandante/domande", json={"kind": "personaggio", "answers": ANSWERS, "again": {
        "topic": "chi", "question": "Chi?"}}).json()["questions"]
    assert found[0]["ideas"] == ["Un tasso", "Un riccio"] and claude.asked[0]["domanda"]["topic"] == "chi"


def test_the_answers_become_a_description(client, claude):
    wanted = {"kind": "personaggio", "answers": ANSWERS}
    claude.answers += [{"name": "Tilla", "description": "Una volpe con un cappello di carta.", "tags": ["volpe"]}, RuntimeError("giù")]
    assert client.post("/api/viandante/descrizione", json=wanted).json()["name"] == "Tilla"
    # Claude down: the answers one after the other.
    assert client.post("/api/viandante/descrizione", json=wanted).json() == {
        "name": "", "description": "Una volpe mercante. Un cappello di carta.", "tags": []}


def test_without_claude_or_money_the_page_goes_on(client, claude, monkeypatch):
    wanted = {"kind": "nemico", "answers": ANSWERS}
    client.put("/api/viandante/limite", json={"limit": 0})
    assert client.post("/api/viandante/domande", json=wanted).json() == {"questions": []}
    monkeypatch.setattr(server, "master", None)
    client.put("/api/viandante/limite", json={"limit": 3})
    assert client.post("/api/viandante/domande", json=wanted).json() == {"questions": []}
    assert claude.asked == []
    assert client.post("/api/viandante/descrizione", json={"kind": "nemico"}).status_code == 409
    assert client.post("/api/viandante/domande", json={"kind": "drago"}).status_code == 409


def test_a_pose_painted_again_takes_the_place_of_the_old_one(client, google):
    key, base = with_base(client)
    first = paint(client, key, ["attacco"])["in_use"]["attacco"]
    subject = paint(client, key, ["attacco"])
    second = subject["in_use"]["attacco"]
    assert second > first and first in subject["versions"]
    client.post(f"/api/viandante/soggetti/{key}/{first}/usa")
    assert archive.read(key)["in_use"]["attacco"] == first
    # The first picture of all changes only when a person says so.
    assert paint(client, key, ["riposo"])["in_use"]["riposo"] == base
