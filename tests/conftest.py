import pytest

import app.main as server


@pytest.fixture(autouse=True)
def master_spento(monkeypatch):
    """Nei test il master vero non parte mai, anche se nel .env c'e' una chiave."""
    monkeypatch.setattr(server, "master", None)
