"""Test dell'indirizzo per il telefono e del codice QR."""

from fastapi.testclient import TestClient

import app.main as server
from app import rete


def test_localhost_diventa_l_indirizzo_di_rete(monkeypatch):
    monkeypatch.setattr(rete, "indirizzo_locale", lambda: "192.168.1.20")
    assert rete.indirizzo_per_telefono("localhost", 8000, "/telefono/ABCD") == \
        "http://192.168.1.20:8000/telefono/ABCD"
    assert rete.indirizzo_per_telefono("127.0.0.1", 8000, "/x") == "http://192.168.1.20:8000/x"


def test_un_indirizzo_di_rete_resta_quello(monkeypatch):
    monkeypatch.setattr(rete, "indirizzo_locale", lambda: "192.168.1.20")
    # La smart TV apre gia' l'indirizzo del portatile: lo teniamo.
    assert rete.indirizzo_per_telefono("192.168.1.35", 8000, "/x") == "http://192.168.1.35:8000/x"
    assert rete.indirizzo_per_telefono("locanda.example", 80, "/x") == "http://locanda.example/x"


def test_senza_rete_resta_localhost(monkeypatch):
    monkeypatch.setattr(rete, "indirizzo_locale", lambda: None)
    assert rete.indirizzo_per_telefono("localhost", 8000, "/x") == "http://localhost:8000/x"


def test_il_qr_della_stanza(monkeypatch):
    monkeypatch.setattr(rete, "indirizzo_locale", lambda: "192.168.1.20")
    with TestClient(server.app, base_url="http://localhost:8000") as client:
        codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
        dati = client.get(f"/api/stanze/{codice}").json()
        assert dati["indirizzo_telefono"] == f"http://192.168.1.20:8000/telefono/{codice}"

        qr = client.get(f"/api/stanze/{codice}/qr")
        assert qr.status_code == 200
        assert qr.headers["content-type"] == "image/svg+xml"
        assert qr.text.startswith("<svg") and "xmlns" in qr.text
        assert client.get("/api/stanze/ZZZZ/qr").status_code == 404
