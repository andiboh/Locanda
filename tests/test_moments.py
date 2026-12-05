"""Key moments without an image are painted by Gemini (app/moments.py), bug of 5/12."""

import asyncio
import base64

import httpx
import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import cues, moments, portraits

PNG = b"\x89PNG momento"
STORY = "Le tre campane tacciono.\n[momento: terza-campana | DIN DON]\nAl suono della terza campana la porta si apre.\n\nFosco, cosa fai?"


@pytest.fixture
def client():
    with TestClient(server.app) as c:
        yield c


@pytest.fixture(autouse=True)
def forget():
    moments._asked.clear()
    yield
    moments._asked.clear()


def fake_google(monkeypatch):
    sent = []

    async def ask(body, model_name=None):
        sent.append(body)
        data = base64.b64encode(PNG).decode()
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [
            {"inlineData": {"mimeType": "image/png", "data": data}}]}}]})

    monkeypatch.setattr(portraits, "ask_google", ask)
    monkeypatch.setenv("GEMINI_API_KEY", "prova")
    return sent


def open_room(client):
    code = client.post("/api/campagne", json={"nome": "Serata", "master": "umano"}).json()["codice"]
    return code, server.locanda.trova(code)


def test_a_moment_without_image_is_painted_once_and_shown(client, monkeypatch):
    sent = fake_google(monkeypatch)
    code, room = open_room(client)
    text, directions = cues.split(STORY)
    # Still being written, its paragraph not closed: wait.
    half = text[:directions[0]["end"]]
    _, half_cues = cues.split(STORY.split("\n\n")[0])

    async def go(story, found, complete):
        started = moments.paint_missing(room, story, found, complete)
        await asyncio.gather(*moments._running)
        return started

    assert asyncio.run(go(half, half_cues, complete=False)) == []
    assert asyncio.run(go(text, directions, complete=False)) == ["terza-campana"]
    prompt = sent[0]["contents"][0]["parts"][0]["text"]
    assert "terza campana la porta si apre" in prompt and "No text" in prompt
    assert "terza-campana" in room.stato()["moments"]
    assert client.get(f"/api/stanze/{code}/momenti/terza-campana").content == PNG
    assert room.costi["scene"] == 1
    # Asked again, or with its image ready: never paid twice.
    assert asyncio.run(go(text, directions, complete=True)) == []
    assert len(sent) == 1


def test_without_ai_nothing_is_painted(client, monkeypatch):
    sent = fake_google(monkeypatch)
    code, room = open_room(client)
    room.scene_ai = False
    text, directions = cues.split(STORY)

    async def go():
        return moments.paint_missing(room, text, directions, complete=True)

    assert asyncio.run(go()) == [] and not sent
