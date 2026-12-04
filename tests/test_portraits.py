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
