"""Portraits: images in the campaign's ritratti/ folder, served only by known name."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import campagne, master, portraits

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.fixture
def client():
    with TestClient(server.app) as c:
        yield c


def open_room(client):
    codice = client.post("/api/campagne", json={"nome": "Ritratti", "master": "umano"}).json()["codice"]
    return codice, server.locanda.trova(codice)


def test_no_folder_no_portraits(client):
    codice, stanza = open_room(client)
    assert stanza.stato()["portraits"] == {}
    assert client.get(f"/api/stanze/{codice}/ritratti/franco").status_code == 404


def test_portraits_listed_and_served(client):
    codice, stanza = open_room(client)
    folder = portraits.folder(stanza.campagna)
    folder.mkdir()
    (folder / "Mastro-Oreste.PNG").write_bytes(PNG)
    (folder / "master.webp").write_bytes(b"RIFF")
    (folder / "appunti.txt").write_text("non e' un ritratto")
    found = stanza.stato()["portraits"]
    assert sorted(found) == ["master", "mastro-oreste"]
    assert all(isinstance(v, int) for v in found.values())
    risposta = client.get(f"/api/stanze/{codice}/ritratti/mastro-oreste")
    assert risposta.status_code == 200 and risposta.content == PNG
    # Only names in the list: no other files, no paths out of the folder.
    assert client.get(f"/api/stanze/{codice}/ritratti/appunti").status_code == 404
    assert client.get(f"/api/stanze/{codice}/ritratti/..%2Fpersonaggi.json").status_code == 404
    assert client.get("/api/stanze/ZZZZ/ritratti/master").status_code == 404


def test_slug_is_the_folder_rule():
    assert portraits.slug("Mastro Oreste") == "mastro-oreste"
    assert portraits.slug("Nonna Elena") == campagne.da_nome_a_id("Nonna Elena")


def test_the_master_writes_lines_the_tv_understands():
    """The example line in the instructions is recognised by the same pattern used on the TV."""
    js = (Path(__file__).parent.parent / "app" / "static" / "comic.js").read_text(encoding="utf-8")
    assert "Mastro Oreste: «Benvenuti" in master.ISTRUZIONI.replace("\\\n", "").replace("\n", " ")
    # The JavaScript pattern, translated: a name of at most five words, a colon, a quote.
    pattern = re.search(r"const LINE = /(.+)/;", js).group(1)
    line = re.compile(pattern.replace("[\\s\\S]", "[\\s\\S]"))
    assert line.match("Mastro Oreste: «Benvenuti, viandanti!»")
    assert line.match("La straniera: «Non fidatevi di lui.»")
    assert not line.match("Il locandiere alza gli occhi: e' stanco.")


def fake_google(monkeypatch, answers):
    """Google replaced by a list of answers, given in order; the requests are kept."""
    import httpx
    sent = []

    async def ask(body):
        sent.append(body)
        status, payload = answers.pop(0)
        return httpx.Response(status, json=payload) if isinstance(payload, dict) else httpx.Response(status, text=payload)

    monkeypatch.setattr(portraits, "ask_google", ask)
    monkeypatch.setenv("GEMINI_API_KEY", "prova")
    return sent


def image_answer(data=PNG, thought=False):
    import base64
    parts = [{"text": "Ecco il ritratto."}]
    if thought:
        parts.append({"inlineData": {"mimeType": "image/png", "data": base64.b64encode(b"bozza").decode()}, "thought": True})
    parts.append({"inlineData": {"mimeType": "image/png", "data": base64.b64encode(data).decode()}})
    return {"candidates": [{"content": {"parts": parts}}]}


def test_no_key_no_portrait(client, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    codice, stanza = open_room(client)
    assert stanza.stato()["portraits_can_generate"] is False
    risposta = client.post(f"/api/stanze/{codice}/ritratti", json={"nome": "Mastro Oreste"})
    assert risposta.status_code == 502 and "GEMINI_API_KEY" in risposta.json()["detail"]


def test_portrait_drafted_then_kept(client, monkeypatch):
    """Google's image is first a version in the history, shown on the TV; it
    becomes the portrait only when kept."""
    sent = fake_google(monkeypatch, [(200, image_answer(thought=True))])
    codice, stanza = open_room(client)
    risposta = client.post(f"/api/stanze/{codice}/ritratti",
                           json={"nome": "Mastro Oreste", "descrizione": "locandiere con i baffi"})
    assert risposta.status_code == 200 and risposta.json()["bozza"] == "mastro-oreste"
    version = risposta.json()["versione"]
    # Not yet a portrait: the screens do not see it.
    assert "mastro-oreste" not in stanza.stato()["portraits"]
    # The final image, not the draft the model made while thinking.
    bozza = client.get(f"/api/stanze/{codice}/ritratti/bozze/mastro-oreste/{version}")
    assert bozza.status_code == 200 and bozza.content == PNG
    # The portrait has its own line in the bill: "dollari" is only the master.
    assert stanza.costi["ritratti"] == 1 and stanza.costi["dollari_ritratti"] > 0
    assert stanza.costi["dollari"] == 0
    prompt_text = sent[0]["contents"][0]["parts"][0]["text"]
    assert "Mastro Oreste" in prompt_text and "locandiere con i baffi" in prompt_text
    assert "medieval" in prompt_text and "Iconic" in prompt_text
    # The fixed rules come last, after the description, so it cannot override them:
    # one plain background for everyone, and no frame (the app draws it).
    assert prompt_text.endswith(portraits.RULES)
    assert prompt_text.index("locandiere con i baffi") < prompt_text.index("Fixed rules")
    assert portraits.BACKGROUND_COLOUR in portraits.RULES and "No frame" in portraits.RULES
    assert "even if an attached image has one" in portraits.RULES

    # "Tieni questo": now it is the portrait, and it stays in the history.
    assert client.post(f"/api/stanze/{codice}/ritratti/mastro-oreste/tieni",
                       json={"versione": version}).status_code == 200
    assert "mastro-oreste" in stanza.stato()["portraits"]
    assert client.get(f"/api/stanze/{codice}/ritratti/mastro-oreste").content == PNG
    assert client.get(f"/api/stanze/{codice}/ritratti/bozze/mastro-oreste").json()["versioni"] == [version]


def test_pieraldo_innkeeper_portrait(client, monkeypatch):
    """The innkeeper is Pieraldo's second face: its own key, and Google is told who he is."""
    sent = fake_google(monkeypatch, [(200, image_answer())])
    codice, stanza = open_room(client)
    risposta = client.post(f"/api/stanze/{codice}/ritratti",
                           json={"nome": "master-locandiere", "descrizione": "Pieraldo, un merlo mago"})
    assert risposta.status_code == 200 and risposta.json()["bozza"] == "master-locandiere"
    prompt_text = sent[0]["contents"][0]["parts"][0]["text"]
    assert "The character: the innkeeper. Pieraldo, un merlo mago" in prompt_text
    assert "innkeeper of the inn" in prompt_text and "dungeon master" not in prompt_text


