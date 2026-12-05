"""The live story: the master's text on the TV while it is written (app/story_stream.py)."""

from itertools import pairwise

import pytest
from fastapi.testclient import TestClient

import app.main as server
from app.master import Master
from app.story_stream import visible_part
from tests.aiuti import FintoClient, partita_iniziata
from tests.test_master import blocco_testo, risposta, strumento


@pytest.fixture
def client():
    with TestClient(server.app) as c:
        yield c


def test_only_whole_sentences_go_on_screen():
    assert visible_part("La porta cigola. Dietro c'e' una") == "La porta cigola."
    assert visible_part("Nessuna frase finita") == ""
    # The end of the text is not the end of a sentence: more words may follow.
    assert visible_part("La porta cigola.") == ""
    assert visible_part("Mastro Oreste: «Benvenuti!»\n") == "Mastro Oreste: «Benvenuti!»"
    # The "Tocca a" line is for the server only.
    assert visible_part("Cosa fate?\nTocca a: chiunque.\n") == "Cosa fate?"
    assert visible_part("Cosa fate?\n**Tocca a: Brina**\n") == "Cosa fate?"


def receive_until(ws, condition, most=200):
    seen = []
    for _ in range(most):
        message = ws.receive_json()
        seen.append(message)
        if condition(message):
            return seen
    raise AssertionError("Messaggio atteso non arrivato")


def test_the_story_arrives_sentence_by_sentence(client, monkeypatch):
    racconto = ("La nebbia sale dal fiume e copre il molo.\n\nUna lanterna si accende sulla nave. "
                "Qualcuno vi chiama.\n\nCosa fate?\nTocca a: chiunque")
    finto = FintoClient([
        risposta("tool_use", blocco_testo("Il ponte trema sotto i vostri piedi. Una tavola cede!"),
                 strumento("t1", "tira_dado", {"facce": 20, "numero": 1, "modificatore": 0, "motivo": "Il ponte"})),
        risposta("end_turn", blocco_testo(racconto)),
    ])
    monkeypatch.setattr(server, "master", Master(finto))
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    partita_iniziata(codice, "brina")

    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        tv.receive_json()
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Attraverso il ponte"})
        seen = receive_until(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master"
                             and m["voce"]["testo"].startswith("La nebbia"))

    live = [m for m in seen if m["tipo"] == "racconto"]
    finals = [m["voce"] for m in seen if m["tipo"] == "voce" and m["voce"]["tipo"] == "master"]
    # Two pieces: the one before the die, then the one after.
    assert [f["testo"][:9] for f in finals] == ["Il ponte ", "La nebbia"]
    first = [m for m in live if m["id"] == finals[0]["live"]]
    second = [m for m in live if m["id"] == finals[1]["live"]]
    assert finals[0]["live"] != finals[1]["live"]
    # The first sentence goes alone, before the rest is written.
    assert first[0]["testo"] == "Il ponte trema sotto i vostri piedi."
    assert second[0]["testo"] == "La nebbia sale dal fiume e copre il molo."
    # It only grows, and the "Tocca a" line never reaches the screen.
    texts = [m["testo"] for m in second]
    assert all(b.startswith(a) for a, b in pairwise(texts))
    assert texts[-1] == finals[1]["testo"] == racconto.split("\nTocca a")[0]
    assert not any("Tocca a" in m["testo"] for m in live)
    # The die comes after the first piece is complete.
    order = [m["tipo"] if m["tipo"] != "voce" else m["voce"]["tipo"] for m in seen]
    assert order.index("dado") > order.index("master")


def test_a_failed_turn_takes_the_unfinished_piece_away(client, monkeypatch):
    finto = FintoClient([
        risposta("tool_use", blocco_testo("Il vento soffia forte. Le vele"),
                 strumento("t1", "concludi_avventura", {"titolo": "Fine"})),
        RuntimeError("la connessione cade"),
    ])
    monkeypatch.setattr(server, "master", Master(finto))
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    partita_iniziata(codice, "brina")

    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        tv.receive_json()
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Issiamo le vele"})
        seen = receive_until(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "sistema")

    live = [m for m in seen if m["tipo"] == "racconto"]
    assert live[0]["testo"] == "Il vento soffia forte."
    assert live[-1] == {"tipo": "racconto", "id": live[0]["id"], "annullato": True}


def test_the_voice_reads_a_piece_of_the_story_being_written(client, monkeypatch):
    from app import voce
    monkeypatch.setenv("GOOGLE_TTS_API_KEY", "finta")
    letti = []

    async def sintetizza_finto(testo):
        letti.append(testo)
        return b"mp3"
    monkeypatch.setattr(voce, "sintetizza", sintetizza_finto)
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    stanza = server.locanda.trova(codice)
    stanza.voce = "a_consumo"
    stanza.live_text = "La nebbia sale dal fiume. Una lanterna si accende."
    assert client.post(f"/api/stanze/{codice}/voce", json={"testo": "Una lanterna si accende."}).status_code == 200
    assert letti == ["Una lanterna si accende."]
    # A piece of something else is still refused.
    assert client.post(f"/api/stanze/{codice}/voce", json={"testo": "Leggimi questo."}).status_code == 404
