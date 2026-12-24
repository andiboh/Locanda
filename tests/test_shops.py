"""The shops without the Locanda: same routes, same data, no game, never open to anybody."""

import importlib
import sys

import pytest
from fastapi.testclient import TestClient

from app import accesso


@pytest.fixture
def shops(monkeypatch):
    monkeypatch.setenv("LOCANDA_PAROLA_DORDINE", "lanterna")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    sys.modules.pop("app.shops", None)
    module = importlib.import_module("app.shops")
    monkeypatch.setattr(module, "master", None)  # a .env with a real key must not count here
    yield module
    sys.modules.pop("app.shops", None)


@pytest.fixture
def keeper(shops):
    with TestClient(shops.app) as c:
        c.cookies.set(accesso.NOME_COOKIE, accesso.gettone())
        yield c


def test_it_does_not_start_without_a_password(monkeypatch):
    # Empty and not deleted: load_dotenv would put back the one of a real .env.
    monkeypatch.setenv("LOCANDA_PAROLA_DORDINE", "")
    sys.modules.pop("app.shops", None)
    with pytest.raises(RuntimeError, match="LOCANDA_PAROLA_DORDINE"):
        importlib.import_module("app.shops")


def test_the_management_needs_the_password(shops):
    with TestClient(shops.app) as c:
        for path in ("/gestione", "/personali", "/bottega", "/docs"):
            assert c.get(path, follow_redirects=False).status_code == 303
        assert c.get("/api/botteghe").status_code == 401
        assert c.post("/api/accesso", json={"parola": "lanterna"}).status_code == 200
        assert c.get("/api/botteghe").status_code == 200


def test_the_locanda_is_not_there(keeper):
    assert keeper.get("/", follow_redirects=False).headers["location"] == "/gestione"
    assert keeper.get("/api/gestione").json()["locanda"] is False
    for path in ("/pixel", "/tv/ABCD", "/api/campagne"):
        assert keeper.get(path).status_code == 404


def test_both_shops_work(keeper):
    code = keeper.post("/api/botteghe", json={"name": "Pranzo", "limit": 5}).json()["code"]
    assert keeper.get(f"/api/botteghe/{code}/qr").status_code == 200
    created = keeper.post("/api/personali", json={
        "owner": "Prova", "keeper": "Io", "password": "parola segreta", "kind": "atelier",
        "address": "atelier.example.com"})
    assert created.status_code == 200
    # A guest and an owner have no password of the Locanda, only their own key.
    keeper.cookies.clear()
    assert keeper.get(f"/api/bottega/{code}").status_code == 200
    assert keeper.post("/api/di/prova/entra", json={"password": "parola segreta"}).status_code == 200
    assert keeper.get("/api/di/prova").status_code == 200
    # From the address of the atelier there is the atelier and nothing else.
    own = {"host": "atelier.example.com"}
    assert keeper.get("/", headers=own, follow_redirects=False).headers["location"] == "/di/prova"
    assert keeper.get("/gestione", headers=own).status_code == 404