def test_the_repository_has_both_faces_of_pieraldo():
    found = {f.stem for f in portraits.campagne.RADICE.joinpath("esempi", "pieraldo").iterdir()
             if f.suffix.lower() in portraits.PORTRAIT_TYPES}
    assert {portraits.MASTER, portraits.INNKEEPER} <= found


def test_every_version_is_kept(client, monkeypatch):
    """December fourth: the first of two portraits was lost. Now every image stays,
    and any of them can become the portrait."""
    first, second = b"\x89PNG prima" + b"\x00" * 8, b"\x89PNG seconda" + b"\x00" * 8
    fake_google(monkeypatch, [(200, image_answer(first)), (200, image_answer(second))])
    codice, stanza = open_room(client)
    one = client.post(f"/api/stanze/{codice}/ritratti", json={"nome": "master"}).json()["versione"]
    two = client.post(f"/api/stanze/{codice}/ritratti", json={"nome": "master"}).json()["versione"]
    assert client.get(f"/api/stanze/{codice}/ritratti/bozze/master").json()["versioni"] == [two, one]
    # Going back to the first one.
    client.post(f"/api/stanze/{codice}/ritratti/master/tieni", json={"versione": one})
    assert client.get(f"/api/stanze/{codice}/ritratti/master").content == first
    # Without a version, the newest.
    client.post(f"/api/stanze/{codice}/ritratti/master/tieni")
    assert client.get(f"/api/stanze/{codice}/ritratti/master").content == second
    assert client.post(f"/api/stanze/{codice}/ritratti/master/tieni",
                       json={"versione": "123"}).status_code == 404


