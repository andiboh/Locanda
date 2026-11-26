"""Test del master senza chiamare davvero Claude.

Al posto del client di Anthropic usiamo un finto client che restituisce
risposte preparate in anticipo. Cosi' verifichiamo il ciclo agentico
(richiesta di strumento, esecuzione, risposta finale) senza spendere nulla.
"""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app.main as server
from app.master import Master


def blocco_testo(t):
    return SimpleNamespace(type="text", text=t)


def strumento(id_, nome, dati):
    return SimpleNamespace(type="tool_use", id=id_, name=nome, input=dati)


def risposta(stop_reason, *blocchi):
    usage = SimpleNamespace(input_tokens=1000, output_tokens=200,
                            cache_creation_input_tokens=0, cache_read_input_tokens=500)
    return SimpleNamespace(stop_reason=stop_reason, content=list(blocchi), usage=usage)


class FintoClient:
    """Imita client.beta.messages.create e ricorda le richieste ricevute."""

    def __init__(self, risposte):
        self.risposte = list(risposte)
        self.richieste = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    async def _create(self, **parametri):
        # Copiamo la lista: la storia vera continua a crescere dopo la chiamata.
        self.richieste.append({**parametri, "messages": list(parametri["messages"])})
        esito = self.risposte.pop(0)
        if isinstance(esito, Exception):
            raise esito
        return esito


@pytest.fixture
def client():
    # Usato come "with", il TestClient tiene un solo ciclo di eventi per tutti i
    # WebSocket: serve perche' il turno del master gira in sottofondo.
    with TestClient(server.app) as c:
        yield c


@pytest.fixture
def con_master(monkeypatch):
    def installa(risposte):
        finto = FintoClient(risposte)
        monkeypatch.setattr(server, "master", Master(finto))
        return finto
    return installa


def ricevi_fino_a(ws, condizione, massimo=20):
    for _ in range(massimo):
        messaggio = ws.receive_json()
        if condizione(messaggio):
            return messaggio
    raise AssertionError("Messaggio atteso non arrivato")


def test_turno_con_strumenti(con_master, client):
    finto = con_master([
        risposta("tool_use",
                 blocco_testo("Vediamo se Brina se ne accorge."),
                 strumento("t1", "tira_dado", {"chi": "brina", "facce": 20, "modificatore": 1, "motivo": "Percezione"})),
        risposta("tool_use",
                 strumento("t2", "modifica_pf", {"personaggio": "tobia", "variazione": -3, "motivo": "trappola"}),
                 strumento("t3", "cambia_scena", {"titolo": "Il molo dei Fanali"})),
        risposta("end_turn", blocco_testo("Una lama scatta dal legno del molo. Cosa fate?")),
    ])
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]

    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        tv.receive_json()
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Guardo il molo"})

        dado = ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "dado")
        assert dado["voce"]["autore"] == "Brina"
        assert dado["voce"]["risultato"]["modificatore"] == 1

        stato = ricevi_fino_a(tv, lambda m: m["tipo"] == "stato" and m["stato"]["scena"] == "Il molo dei Fanali")
        assert stato["stato"]["personaggi"]["tobia"]["pf"] == 8

        finale = ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")
        assert finale["voce"]["testo"] == "Una lama scatta dal legno del molo. Cosa fate?"

    # La prima richiesta contiene l'azione e lo stato dei personaggi al tavolo:
    # solo Brina ha scelto il personaggio dal telefono, quindi Tobia non gioca.
    primo = finto.richieste[0]["messages"][0]["content"]
    assert "Brina: Guardo il molo" in primo
    assert "Al tavolo: Brina." in primo
    assert "Brina: 10 punti ferita su 10" in primo
    assert "Tobia" not in primo
    # La seconda richiesta restituisce il risultato con lo stesso id della richiesta.
    risultati = finto.richieste[1]["messages"][-1]["content"]
    assert risultati[0]["tool_use_id"] == "t1"
    # Due strumenti nella stessa risposta: entrambi i risultati in un solo messaggio.
    risultati = finto.richieste[2]["messages"][-1]["content"]
    assert [r["tool_use_id"] for r in risultati] == ["t2", "t3"]
    # Il prompt di sistema non cambia tra una chiamata e l'altra (serve alla cache).
    assert len({r["system"] for r in finto.richieste}) == 1

    costi = client.get(f"/api/stanze/{codice}/costi").json()
    assert costi["chiamate"] == 3
    assert costi["dollari"] > 0


def test_errore_del_master_non_rompe_la_storia(con_master, client):
    finto = con_master([
        risposta("tool_use", strumento("t1", "tira_dado", {"chi": "master", "facce": 20, "modificatore": 0, "motivo": "x"})),
        RuntimeError("rete caduta"),
        risposta("end_turn", blocco_testo("Eccomi di nuovo.")),
    ])
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]

    with client.websocket_connect(f"/ws/{codice}?personaggio=tobia") as telefono:
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Apro la porta"})
        errore = ricevi_fino_a(telefono, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "sistema")
        assert "non risponde" in errore["voce"]["testo"]

        stanza = server.locanda.trova(codice)
        assert stanza.storia == []  # il turno a meta' e' stato tolto
        assert stanza.novita == ["Tobia: Apro la porta"]  # e l'azione verra' riproposta

        telefono.send_json({"tipo": "azione", "testo": "Riprovo"})
        ricevi_fino_a(telefono, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")

    ultima = finto.richieste[-1]["messages"][0]["content"]
    assert "Tobia: Apro la porta" in ultima and "Tobia: Riprovo" in ultima


def test_senza_chiave_il_master_e_spento(monkeypatch):
    from app import master
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert master.crea_master() is None


def test_strumento_sconosciuto_restituisce_errore(con_master, client):
    con_master([
        risposta("tool_use", strumento("t1", "vola", {})),
        risposta("end_turn", blocco_testo("Niente ali, purtroppo.")),
    ])
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    with client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Volo"})
        ricevi_fino_a(telefono, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")
    stanza = server.locanda.trova(codice)
    risultato = stanza.storia[2]["content"][0]
    assert risultato["is_error"] is True
