import random

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import dadi
from app.main import app


@pytest.fixture
def client():
    # Usato come "with", il TestClient tiene un solo ciclo di eventi per tutti
    # i WebSocket del test, come succede nel server vero.
    with TestClient(app) as c:
        yield c


def crea_stanza(client) -> str:
    risposta = client.post("/api/campagne", json={"nome": "Prova"})
    assert risposta.status_code == 200
    return risposta.json()["codice"]


def test_pagine_rispondono(client):
    codice = crea_stanza(client)
    for indirizzo in ["/", f"/tv/{codice}", f"/telefono/{codice}"]:
        assert client.get(indirizzo).status_code == 200


def test_stanza_inesistente(client):
    assert client.get("/api/stanze/ZZZZ").status_code == 404
    with pytest.raises(WebSocketDisconnect) as errore:
        with client.websocket_connect("/ws/ZZZZ") as ws:
            ws.receive_json()
    assert errore.value.code == 4404


def test_personaggi_nella_stanza(client):
    codice = crea_stanza(client)
    dati = client.get(f"/api/stanze/{codice.lower()}").json()
    assert {k: p["nome"] for k, p in dati["personaggi"].items()} == {"brina": "Brina", "tobia": "Tobia"}
    assert not dati["personaggi"]["brina"]["occupato"]

    # Quando un telefono sceglie Brina, gli altri vedono che e' gia' presa.
    with client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        assert telefono.receive_json()["stato"]["al_tavolo"] == []
        telefono.send_json({"tipo": "pronto"})  # premuto Inizia: ora e' al tavolo
        assert telefono.receive_json()["stato"]["al_tavolo"] == ["brina"]
        dati = client.get(f"/api/stanze/{codice}").json()
        assert dati["personaggi"]["brina"]["occupato"]
        assert not dati["personaggi"]["tobia"]["occupato"]
    # Spento il telefono, il posto si libera ma Brina resta tra chi gioca.
    dati = client.get(f"/api/stanze/{codice}").json()
    assert not dati["personaggi"]["brina"]["occupato"]


def test_azione_dal_telefono_arriva_alla_tv(client):
    codice = crea_stanza(client)
    with client.websocket_connect(f"/ws/{codice}") as tv:
        assert tv.receive_json()["tipo"] == "stato"
        with client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
            stato = telefono.receive_json()["stato"]
            assert stato["personaggi"]["brina"]["pf"] == 10

            telefono.send_json({"tipo": "azione", "testo": "  Accendo una luce nel vicolo  "})
            voce = tv.receive_json()["voce"]
            assert voce == {"tipo": "azione", "autore": "Brina", "testo": "Accendo una luce nel vicolo"}



def test_chi_entra_dopo_vede_il_diario(client):
    codice = crea_stanza(client)
    with client.websocket_connect(f"/ws/{codice}?personaggio=tobia") as telefono:
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Entro nella locanda"})
        telefono.receive_json()
    with client.websocket_connect(f"/ws/{codice}") as tv:
        diario = tv.receive_json()["stato"]["diario"]
    assert [v["testo"] for v in diario] == ["Entro nella locanda"]


def test_personaggio_sconosciuto_rifiutato(client):
    codice = crea_stanza(client)
    with pytest.raises(WebSocketDisconnect) as errore:
        with client.websocket_connect(f"/ws/{codice}?personaggio=gandalf") as ws:
            ws.receive_json()
    assert errore.value.code == 4400


def test_dado():
    rng = random.Random(42)
    for _ in range(100):
        r = dadi.tira(20, modificatore=3, rng=rng)
        assert 1 <= r["tiro"] <= 20
        assert r["totale"] == r["tiro"] + 3
    r = dadi.tira(4, modificatore=1, numero=3, rng=rng)
    assert len(r["tiri"]) == 3 and r["totale"] == sum(r["tiri"]) + 1
    with pytest.raises(ValueError):
        dadi.tira(7)
    with pytest.raises(ValueError):
        dadi.tira(6, numero=0)


def test_la_tv_cambia_il_tema_per_tutta_la_stanza(client):
    codice = crea_stanza(client)
    with client.websocket_connect(f"/ws/{codice}") as tv:
        stato = tv.receive_json()["stato"]
        assert stato["tema"] == "locanda"
        assert "luna" in stato["temi"]
        with client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
            telefono.receive_json()
            tv.send_json({"tipo": "tema", "tema": "luna"})
            assert telefono.receive_json() == {"tipo": "tema", "tema": "luna"}
            tv.send_json({"tipo": "tema", "tema": "inesistente"})  # ignorato
            telefono.send_json({"tipo": "tema", "tema": "marea"})  # i telefoni non possono
            telefono.send_json({"tipo": "azione", "testo": "Ciao"})
            assert telefono.receive_json()["tipo"] == "voce"
    with client.websocket_connect(f"/ws/{codice}") as tv:
        assert tv.receive_json()["stato"]["tema"] == "luna"