def test_old_flat_drafts_become_versions(client):
    """The drafts saved by the previous version (bozze/<name>.png) are not lost."""
    codice, stanza = open_room(client)
    old = portraits.drafts_folder(stanza.campagna)
    old.mkdir(parents=True)
    (old / "master.png").write_bytes(PNG)
    versions = client.get(f"/api/stanze/{codice}/ritratti/bozze/master").json()["versioni"]
    assert len(versions) == 1
    assert client.get(f"/api/stanze/{codice}/ritratti/bozze/master/{versions[0]}").content == PNG


def test_kept_portrait_replaces_the_old_one(client, monkeypatch):
    fake_google(monkeypatch, [(200, image_answer())])
    codice, stanza = open_room(client)
    folder = portraits.folder(stanza.campagna)
    folder.mkdir()
    (folder / "master.jpg").write_bytes(b"vecchio")
    assert client.post(f"/api/stanze/{codice}/ritratti", json={"nome": "master"}).status_code == 200
    # While it is a draft the old portrait stays.
    assert (folder / "master.jpg").exists()
    assert client.post(f"/api/stanze/{codice}/ritratti/master/tieni").status_code == 200
    assert sorted(f.name for f in folder.iterdir() if f.is_file()) == ["master.png"]


def test_version_thrown_away_only_when_asked(client, monkeypatch):
    fake_google(monkeypatch, [(200, image_answer())])
    codice, stanza = open_room(client)
    version = client.post(f"/api/stanze/{codice}/ritratti", json={"nome": "Luna"}).json()["versione"]
    assert client.delete(f"/api/stanze/{codice}/ritratti/bozze/luna/{version}").status_code == 200
    assert client.get(f"/api/stanze/{codice}/ritratti/bozze/luna/{version}").status_code == 404
    assert client.get(f"/api/stanze/{codice}/ritratti/bozze/luna").json()["versioni"] == []
    assert stanza.stato()["portraits"] == {}
    # Strange names and versions are refused, not turned into paths.
    assert client.get(f"/api/stanze/{codice}/ritratti/bozze/..%2F..%2Fpersonaggi").status_code == 404
    assert client.get(f"/api/stanze/{codice}/ritratti/bozze/luna/..%2Fx").status_code == 404


def test_own_image_used_as_it_is(client, monkeypatch):
    """Miryam's question: her own drawing, used as it is. No Google, no cost."""
    import base64
    sent = fake_google(monkeypatch, [])
    codice, stanza = open_room(client)
    image = {"tipo": "image/png", "dati": base64.b64encode(PNG).decode()}
    risposta = client.post(f"/api/stanze/{codice}/ritratti", json={"nome": "Luna", "modo": "carica", "foto": image})
    assert risposta.status_code == 200 and risposta.json()["costo"] == 0
    assert sent == [] and stanza.costi.get("ritratti", 0) == 0
    client.post(f"/api/stanze/{codice}/ritratti/luna/tieni", json={"versione": risposta.json()["versione"]})
    assert client.get(f"/api/stanze/{codice}/ritratti/luna").content == PNG
    # Without an image there is nothing to use.
    assert client.post(f"/api/stanze/{codice}/ritratti", json={"nome": "Luna", "modo": "carica"}).status_code == 400


