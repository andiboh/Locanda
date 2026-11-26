import pytest

import app.main as server


@pytest.fixture(autouse=True)
def ambiente_di_prova(monkeypatch, tmp_path):
    """Ogni test ha la sua cartella delle campagne, vuota, e il master spento.

    Il master vero non parte mai nei test, anche se nel .env c'e' una chiave.
    """
    monkeypatch.setenv("LOCANDA_CAMPAGNE", str(tmp_path / "campagne"))
    monkeypatch.setattr(server, "master", None)
    monkeypatch.setattr(server, "locanda", server.Locanda())
