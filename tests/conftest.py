import pytest

import app.main as server
import app.stanze as stanze
from app import portraits


@pytest.fixture(autouse=True)
def ambiente_di_prova(monkeypatch, tmp_path):
    """Ogni test ha la sua cartella delle campagne, vuota, e il master spento.

    Il master vero non parte mai nei test, anche se nel .env c'e' una chiave.
    """
    monkeypatch.setenv("LOCANDA_CAMPAGNE", str(tmp_path / "campagne"))
    # A day out of every season: the default theme stays the usual Locanda,
    # whatever the real date. The tests about seasons choose their own day.
    monkeypatch.setenv("LOCANDA_OGGI", "2026-06-15")
    monkeypatch.setattr(server, "master", None)
    # No real Google key in the tests: the tests that need one set a fake one.
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(server, "locanda", server.Locanda())
    # Pieraldo's default faces (esempi/pieraldo/) stay out of the tests: a room
    # without portraits must really have none.
    monkeypatch.setattr(portraits, "DEFAULT_FOLDER", tmp_path / "pieraldo")


@pytest.fixture(autouse=True)
def quick_reading(monkeypatch):
    """In tests no TV reads aloud: stop waiting for the voice almost at once.

    The tests about reading pace set a long time themselves.
    """
    monkeypatch.setattr(stanze, "reading_time", lambda text: 0.05)
