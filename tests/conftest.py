import pytest

import app.main as server
import app.stanze as stanze


@pytest.fixture(autouse=True)
def ambiente_di_prova(monkeypatch, tmp_path):
    """Ogni test ha la sua cartella delle campagne, vuota, e il master spento.

    Il master vero non parte mai nei test, anche se nel .env c'e' una chiave.
    """
    monkeypatch.setenv("LOCANDA_CAMPAGNE", str(tmp_path / "campagne"))
    monkeypatch.setattr(server, "master", None)
    monkeypatch.setattr(server, "locanda", server.Locanda())


@pytest.fixture(autouse=True)
def quick_reading(monkeypatch):
    """In tests no TV reads aloud: stop waiting for the voice almost at once.

    The tests about reading pace set a long time themselves.
    """
    monkeypatch.setattr(stanze, "reading_time", lambda text: 0.05)
