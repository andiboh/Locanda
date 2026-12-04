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


def test_portrait_made_saved_and_counted(client, monkeypatch):
    sent = fake_google(monkeypatch, [(200, image_answer(thought=True))])
    codice, stanza = open_room(client)
    risposta = client.post(f"/api/stanze/{codice}/ritratti",
                           json={"nome": "Mastro Oreste", "descrizione": "locandiere con i baffi"})
    assert risposta.status_code == 200 and risposta.json()["ritratto"] == "mastro-oreste"
    # The final image, not the draft the model made while thinking.
    assert (portraits.folder(stanza.campagna) / "mastro-oreste.png").read_bytes() == PNG
    assert "mastro-oreste" in stanza.stato()["portraits"]
    assert stanza.costi["ritratti"] == 1 and stanza.costi["dollari"] > 0
    prompt_text = sent[0]["contents"][0]["parts"][0]["text"]
    assert "Mastro Oreste" in prompt_text and "locandiere con i baffi" in prompt_text


def test_portrait_made_again_replaces_the_old_one(client, monkeypatch):
    fake_google(monkeypatch, [(200, image_answer())])
    codice, stanza = open_room(client)
    folder = portraits.folder(stanza.campagna)
    folder.mkdir()
    (folder / "master.jpg").write_bytes(b"vecchio")
    assert client.post(f"/api/stanze/{codice}/ritratti", json={"nome": "master"}).status_code == 200
    assert sorted(f.name for f in folder.iterdir()) == ["master.png"]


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
