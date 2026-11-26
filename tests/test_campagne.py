"""Test delle campagne: creazione, salvataggio, ripresa e chiusura della sessione."""

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import campagne
from app.master import Master, sistema
from app.stanze import Locanda, storia_coerente
from tests.aiuti import partita_iniziata


@pytest.fixture
def client():
    with TestClient(server.app) as c:
        yield c


def ricevi_fino_a(ws, condizione, massimo=20):
    for _ in range(massimo):
        messaggio = ws.receive_json()
        if condizione(messaggio):
            return messaggio
    raise AssertionError("Messaggio atteso non arrivato")


def elenco(client) -> list:
    return client.get("/api/campagne").json()["campagne"]


def test_nuova_campagna_parte_dall_esempio(client):
    assert elenco(client) == []
    codice = client.post("/api/campagne", json={"nome": "Il Guado"}).json()["codice"]

    assert [(c["id"], c["nome"], c["sessione"]) for c in elenco(client)] == [("il-guado", "Il Guado", 1)]
    assert client.get(f"/api/stanze/{codice}").json()["campagna"] == "Il Guado"
    # I file dell'esempio sono stati copiati nella cartella della campagna.
    assert (campagne.cartella("il-guado") / "campagna.md").exists()
    assert "brina" in campagne.leggi_personaggi("il-guado")


def test_nomi_doppi_o_vuoti_rifiutati(client):
    assert client.post("/api/campagne", json={"nome": "Prova"}).status_code == 200
    assert client.post("/api/campagne", json={"nome": "prova!"}).status_code == 409
    assert client.post("/api/campagne", json={"nome": "   "}).status_code == 400
    assert client.post("/api/campagne", json={"nome": "Demo"}).status_code == 400
    assert client.post("/api/stanze", json={"campagna": "../segreti"}).status_code == 404
    assert client.post("/api/stanze", json={"campagna": "non-esiste"}).status_code == 404


def test_continua_apre_la_stessa_stanza(client):
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    di_nuovo = client.post("/api/stanze", json={"campagna": "prova"}).json()["codice"]
    assert di_nuovo == codice


def test_la_partita_sopravvive_al_riavvio(client, monkeypatch):
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    with client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Apro la porta del mulino"})
        telefono.receive_json()
    with client.websocket_connect(f"/ws/{codice}") as tv:
        tv.receive_json()
        tv.send_json({"tipo": "tema", "tema": "bosco"})
        tv.receive_json()

    # Simuliamo lo spegnimento del server: nessuna stanza aperta in memoria.
    monkeypatch.setattr(server, "locanda", Locanda())
    nuovo = client.post("/api/stanze", json={"campagna": "prova"}).json()["codice"]
    with client.websocket_connect(f"/ws/{nuovo}") as tv:
        stato = tv.receive_json()["stato"]
    assert stato["tema"] == "bosco"
    assert stato["diario"][0]["testo"] == "Apro la porta del mulino"


def risposta(stop_reason, testo):
    usage = SimpleNamespace(input_tokens=100, output_tokens=50,
                            cache_creation_input_tokens=0, cache_read_input_tokens=0)
    return SimpleNamespace(stop_reason=stop_reason, usage=usage,
                           content=[SimpleNamespace(type="text", text=testo)])


class FintoClient:
    def __init__(self, risposte):
        self.risposte = list(risposte)
        self.richieste = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    async def _create(self, **parametri):
        self.richieste.append(parametri)
        return self.risposte.pop(0)