def test_drawing_redrawn_in_the_house_style(client, monkeypatch):
    import base64
    sent = fake_google(monkeypatch, [(200, image_answer())])
    codice, _ = open_room(client)
    image = {"tipo": "image/png", "dati": base64.b64encode(PNG).decode()}
    client.post(f"/api/stanze/{codice}/ritratti", json={"nome": "Luna", "foto": image, "riferimento": "disegno"})
    assert "drawing of this character" in sent[0]["contents"][0]["parts"][0]["text"]


def test_image_options_refused_then_plain(client, monkeypatch):
    """The real answer of December fourth: the size options refused with an error 400.

    The portrait must still be made, asking again with fewer options.
    """
    refused = ('{"error": {"code": 400, "message": "Invalid value at '
               "'generation_config.response_format.image.aspect_ratio' "
               '(type.googleapis.com/google.ai.generativelanguage.v1.ImageResponseFormat.AspectRatio), \\"1:1\\""}}')
    unknown = '{"error": {"code": 400, "message": "Unknown name \\"imageConfig\\" at generation_config"}}'
    sent = fake_google(monkeypatch, [(400, unknown), (200, image_answer())])
    codice, _ = open_room(client)
    assert client.post(f"/api/stanze/{codice}/ritratti", json={"nome": "Luna"}).status_code == 200
    assert "imageConfig" in sent[0]["generationConfig"] and "imageConfig" not in sent[1]["generationConfig"]
    assert portraits.refuses_options(refused)
    # An error about something else (a wrong key, a refused prompt) is not retried.
    assert not portraits.refuses_options('{"error": {"code": 400, "message": "API key not valid"}}')


def test_refused_or_wrong_answers(client, monkeypatch):
    fake_google(monkeypatch, [(200, {"candidates": [{"content": {"parts": [{"text": "No."}]}}]}), (403, "chiave")])
    codice, _ = open_room(client)
    risposta = client.post(f"/api/stanze/{codice}/ritratti", json={"nome": "Luna"})
    assert risposta.status_code == 502 and "immagine" in risposta.json()["detail"]
    risposta = client.post(f"/api/stanze/{codice}/ritratti", json={"nome": "Luna"})
    assert risposta.status_code == 502 and "403" in risposta.json()["detail"]
    # A photo must be an image.
    risposta = client.post(f"/api/stanze/{codice}/ritratti",
                           json={"nome": "Luna", "foto": {"tipo": "application/pdf", "dati": "AAAA"}})
    assert risposta.status_code == 400


def test_photo_goes_to_google(client, monkeypatch):
    import base64
    sent = fake_google(monkeypatch, [(200, image_answer())])
    codice, _ = open_room(client)
    foto = "data:image/jpeg;base64," + base64.b64encode(b"foto").decode()
    assert client.post(f"/api/stanze/{codice}/ritratti",
                       json={"nome": "Nonna Elena", "foto": {"tipo": "image/jpeg", "dati": foto}}).status_code == 200
    parts = sent[0]["contents"][0]["parts"]
    assert parts[1]["inline_data"]["data"] == base64.b64encode(b"foto").decode()
    assert "photo" in parts[0]["text"]


def test_long_description_reaches_google(client, monkeypatch):
    """A detailed description (well over the old 600 characters) arrives whole."""
    sent = fake_google(monkeypatch, [(200, image_answer())])
    codice, _ = open_room(client)
    long_text = "Un locandiere saggio e potente, " * 45 + "con una lanterna che brilla in mano."
    assert 1400 < len(long_text) < portraits.DESCRIPTION_LIMIT
    risposta = client.post(f"/api/stanze/{codice}/ritratti", json={"nome": "master", "descrizione": long_text})
    assert risposta.status_code == 200
    assert "con una lanterna che brilla in mano." in sent[0]["contents"][0]["parts"][0]["text"]

def test_drawn_faces_share_the_background_of_google_portraits():
    """The portraits made by Google and the faces drawn by the TV stand on the same colour."""
    from pathlib import Path
    js = (Path(__file__).parent.parent / "app" / "static" / "comic.js").read_text()
    assert f'PARCHMENT = "{portraits.BACKGROUND_COLOUR.lower()}"' in js