def test_chiudere_la_sessione(client, monkeypatch):
    finto = FintoClient([
        risposta("end_turn", "Il mulino cigola nel buio. Cosa fai?"),
        risposta("end_turn", "Brina e' entrata nel mulino e ha trovato una lanterna spenta."),
        risposta("end_turn", "Bentornati al Guado."),
    ])
    monkeypatch.setattr(server, "master", Master(finto))
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    partita_iniziata(codice, "brina")

    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        tv.receive_json()
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Entro nel mulino"})
        ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")
        ricevi_fino_a(tv, lambda m: m["tipo"] == "stato")  # dopo ogni turno: a chi tocca

        tv.send_json({"tipo": "chiudi_sessione"})
        stato = ricevi_fino_a(tv, lambda m: m["tipo"] == "stato")["stato"]
        assert stato["sessione"] == 2
        assert stato["diario"][0]["testo"].startswith("Brina e' entrata nel mulino")
        # Subito dopo, TV e telefoni ricevono l'avviso per tornare alla pagina iniziale.
        fine = tv.receive_json()
        assert (fine["tipo"], fine["sessione"], fine["conclusa"]) == ("sessione_chiusa", 2, False)
        assert fine["costo"] > 0
        ricevi_fino_a(telefono, lambda m: m["tipo"] == "sessione_chiusa")

    # La richiesta di riassunto non puo' usare strumenti e non entra nella storia.
    assert finto.richieste[1]["tool_choice"] == {"type": "none"}
    riassunti = campagne.leggi_testo("prova", "riassunti.md")
    assert riassunti.startswith("## Sessione 1 (")
    assert "lanterna spenta" in riassunti

    salvataggio = campagne.leggi_salvataggio("prova")
    assert salvataggio["sessione"] == 2
    assert salvataggio["storia"] == []
    # Il costo della serata e' registrato, e il contatore riparte da zero.
    costi = campagne.leggi_testo("prova", "costi.md")
    assert "| 1 | pieno | 2 |" in costi
    assert salvataggio["costi"]["chiamate"] == 0

    # La sessione dopo, il master riceve il riassunto nel prompt di sistema.
    stanza = server.locanda.trova(codice)
    assert "lanterna spenta" in sistema(stanza)


def test_la_storia_si_salva_in_json(client, monkeypatch):
    blocco_ragionamento = SimpleNamespace(type="thinking", thinking="", signature="firma")
    finto = FintoClient([SimpleNamespace(
        stop_reason="end_turn",
        usage=SimpleNamespace(input_tokens=1, output_tokens=1,
                              cache_creation_input_tokens=0, cache_read_input_tokens=0),
        content=[blocco_ragionamento, SimpleNamespace(type="text", text="Eccoci.")],
    )])
    monkeypatch.setattr(server, "master", Master(finto))
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    partita_iniziata(codice, "tobia")
    with client.websocket_connect(f"/ws/{codice}?personaggio=tobia") as telefono:
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Saluto"})
        ricevi_fino_a(telefono, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")

    salvato = json.loads((campagne.cartella("prova") / "salvataggio.json").read_text(encoding="utf-8"))
    risposta_salvata = salvato["storia"][1]["content"]
    assert risposta_salvata[0] == {"type": "thinking", "thinking": "", "signature": "firma"}


def test_fissare_una_campagna(client):
    client.post("/api/campagne", json={"nome": "Prima"})
    client.post("/api/campagne", json={"nome": "Seconda"})
    assert [c["id"] for c in elenco(client)] == ["seconda", "prima"]

    assert client.post("/api/campagne/prima/fissa", json={"fissata": True}).status_code == 200
    assert [(c["id"], c["fissata"]) for c in elenco(client)] == [("prima", True), ("seconda", False)]

    client.post("/api/campagne/prima/fissa", json={"fissata": False})
    assert [c["id"] for c in elenco(client)] == ["seconda", "prima"]
    assert client.post("/api/campagne/../fissa", json={"fissata": True}).status_code == 404
    assert client.post("/api/campagne/nessuna/fissa", json={"fissata": True}).status_code == 404


def test_la_demo(client):
    risposta = client.get("/api/campagne").json()
    assert risposta["demo"]["in_corso"] is False
    codice = client.post("/api/demo", json={}).json()["codice"]
    assert client.get("/api/campagne").json()["demo"]["in_corso"] is True
    # La demo non compare tra le campagne normali.
    assert elenco(client) == []

    dati = client.get(f"/api/stanze/{codice}").json()
    assert len(dati["personaggi"]) == 5

    with client.websocket_connect(f"/ws/{codice}?personaggio=pim") as telefono:
        telefono.receive_json()
        telefono.send_json({"tipo": "pronto"})
        telefono.send_json({"tipo": "azione", "testo": "Apro la botola"})
        ricevi_fino_a(telefono, lambda m: m["tipo"] == "voce")
        # Riaprire la demo restituisce la stessa partita...
        assert client.post("/api/demo", json={}).json()["codice"] == codice
        assert server.locanda.trova(codice).diario
        # ...mentre "da capo" la azzera, con lo stesso codice: si riparte da Inizia.
        assert client.post("/api/demo", json={"da_capo": True}).json()["codice"] == codice
        stato = ricevi_fino_a(telefono, lambda m: m["tipo"] == "stato" and not m["stato"]["diario"])["stato"]
        assert stato["al_tavolo"] == [] and stato["iniziata"] is False

    # Dopo un riavvio del server la demo riparte pulita.
    server.locanda.stanze.clear()
    nuovo = client.post("/api/demo", json={}).json()["codice"]
    assert server.locanda.trova(nuovo).diario == []


def test_storia_interrotta_a_meta_turno():
    turno_finito = [{"role": "user", "content": "Entro"},
                    {"role": "assistant", "content": [{"type": "text", "text": "Sei dentro."}]}]
    a_meta = [{"role": "user", "content": "Salto"},
              {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "chiedi_tiro", "input": {}}]}]
    assert storia_coerente(turno_finito + a_meta) == turno_finito
    assert storia_coerente(a_meta) == []
    assert storia_coerente([]) == []


def test_una_sessione_mai_cominciata_non_conta(client):
    # Qualcuno ha premuto Inizia, ma il master non ha mai aperto la storia.
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        tv.receive_json()
        telefono.receive_json()
        tv.send_json({"tipo": "giocatori", "numero": 2})
        telefono.send_json({"tipo": "pronto"})
        tv.send_json({"tipo": "chiudi_sessione"})
        fine = ricevi_fino_a(tv, lambda m: m["tipo"] == "sessione_chiusa")
        assert (fine["sessione"], fine["giocata"], fine["costo"]) == (1, False, 0)
    salvataggio = campagne.leggi_salvataggio("prova")
    assert salvataggio["sessione"] == 1
    assert salvataggio["partecipanti"] == []
    assert campagne.leggi_testo("prova", "riassunti.md").strip() == ""
    assert client.get("/api/campagne").json()["campagne"][0]["sessione"] == 1


def test_catalogo_delle_ambientazioni(client):
    catalogo = client.get("/api/campagne").json()["ambientazioni"]
    ids = [a["id"] for a in catalogo]
    # La piu' semplice per prima, poi le altre; ognuna con nome e descrizione.
    assert ids[0] == "guado-delle-lucciole"
    assert {"miniere-di-ferrobruno", "citta-delle-maschere", "bosco-dei-sussurri"} <= set(ids)
    assert all(a["nome"] and a["descrizione"] and a["per_chi"] for a in catalogo)


def test_campagna_da_un_altra_ambientazione(client):
    codice = client.post("/api/campagne", json={"nome": "Sotto la montagna",
                                                "ambientazione": "miniere-di-ferrobruno"}).json()["codice"]
    assert "Ferrobruno" in campagne.leggi_testo("sotto-la-montagna", "campagna.md")
    # Senza personaggi suoi, l'ambientazione usa i cinque personaggi pronti.
    nomi = [p["nome"] for p in client.get(f"/api/stanze/{codice}").json()["personaggi"].values()]
    assert nomi == ["Ilda", "Fosco", "Pim", "Serena", "Cedro"]
    assert not (campagne.cartella("sotto-la-montagna") / "ambientazione.json").exists()


def test_ambientazione_sconosciuta(client):
    for sbagliata in ("non-esiste", "../demo"):
        risposta = client.post("/api/campagne", json={"nome": "Prova", "ambientazione": sbagliata})
        assert risposta.status_code == 400
