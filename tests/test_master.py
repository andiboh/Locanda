"""Test del master senza chiamare davvero Claude.

Al posto del client di Anthropic usiamo un finto client che restituisce
risposte preparate in anticipo. Cosi' verifichiamo il ciclo agentico
(richiesta di strumento, esecuzione, risposta finale) senza spendere nulla.
"""

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app.main as server
import app.master as master_mod
from app import campagne
from app.master import Master
from tests.aiuti import FintoClient, partita_iniziata


def blocco_testo(t):
    return SimpleNamespace(type="text", text=t)


def strumento(id_, nome, dati):
    return SimpleNamespace(type="tool_use", id=id_, name=nome, input=dati)


def risposta(stop_reason, *blocchi):
    usage = SimpleNamespace(input_tokens=1000, output_tokens=200,
                            cache_creation_input_tokens=0, cache_read_input_tokens=500)
    return SimpleNamespace(stop_reason=stop_reason, content=list(blocchi), usage=usage)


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
                 blocco_testo("Una lama scintilla tra le assi del molo."),
                 strumento("t1", "chiedi_tiro", {"personaggio": "brina", "facce": 20, "numero": 1,
                                                 "modificatore": 1, "motivo": "Percezione", "cd": 12})),
        risposta("tool_use",
                 strumento("t2", "modifica_pf", {"personaggio": "tobia", "variazione": -3, "motivo": "trappola"}),
                 strumento("t3", "cambia_scena", {"titolo": "Il molo dei Fanali",
                                                    "ambiente": "porto", "momento": "tramonto"})),
        risposta("end_turn", blocco_testo("La lama scatta. Cosa fate?")),
    ])
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    partita_iniziata(codice, "brina")

    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        tv.receive_json()
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Guardo il molo"})

        # Il testo prima del tiro arriva subito sulla TV, poi il master si ferma.
        prima = ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")
        assert prima["voce"]["testo"] == "Una lama scintilla tra le assi del molo."
        richiesta = ricevi_fino_a(telefono, lambda m: m["tipo"] == "stato" and m["stato"]["tiro_atteso"])
        tiro = richiesta["stato"]["tiro_atteso"]
        assert (tiro["personaggio"], tiro["facce"], tiro["cd"]) == ("brina", 20, 12)
        assert len(finto.richieste) == 1  # il master aspetta il dado

        telefono.send_json({"tipo": "dado"})
        dado = ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "dado")
        assert dado["voce"]["autore"] == "Brina"
        assert dado["voce"]["cd"] == 12
        assert dado["voce"]["risultato"]["modificatore"] == 1

        stato = ricevi_fino_a(tv, lambda m: m["tipo"] == "stato" and m["stato"]["scena"] == "Il molo dei Fanali")
        assert stato["stato"]["personaggi"]["tobia"]["pf"] == 8
        # Lo sfondo della TV segue la scena.
        assert (stato["stato"]["ambiente"], stato["stato"]["momento"]) == ("porto", "tramonto")

        finale = ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")
        assert finale["voce"]["testo"] == "La lama scatta. Cosa fate?"

    # La prima richiesta contiene l'azione e lo stato dei personaggi al tavolo:
    # solo Brina gioca, quindi Tobia non compare.
    primo = finto.richieste[0]["messages"][0]["content"]
    assert "Brina: Guardo il molo" in primo
    assert "Al tavolo: Brina." in primo
    assert "Brina: 10 punti ferita su 10" in primo
    assert "Tobia" not in primo
    # Il risultato del tiro torna al master con lo stesso id della richiesta.
    risultato = finto.richieste[1]["messages"][-1]["content"][0]
    assert risultato["tool_use_id"] == "t1"
    esito = json.loads(risultato["content"])
    assert esito["totale"] == dado["voce"]["risultato"]["totale"]
    assert esito["riuscito"] == (esito["totale"] >= 12)
    # Due strumenti nella stessa risposta: entrambi i risultati in un solo messaggio.
    risultati = finto.richieste[2]["messages"][-1]["content"]
    assert [r["tool_use_id"] for r in risultati] == ["t2", "t3"]
    # Il prompt di sistema non cambia tra una chiamata e l'altra (serve alla cache).
    assert len({r["system"] for r in finto.richieste}) == 1

    costi = client.get(f"/api/stanze/{codice}/costi").json()
    assert costi["chiamate"] == 3
    assert costi["dollari"] > 0


def test_inizio_della_sessione(con_master, client):
    finto = con_master([risposta("end_turn", blocco_testo("Benvenuti a Valfonda."))])
    codice = client.post("/api/demo", json={}).json()["codice"]
    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=ilda") as uno, \
         client.websocket_connect(f"/ws/{codice}?personaggio=pim") as due:
        for ws in (tv, uno, due):
            assert ws.receive_json()["stato"]["iniziata"] is False

        tv.send_json({"tipo": "giocatori", "numero": 2})
        uno.send_json({"tipo": "pronto"})
        stato = ricevi_fino_a(tv, lambda m: m["tipo"] == "stato" and m["stato"]["al_tavolo"] == ["ilda"])
        assert stato["stato"]["iniziata"] is False  # manca ancora Pim
        # Prima dell'inizio un'azione resta nel diario ma il master non parte.
        uno.send_json({"tipo": "azione", "testo": "Mi guardo intorno"})
        ricevi_fino_a(tv, lambda m: m["tipo"] == "voce")
        assert finto.richieste == []

        due.send_json({"tipo": "pronto"})
        ricevi_fino_a(tv, lambda m: m["tipo"] == "stato" and m["stato"]["iniziata"])
        apertura = ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")
        assert apertura["voce"]["testo"] == "Benvenuti a Valfonda."

    primo = finto.richieste[0]["messages"][0]["content"]
    assert primo.startswith("[Inizio della partita] Al tavolo ci sono: Ilda, Pim.")


def test_un_dado_non_richiesto_non_conta(con_master, client):
    con_master([])
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    with client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        telefono.receive_json()
        telefono.send_json({"tipo": "dado"})
        telefono.send_json({"tipo": "azione", "testo": "Aspetto"})
        assert telefono.receive_json()["voce"]["tipo"] == "azione"


def test_chiudere_la_sessione_mentre_si_aspetta_un_dado(con_master, client):
    con_master([
        risposta("tool_use", strumento("t1", "chiedi_tiro", {"personaggio": "tobia", "facce": 20, "numero": 1,
                                                             "modificatore": 0, "motivo": "Atletica", "cd": 10})),
        risposta("end_turn", blocco_testo("Tobia ha provato a saltare il fosso.")),
    ])
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    partita_iniziata(codice, "tobia")
    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=tobia") as telefono:
        tv.receive_json()
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Salto il fosso"})
        ricevi_fino_a(tv, lambda m: m["tipo"] == "stato" and m["stato"]["tiro_atteso"])
        # Nessuno tira: si chiude lo stesso, senza restare bloccati.
        tv.send_json({"tipo": "chiudi_sessione"})
        fine = ricevi_fino_a(tv, lambda m: m["tipo"] == "sessione_chiusa", massimo=30)
        assert fine["sessione"] == 2
    stanza = server.locanda.trova(codice)
    assert stanza.tiro_atteso is None and stanza.iniziata is False


def test_avventura_conclusa(con_master, client):
    con_master([
        risposta("tool_use", blocco_testo("E la campana tace per sempre."),
                 strumento("t1", "concludi_avventura", {"titolo": "La campana di Valfonda"})),
        risposta("end_turn", blocco_testo("Grazie per aver giocato.")),
        risposta("end_turn", blocco_testo("Riassunto: la campana tace.")),
    ])
    # La demo e' una partita sola: quando l'avventura finisce, finisce tutto.
    codice = client.post("/api/demo", json={"master": "pieno"}).json()["codice"]
    partita_iniziata(codice, "pim")
    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=pim") as telefono:
        tv.receive_json()
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Suono la campana"})
        # La fine si annuncia solo dopo l'ultimo testo del master, non a meta' turno.
        visti = []
        ricevi_fino_a(tv, lambda m: visti.append(m) or (m["tipo"] == "stato" and m["stato"]["conclusa"]))
        testi = [m["voce"]["testo"] for m in visti if m["tipo"] == "voce" and m["voce"]["tipo"] == "master"]
        # The text written before concludi_avventura and the one after are one epilogue.
        assert testi == ["E la campana tace per sempre.\n\nGrazie per aver giocato."]
        tv.send_json({"tipo": "chiudi_sessione"})
        fine = ricevi_fino_a(tv, lambda m: m["tipo"] == "sessione_chiusa", massimo=30)
        assert fine["conclusa"] is True
    assert client.get("/api/campagne").json()["demo"]["conclusa"] is True


def test_in_una_campagna_l_avventura_e_un_capitolo(con_master, client):
    finto = con_master([
        risposta("tool_use", blocco_testo("Il mulino torna silenzioso."),
                 strumento("t1", "concludi_avventura", {"titolo": "Il mulino delle lucciole"})),
        risposta("end_turn", blocco_testo("Tornati alla locanda, sentite parlare di un ponte crollato.")),
    ])
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    partita_iniziata(codice, "brina")
    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        tv.receive_json()
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Spengo la ruota"})
        visti = []
        stato = ricevi_fino_a(tv, lambda m: visti.append(m) or (m["tipo"] == "stato" and m["stato"]["avventure"]))
        assert stato["stato"]["conclusa"] is False
        testi = [m["voce"]["testo"] for m in visti if m["tipo"] == "voce"]
        # The chapter is also worth experience, told after everything else.
        assert testi[-3:] == ["Il mulino torna silenzioso.\n\nTornati alla locanda, sentite parlare di un ponte crollato.",
                              "Fine del capitolo: Il mulino delle lucciole. La storia continua.",
                              "100 punti esperienza a testa (Il mulino delle lucciole)."]
    salvataggio = campagne.leggi_salvataggio("prova")
    assert salvataggio["avventure"] == [{"titolo": "Il mulino delle lucciole", "sessione": 1}]
    assert salvataggio["conclusa"] is False
    # Il master sa che la campagna continua e che deve proporre il gancio dopo.
    assert "la_campagna_continua" in finto.richieste[1]["messages"][-1]["content"][0]["content"]
    assert "proponi" in finto.richieste[0]["system"]


def test_errore_del_master_non_rompe_la_storia(con_master, client):
    finto = con_master([
        risposta("tool_use", strumento("t1", "tira_dado", {"facce": 20, "numero": 1, "modificatore": 0, "motivo": "x"})),
        RuntimeError("rete caduta"),
        risposta("end_turn", blocco_testo("Eccomi di nuovo.")),
    ])
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    partita_iniziata(codice, "tobia")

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
    partita_iniziata(codice, "brina")
    with client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Volo"})
        ricevi_fino_a(telefono, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")
    stanza = server.locanda.trova(codice)
    risultato = stanza.storia[2]["content"][0]
    assert risultato["is_error"] is True


def test_master_economico_e_costi(con_master, client):
    finto = con_master([risposta("end_turn", blocco_testo("Benvenuti."))])
    codice = client.post("/api/demo", json={"master": "economico"}).json()["codice"]
    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=serena") as telefono:
        assert tv.receive_json()["stato"]["master"] == "economico"
        telefono.receive_json()
        tv.send_json({"tipo": "giocatori", "numero": 1})
        telefono.send_json({"tipo": "pronto"})
        ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")
    richiesta = finto.richieste[0]
    assert richiesta["model"] == "claude-haiku-5-5"
    assert "fallbacks" not in richiesta  # Haiku non ha il paracadute lato server
    # Mille token in ingresso, duecento in uscita, cinquecento letti dalla cache, ai prezzi di Haiku.
    costi = client.get(f"/api/stanze/{codice}/costi").json()
    assert costi["dollari"] == round((1000 * 0.10 + 500 * 0.01 + 200 * 0.50) / 1_000_000, 4)


def test_master_umano(con_master, client):
    finto = con_master([])
    codice = client.post("/api/campagne", json={"nome": "Prova", "master": "umano"}).json()["codice"]
    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        tv.receive_json()
        telefono.receive_json()
        tv.send_json({"tipo": "giocatori", "numero": 1})
        telefono.send_json({"tipo": "pronto"})
        ricevi_fino_a(tv, lambda m: m["tipo"] == "stato" and m["stato"]["iniziata"])
        # Nessuna chiamata a Claude; i dadi si tirano liberamente dal telefono.
        telefono.send_json({"tipo": "azione", "testo": "Apro la porta"})
        telefono.send_json({"tipo": "dado", "facce": 8})
        dado = ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "dado")
        assert dado["voce"]["risultato"]["facce"] == 8
        tv.send_json({"tipo": "chiudi_sessione"})
        fine = ricevi_fino_a(tv, lambda m: m["tipo"] == "sessione_chiusa", massimo=30)
        assert fine["costo"] == 0
    assert finto.richieste == []


def test_la_tv_cambia_master_prima_di_iniziare(con_master, client):
    con_master([])
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    with client.websocket_connect(f"/ws/{codice}") as tv:
        assert tv.receive_json()["stato"]["master"] == "pieno"
        tv.send_json({"tipo": "scegli_master", "master": "economico"})
        assert tv.receive_json()["stato"]["master"] == "economico"
        tv.send_json({"tipo": "scegli_master", "master": "inventato"})  # ignorato
        tv.send_json({"tipo": "scegli_master", "master": "umano"})
        assert tv.receive_json()["stato"]["master"] == "umano"


def test_senza_chiave_resta_solo_il_master_umano(client):
    codice = client.post("/api/campagne", json={"nome": "Prova", "master": "pieno"}).json()["codice"]
    assert client.get(f"/api/stanze/{codice}").json()["master"] == "umano"
    assert client.get("/api/campagne").json()["master_disponibile"] is False


def test_difficolta_scelta_e_cambiata_dalla_tv(client):
    codice = client.post("/api/campagne", json={"nome": "Prova", "difficolta": "difficile"}).json()["codice"]
    assert client.get(f"/api/stanze/{codice}").json()["difficolta"] == "difficile"
    with client.websocket_connect(f"/ws/{codice}") as tv:
        assert tv.receive_json()["stato"]["difficolta"] == "difficile"
        tv.send_json({"tipo": "scegli_difficolta", "difficolta": "impossibile"})  # ignorato
        tv.send_json({"tipo": "scegli_difficolta", "difficolta": "facile"})
        assert tv.receive_json()["stato"]["difficolta"] == "facile"
    # La scelta resta salvata con la campagna.
    stanza = server.locanda.trova(codice)
    assert stanza.difficolta == "facile"


def test_demo_con_difficolta(client):
    codice = client.post("/api/demo", json={"master": "umano", "difficolta": "molto_difficile"}).json()["codice"]
    assert server.locanda.trova(codice).difficolta == "molto_difficile"
    client.post("/api/demo", json={"da_capo": True, "difficolta": "facile"})
    assert server.locanda.trova(codice).difficolta == "facile"


def test_il_master_riceve_schede_e_difficolta(client):
    from app.master import sistema

    codice = client.post("/api/demo", json={"difficolta": "facile"}).json()["codice"]
    testo = sistema(server.locanda.trova(codice))
    assert "# Difficolta' della partita\n\nFacile." in testo
    assert "Fosco: Elfo, mago di primo livello" in testo
    assert "Destrezza 16 (+3)" in testo
    assert "Attacco: Spada corta, +5 a colpire, danni 1d6+3 perforanti." in testo
    assert "Dardo incantato: Primo livello." in testo
    assert "Arnesi da scasso +7" in testo


def test_scheda_con_i_soli_campi_base():
    # Le schede vecchie (o scritte a mano) non hanno abilita', attacchi o magie.
    from app.master import scheda_testo

    testo = scheda_testo({"nome": "Franco", "descrizione": "Alto elfo, ranger", "ca": 16,
                          "iniziativa": 4, "pf_max": 11, "caratteristiche": {"FOR": 12, "CAR": 7}})
    assert testo == ("Franco: Alto elfo, ranger\nClasse armatura 16, iniziativa +4, punti ferita "
                     "massimi 11.\nCaratteristiche: Forza 12 (+1), Carisma 7 (-2).")


def test_piu_dadi_si_tirano_uno_alla_volta(con_master, client):
    con_master([
        risposta("tool_use", strumento("t1", "chiedi_tiro", {
            "personaggio": "brina", "facce": 4, "numero": 3, "modificatore": 3,
            "motivo": "dardo incantato", "cd": 0})),
        risposta("end_turn", blocco_testo("I dardi colpiscono.")),
    ])
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    partita_iniziata(codice, "brina")
    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        tv.receive_json()
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Lancio il dardo incantato"})
        ricevi_fino_a(telefono, lambda m: m["tipo"] == "stato" and m["stato"]["tiro_atteso"])
        # Primo e secondo dado: il tiro resta aperto e mostra i dadi fatti.
        for fatti in (1, 2):
            telefono.send_json({"tipo": "dado"})
            stato = ricevi_fino_a(telefono, lambda m: m["tipo"] == "stato" and m["stato"]["tiro_atteso"]
                                  and len(m["stato"]["tiro_atteso"].get("tiri_fatti", [])) == fatti)
        # Terzo dado: si somma il modificatore, una volta sola.
        telefono.send_json({"tipo": "dado"})
        dado = ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "dado")
        r = dado["voce"]["risultato"]
        assert len(r["tiri"]) == 3 and r["tiri"][:2] == stato["stato"]["tiro_atteso"]["tiri_fatti"]
        assert r["totale"] == sum(r["tiri"]) + 3


def test_la_tv_tira_tutti_i_dadi_che_mancano(con_master, client):
    con_master([
        risposta("tool_use", strumento("t1", "chiedi_tiro", {
            "personaggio": "brina", "facce": 6, "numero": 2, "modificatore": 0,
            "motivo": "danni", "cd": 0})),
        risposta("end_turn", blocco_testo("Colpito.")),
    ])
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    partita_iniziata(codice, "brina")
    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        tv.receive_json()
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Attacco"})
        ricevi_fino_a(tv, lambda m: m["tipo"] == "stato" and m["stato"]["tiro_atteso"])
        tv.send_json({"tipo": "tira_al_posto"})
        dado = ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "dado")
        assert len(dado["voce"]["risultato"]["tiri"]) == 2


def test_ogni_campagna_tiene_il_suo_tema(client):
    # Le partite nuove partono sempre dal tema di base.
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    assert client.get(f"/api/stanze/{codice}").json()["tema"] == "locanda"
    with client.websocket_connect(f"/ws/{codice}") as tv:
        tv.receive_json()
        tv.send_json({"tipo": "tema", "tema": "pergamena"})
        assert tv.receive_json() == {"tipo": "tema", "tema": "pergamena"}
    # Riaprendola, la campagna ritrova il suo tema.
    server.locanda.stanze.clear()
    id_campagna = client.get("/api/campagne").json()["campagne"][0]["id"]
    riaperta = client.post("/api/stanze", json={"campagna": id_campagna}).json()["codice"]
    assert client.get(f"/api/stanze/{riaperta}").json()["tema"] == "pergamena"
    # La demo ricominciata torna al tema di base.
    demo = client.post("/api/demo", json={}).json()["codice"]
    server.locanda.trova(demo).tema = "luna"
    client.post("/api/demo", json={"da_capo": True})
    assert client.get(f"/api/stanze/{demo}").json()["tema"] == "locanda"


def test_le_pagine_vanno_sempre_ricontrollate(client):
    assert client.get("/static/telefono.html").headers["cache-control"] == "no-cache"
    assert client.get("/").headers["cache-control"] == "no-cache"


def test_nemici_in_scena(con_master, client):
    finto = con_master([
        risposta("tool_use", blocco_testo("Dal buio escono due topi enormi."),
                 strumento("t1", "aggiungi_nemici", {"nemici": [
                     {"nome": "Topo gigante", "tipo": "bestia", "pf": 7},
                     {"nome": "Topo gigante", "tipo": "bestia", "pf": 7}]})),
        risposta("tool_use", strumento("t2", "ferisci_nemico", {"nome": "Topo gigante 2", "variazione": -9}),
                 strumento("t3", "ferisci_nemico", {"nome": "Ratto", "variazione": -1})),
        risposta("end_turn", blocco_testo("Un topo crolla. L'altro vi fissa. Cosa fate?")),
        risposta("tool_use", strumento("t4", "togli_nemici", {})),
        risposta("end_turn", blocco_testo("Il topo scappa nel buio.")),
    ])
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    partita_iniziata(codice, "brina")
    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        tv.receive_json()
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Scendo in cantina"})
        ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["testo"].startswith("Un topo crolla"))
        nemici = server.locanda.trova(codice).nemici
        assert nemici == [
            {"nome": "Topo gigante", "tipo": "bestia", "pf": 7, "pf_max": 7, "velocita": 9},
            {"nome": "Topo gigante 2", "tipo": "bestia", "pf": 0, "pf_max": 7, "velocita": 9},
        ]
        # Un nome sbagliato torna al master come errore, con l'elenco giusto.
        errore = finto.richieste[2]["messages"][-1]["content"][1]
        assert errore["is_error"] and "Topo gigante 2" in errore["content"]
        # Al turno dopo il master vede i nemici nello stato.
        telefono.send_json({"tipo": "azione", "testo": "Lo inseguo"})
        ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["testo"] == "Il topo scappa nel buio.")
        assert "Nemico in scena, Topo gigante 2: sconfitto." in finto.richieste[3]["messages"][-1]["content"]
        assert server.locanda.trova(codice).nemici == []


def test_la_voce_si_sceglie_e_ogni_campagna_la_ricorda(client, monkeypatch):
    monkeypatch.delenv("GOOGLE_TTS_API_KEY", raising=False)
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    with client.websocket_connect(f"/ws/{codice}") as tv:
        stato = tv.receive_json()["stato"]
        assert stato["voce"] == "gratis"
        # Senza la chiave di Google, la voce a consumo non e' tra le scelte.
        assert list(stato["voci"]) == ["nessuna", "gratis"]
        tv.send_json({"tipo": "scegli_voce", "voce": "a_consumo"})
        tv.send_json({"tipo": "scegli_voce", "voce": "nessuna"})
        assert tv.receive_json()["stato"]["voce"] == "nessuna"
    server.locanda.stanze.clear()
    id_campagna = client.get("/api/campagne").json()["campagne"][0]["id"]
    riaperta = client.post("/api/stanze", json={"campagna": id_campagna}).json()["codice"]
    assert server.locanda.trova(riaperta).voce == "nessuna"


def test_i_pezzi_della_voce_sono_frasi_intere():
    from app import voce
    testo = "Prima frase. " * 200
    elenco = voce.pezzi(testo)
    assert len(elenco) > 1
    assert all(len(p) <= voce.LUNGHEZZA_PEZZO for p in elenco)
    assert all(p.endswith(".") for p in elenco)
    assert " ".join(elenco) == testo.strip()
    # Una frase lunghissima senza punti si spezza comunque.
    assert all(len(p) <= voce.LUNGHEZZA_PEZZO for p in voce.pezzi("parola " * 500))


def test_la_voce_a_consumo_legge_solo_i_racconti_del_master(client, monkeypatch):
    from app import voce
    monkeypatch.setenv("GOOGLE_TTS_API_KEY", "finta")
    letti = []

    async def sintetizza_finto(testo):
        letti.append(testo)
        return b"mp3"
    monkeypatch.setattr(voce, "sintetizza", sintetizza_finto)
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    stanza = server.locanda.trova(codice)
    racconto = "La nebbia sale dal fiume. Una lanterna si accende."
    stanza.annota({"tipo": "master", "autore": "Master", "testo": racconto})
    # Finche' la stanza non sceglie la voce a consumo, niente audio.
    assert client.post(f"/api/stanze/{codice}/voce", json={"testo": racconto}).status_code == 409
    stanza.voce = "a_consumo"
    # Un testo che il master non ha scritto non si legge.
    assert client.post(f"/api/stanze/{codice}/voce", json={"testo": "Altro"}).status_code == 404
    risposta = client.post(f"/api/stanze/{codice}/voce", json={"testo": racconto, "pezzo": 0})
    assert risposta.status_code == 200
    assert risposta.headers["content-type"] == "audio/mpeg"
    assert risposta.headers["x-pezzi"] == str(len(racconto))
    assert letti == [racconto]
    assert stanza.costi["caratteri_voce"] == len(racconto)
    assert client.post(f"/api/stanze/{codice}/voce", json={"testo": racconto, "pezzo": 1}).status_code == 404


def test_ogni_combinazione_da_una_scheda_valida():
    from app import creazione
    for specie in creazione.SPECIE:
        for classe in creazione.CLASSI:
            for origine in creazione.ORIGINI:
                s = creazione.scheda_di_base({"nome": "Prova", "specie": specie, "classe": classe, "origine": origine})
                assert s["pf"] == s["pf_max"] >= 6
                assert 10 <= s["ca"] <= 20
                assert sorted(s["caratteristiche"]) == sorted(creazione.ORDINE)
                assert max(s["caratteristiche"].values()) <= 17
                assert s["attacchi"] and s["abilita"] and s["capacita"]
                # Il testo per il master si costruisce senza errori.
                assert "Prova" in master_mod.scheda_testo(s)


def test_scelte_sbagliate():
    from app import creazione
    with pytest.raises(ValueError):
        creazione.scheda_di_base({"nome": "", "specie": "elfo", "classe": "mago", "origine": "sapiente"})
    with pytest.raises(ValueError):
        creazione.scheda_di_base({"nome": "X", "specie": "drago", "classe": "mago", "origine": "sapiente"})


def test_campagna_con_personaggi_da_creare(client):
    codice = client.post("/api/campagne", json={"nome": "Nuova", "personaggi": "nuovi"}).json()["codice"]
    assert client.get(f"/api/stanze/{codice}").json()["personaggi"] == {}
    scelte = {"nome": "Brìna", "giocatore": "Miryam", "specie": "elfo", "classe": "mago",
              "origine": "sapiente", "storia": "Cerca un libro perduto."}
    # Senza Claude la scheda si fa con le regole.
    r = client.post(f"/api/stanze/{codice}/personaggi", json=scelte).json()
    assert r["chiave"] == "brina"
    assert r["scheda"]["storia"] == "Cerca un libro perduto."
    assert "Percezione" in r["scheda"]["abilita"]  # sensi acuti dell'elfo
    # Rifarla sostituisce quella appena creata, invece di aggiungerne un'altra.
    r2 = client.post(f"/api/stanze/{codice}/personaggi", json={**scelte, "classe": "ladro", "sostituisci": "brina"}).json()
    assert r2["chiave"] == "brina"
    stanza = server.locanda.trova(codice)
    assert list(stanza.personaggi) == ["brina"]
    assert "ladro" in stanza.personaggi["brina"]["descrizione"]
    # Un secondo personaggio con lo stesso nome ha una chiave diversa.
    assert client.post(f"/api/stanze/{codice}/personaggi", json=scelte).json()["chiave"] == "brina-2"
    # Non si puo' sostituire un personaggio che non e' appena stato creato.
    stanza.personaggi["vecchio"] = dict(stanza.personaggi["brina"], nome="Vecchio")
    client.post(f"/api/stanze/{codice}/personaggi", json={**scelte, "nome": "Altro", "sostituisci": "vecchio"})
    assert "vecchio" in stanza.personaggi
    # Si salva con la partita.
    server.locanda.stanze.clear()
    riaperta = client.post("/api/stanze", json={"campagna": "nuova"}).json()["codice"]
    assert "brina" in server.locanda.trova(riaperta).personaggi
    # In quanti si gioca: fino a cinque, anche se i personaggi sono di meno.
    with client.websocket_connect(f"/ws/{riaperta}") as tv:
        tv.receive_json()
        tv.send_json({"tipo": "giocatori", "numero": 5})
        assert tv.receive_json()["stato"]["giocatori_attesi"] == 5


def test_il_master_rifinisce_la_scheda(con_master, client):
    from app import creazione
    codice = client.post("/api/campagne", json={"nome": "Nuova", "personaggi": "nuovi"}).json()["codice"]
    base = creazione.scheda_di_base({"nome": "Brina", "specie": "elfo", "classe": "mago", "origine": "sapiente"})
    dal_master = {
        "descrizione": "Elfo, mago di primo livello, origine Sapiente", "storia": "Brina ha lasciato la biblioteca.",
        "pf_max": 99, "ca": base["ca"], "iniziativa": base["iniziativa"],
        "caratteristiche": base["caratteristiche"], "oro": 12, "inventario": ["Libro", "Candela"],
        "tiri_salvezza": [{"nome": "Intelligenza", "bonus": 5}], "abilita": [{"nome": "Arcano", "bonus": 5}],
        "attacchi": [{"nome": "Dardo di fuoco", "colpire": 5, "danni": "1d10 fuoco"}],
        "magie": [{"nome": "Sonno", "descrizione": "Addormenta."}],
        "capacita": [{"nome": "Trance", "descrizione": "Medita."}],
    }
    finto = con_master([risposta("end_turn", blocco_testo(json.dumps(dal_master)))])
    r = client.post(f"/api/stanze/{codice}/personaggi",
                    json={"nome": "Brina", "specie": "elfo", "classe": "mago", "origine": "sapiente"}).json()
    scheda = r["scheda"]
    assert scheda["storia"] == "Brina ha lasciato la biblioteca."
    assert scheda["inventario"] == ["Libro", "Candela"]
    assert scheda["abilita"] == {"Arcano": 5}
    # Punti ferita fuori misura: resta il valore della base.
    assert scheda["pf_max"] == base["pf_max"] == scheda["pf"]
    richiesta = finto.richieste[0]
    assert richiesta["output_config"]["format"]["type"] == "json_schema"
    assert "tool_choice" not in richiesta
    assert server.locanda.trova(codice).costi["chiamate"] == 1


def test_se_il_master_non_risponde_resta_la_scheda_di_base(con_master, client):
    con_master([RuntimeError("rete giu'")])
    codice = client.post("/api/campagne", json={"nome": "Nuova", "personaggi": "nuovi"}).json()["codice"]
    r = client.post(f"/api/stanze/{codice}/personaggi",
                    json={"nome": "Orso", "specie": "nano", "classe": "guerriero", "origine": "soldato"})
    assert r.status_code == 200
    assert r.json()["scheda"]["ca"] == 18


def test_a_sessione_iniziata_non_si_creano_personaggi(client):
    codice = client.post("/api/campagne", json={"nome": "Nuova"}).json()["codice"]
    server.locanda.trova(codice).iniziata = True
    r = client.post(f"/api/stanze/{codice}/personaggi",
                    json={"nome": "Orso", "specie": "nano", "classe": "guerriero", "origine": "soldato"})
    assert r.status_code == 409


def test_campagna_con_personaggi_nuovi_avvisa_il_master(client):
    client.post("/api/campagne", json={"nome": "Nuova", "personaggi": "nuovi"})
    assert "creato i loro personaggi da zero" in campagne.leggi_testo("nuova", "campagna.md")
    client.post("/api/campagne", json={"nome": "Pronta"})
    assert "creato i loro personaggi" not in campagne.leggi_testo("pronta", "campagna.md")


def campagna_scritta(titolo="Il Faro Spento"):
    return json.dumps({"titolo": titolo, "descrizione": "Un faro che non si accende piu'.",
                       "per_chi": "Mistero.", "campagna": f"# Campagna: {titolo}\n\n## Ambientazione\n\nUn faro."})


def test_avventura_su_misura(con_master, client):
    finto = con_master([risposta("end_turn", blocco_testo(campagna_scritta()))])
    r = client.post("/api/campagne", json={"nome": "Il Faro", "ambientazione": "su_misura", "personaggi": "nuovi",
                                           "spunti": "un faro, una nave fantasma, pochi combattimenti"})
    assert r.status_code == 200
    testo = campagne.leggi_testo("il-faro", "campagna.md")
    assert testo.startswith("# Campagna: Il Faro Spento")
    assert "creato i loro personaggi da zero" in testo
    assert campagne.leggi_personaggi("il-faro") == {}
    richiesta = finto.richieste[0]
    assert "nave fantasma" in richiesta["messages"][0]["content"]
    assert "Le Miniere di Ferrobruno" in richiesta["system"]  # l'esempio del formato
    assert richiesta["max_tokens"] > 16000  # in streaming
    # Il costo della scrittura va nel conto della serata.
    assert server.locanda.trova(r.json()["codice"]).costi["chiamate"] == 1


def test_avventura_importata_da_pdf(con_master, client):
    import base64
    finto = con_master([risposta("end_turn", blocco_testo(campagna_scritta("La Torre")))])
    pdf = base64.b64encode(b"%PDF-1.4 finto").decode()
    r = client.post("/api/campagne", json={"nome": "Torre", "ambientazione": "importata", "personaggi": "pronti",
                                           "pdf": pdf, "note": "Siamo in due."})
    assert r.status_code == 200
    blocchi = finto.richieste[0]["messages"][0]["content"]
    assert blocchi[0]["type"] == "document" and blocchi[0]["source"]["data"] == pdf
    assert "Siamo in due." in blocchi[-1]["text"]
    assert (campagne.cartella("torre") / "originale.pdf").read_bytes() == b"%PDF-1.4 finto"
    assert "Ilda" in finto.richieste[0]["system"]  # i personaggi pronti
    assert len(campagne.leggi_personaggi("torre")) == 5


def test_avventura_scritta_senza_master_o_con_nome_preso(con_master, client):
    r = client.post("/api/campagne", json={"nome": "X", "ambientazione": "su_misura", "spunti": "un drago"})
    assert r.status_code == 400  # senza master
    finto = con_master([])
    client.post("/api/campagne", json={"nome": "Presa"})
    r = client.post("/api/campagne", json={"nome": "Presa", "ambientazione": "su_misura", "spunti": "un drago"})
    assert r.status_code == 409
    assert finto.richieste == []  # nessuna spesa per un nome gia' preso
    r = client.post("/api/campagne", json={"nome": "Vuota", "ambientazione": "importata"})
    assert r.status_code == 400 and finto.richieste == []


def test_se_il_master_non_scrive_l_avventura(con_master, client):
    con_master([RuntimeError("rete giu'")])
    r = client.post("/api/campagne", json={"nome": "Faro", "ambientazione": "su_misura", "spunti": "un faro"})
    assert r.status_code == 400
    assert not campagne.cartella("faro").exists()


def test_parola_d_ordine(client, monkeypatch):
    # Senza parola d'ordine tutto e' aperto, come a casa.
    assert client.get("/api/campagne").status_code == 200
    monkeypatch.setenv("LOCANDA_PAROLA_DORDINE", "lanterna")
    client.cookies.clear()
    assert client.get("/api/campagne").status_code == 401
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/accesso?dopo=/"
    assert client.get("/accesso").status_code == 200
    assert client.get("/static/style.css").status_code == 200
    assert client.post("/api/accesso", json={"parola": "sbagliata"}).status_code == 401
    assert client.post("/api/accesso", json={"parola": "lanterna"}).status_code == 200
    assert client.get("/api/campagne").status_code == 200  # il cookie ora c'e'
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    with client.websocket_connect(f"/ws/{codice}") as tv:
        assert tv.receive_json()["tipo"] == "stato"


def test_dal_qr_si_entra_senza_parola(client, monkeypatch):
    from app import accesso
    monkeypatch.setenv("LOCANDA_PAROLA_DORDINE", "lanterna")
    client.post("/api/accesso", json={"parola": "lanterna"})
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    stanza = server.locanda.trova(codice)
    indirizzo = server.indirizzo_telefono(SimpleNamespace(url=SimpleNamespace(
        hostname="locanda.example", port=None, scheme="https")), stanza, con_chiave=True)
    assert indirizzo == f"https://locanda.example/telefono/{codice}?chiave={accesso.gettone()}"
    # Un telefono nuovo, senza cookie, entra con il gettone del QR.
    client.cookies.clear()
    r = client.get(f"/telefono/{codice}?chiave={accesso.gettone()}")
    assert r.status_code == 200 and accesso.NOME_COOKIE in r.cookies
    client.cookies.clear()
    assert client.get(f"/telefono/{codice}?chiave=falsa", follow_redirects=False).status_code == 303
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/ws/{codice}") as tv:
            tv.receive_json()


def test_il_master_propone_un_personaggio_dall_idea(con_master, client):
    codice = client.post("/api/campagne", json={"nome": "Nuova", "personaggi": "nuovi"}).json()["codice"]
    # Senza Claude il modo "a parole" non c'e'.
    r = client.post(f"/api/stanze/{codice}/proposta", json={"idea": "un vecchio marinaio guaritore"})
    assert r.status_code == 503
    proposta = {"specie": "umano", "classe": "druido", "origine": "guida",
                "spiegazione": "Un druido parla con il mare.", "consiglio": "Oppure un chierico?"}
    finto = con_master([risposta("end_turn", blocco_testo(json.dumps(proposta)))])
    r = client.post(f"/api/stanze/{codice}/proposta", json={"nome": "Baldo", "idea": "un vecchio marinaio guaritore"})
    assert r.json() == proposta
    richiesta = finto.richieste[0]
    # Lo schema permette solo le chiavi che la Locanda conosce.
    schema = richiesta["output_config"]["format"]["schema"]
    assert "druido" in schema["properties"]["classe"]["enum"]
    assert "marinaio" in json.dumps(richiesta["messages"], ensure_ascii=False)
    # La proposta non crea ancora nessun personaggio.
    assert server.locanda.trova(codice).personaggi == {}


def test_proposta_sbagliata_o_vuota(con_master, client):
    codice = client.post("/api/campagne", json={"nome": "Nuova", "personaggi": "nuovi"}).json()["codice"]
    con_master([risposta("end_turn", blocco_testo(json.dumps(
        {"specie": "drago", "classe": "mago", "origine": "sapiente", "spiegazione": "", "consiglio": ""})))])
    assert client.post(f"/api/stanze/{codice}/proposta", json={"idea": "  "}).status_code == 400
    # Una specie che non esiste viene scartata, anche se lo schema non bastasse.
    assert client.post(f"/api/stanze/{codice}/proposta", json={"idea": "un drago mago"}).status_code == 502


def test_campagna_in_corso_con_le_schede(con_master, client):
    import base64
    scritta = {"titolo": "Le Terre del Nord", "descrizione": "x", "per_chi": "y",
               "campagna": "# Campagna: Le Terre del Nord\n\n## Prossima scena\n\nAl ponte.",
               "riassunti": "## Sessione uno\n\nIl drago e' fuggito."}
    schede = {"personaggi": [{
        "nome": "Thorin", "giocatore": "Luca", "descrizione": "Nano, guerriero di livello cinque",
        "storia": "Cerca la sua ascia.", "pf_max": 52, "ca": 19, "iniziativa": 1,
        "caratteristiche": {"FOR": 18, "DES": 12, "COS": 16, "INT": 10, "SAG": 12, "CAR": 8},
        "oro": 230, "inventario": ["Ascia"], "tiri_salvezza": [{"nome": "Forza", "bonus": 7}],
        "abilita": [{"nome": "Atletica", "bonus": 7}],
        "attacchi": [{"nome": "Ascia bipenne", "colpire": 7, "danni": "1d12+4 taglienti"}],
        "magie": [], "capacita": [{"nome": "Attacco extra", "descrizione": "Due attacchi."}]}]}
    finto = con_master([risposta("end_turn", blocco_testo(json.dumps(scritta))),
                        risposta("end_turn", blocco_testo(json.dumps(schede)))])
    foto = base64.b64encode(b"\xff\xd8finta").decode()
    r = client.post("/api/campagne", json={
        "nome": "Nord", "ambientazione": "in_corso", "master": "umano",
        "testo": "Appunti: il drago vive sul monte.", "finora": "Abbiamo combattuto il drago.",
        "schede": [{"nome": "thorin.jpg", "tipo": "image/jpeg", "dati": foto}]})
    assert r.status_code == 200
    # Due chiamate: la storia e le schede.
    storia, lettura = finto.richieste
    assert "materiale_del_master" in json.dumps(storia["messages"]) and "<finora>" in json.dumps(storia["messages"])
    assert lettura["messages"][0]["content"][0]["type"] == "image"
    # Le schede tengono il loro livello: 52 punti ferita, non quelli del primo livello.
    thorin = campagne.leggi_personaggi("nord")["thorin"]
    assert thorin["pf_max"] == thorin["pf"] == 52 and thorin["giocatore"] == "Luca"
    assert "Il drago e' fuggito" in campagne.leggi_testo("nord", "riassunti.md")
    assert "creano i giocatori" not in campagne.leggi_testo("nord", "campagna.md").lower()
    assert (campagne.cartella("nord") / "scheda-1.jpg").read_bytes() == b"\xff\xd8finta"
    assert (campagne.cartella("nord") / "finora.md").exists()
    # La serata la racconta un essere umano: lo schermo del master e' pronto.
    assert server.locanda.trova(r.json()["codice"]).master == "umano"


def test_campagna_in_corso_vuota_o_con_file_strani(con_master, client):
    finto = con_master([])
    r = client.post("/api/campagne", json={"nome": "Nord", "ambientazione": "in_corso"})
    assert r.status_code == 400
    r = client.post("/api/campagne", json={"nome": "Nord", "ambientazione": "in_corso", "finora": "Tante cose.",
                                           "schede": [{"nome": "x.exe", "tipo": "application/x-msdownload", "dati": "AAAA"}]})
    assert r.status_code == 400 and "PDF o foto" in r.json()["detail"]
    assert finto.richieste == []


def test_separa_turno():
    nomi = {"Franco": "franco", "Luna Bianca": "luna"}
    assert master_mod.separa_turno("Che fate?\nTocca a: tutti", nomi) == ("Che fate?", ["franco", "luna"], "all")
    assert master_mod.separa_turno("Luna, cosa vedi?\n**Tocca a: Luna**", nomi) == ("Luna, cosa vedi?", ["luna"], "all")
    assert master_mod.separa_turno("Nessuna riga finale.", nomi) == ("Nessuna riga finale.", [], "all")
    # The first answer is enough: from anyone, or from the first of some.
    assert master_mod.separa_turno("Chi apre?\nTocca a: chiunque", nomi) == ("Chi apre?", ["franco", "luna"], "first")
    assert master_mod.separa_turno("Chi?\nTocca a: il primo tra Franco e Luna", nomi)[1:] == (["franco", "luna"], "first")
    # With one name only, "first" and "all" are the same thing.
    assert master_mod.separa_turno("Tu?\nTocca a: il primo, Franco", nomi)[1:] == (["franco"], "all")


def test_join_text():
    # A sentence cut in half by a tool call continues on the same line.
    assert master_mod.join_text("La campana tace, e la partita", "finisce qui.") == "La campana tace, e la partita finisce qui."
    assert master_mod.join_text("Fine.", "Grazie.") == "Fine.\n\nGrazie."
    assert master_mod.join_text("", "Grazie.") == "Grazie."


def test_the_first_answer_is_enough(con_master, client):
    finto = con_master([
        risposta("end_turn", blocco_testo("Il guardiano chiede chi siete.\nTocca a: chiunque")),
        risposta("end_turn", blocco_testo("Vi lascia passare.\nTocca a: tutti")),
    ])
    codice = client.post("/api/demo", json={}).json()["codice"]
    partita_iniziata(codice, "ilda", "pim")
    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=ilda") as uno, \
         client.websocket_connect(f"/ws/{codice}?personaggio=pim") as due:
        for ws in (tv, uno, due):
            ws.receive_json()
        uno.send_json({"tipo": "azione", "testo": "Entriamo"})
        ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")
        stato = ricevi_fino_a(tv, lambda m: m["tipo"] == "stato")["stato"]
        assert (sorted(stato["attesi"]), stato["turn_mode"]) == (["ilda", "pim"], "first")
        # Pim answers first: the master starts right away, without waiting for Ilda.
        due.send_json({"tipo": "azione", "testo": "Viandanti della Locanda"})
        voce = ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")
        assert voce["voce"]["testo"] == "Vi lascia passare."
    assert "Viandanti della Locanda" in finto.richieste[1]["messages"][-1]["content"]


def test_the_demo_ending_asks_nobody(con_master, client):
    con_master([
        risposta("tool_use", blocco_testo("Siete stati bravissimi, e la partita"),
                 strumento("t1", "concludi_avventura", {"titolo": "La campana di Valfonda"})),
        risposta("end_turn", blocco_testo("finisce qui, tra i rintocchi.\nTocca a: tutti")),
    ])
    codice = client.post("/api/demo", json={}).json()["codice"]
    partita_iniziata(codice, "ilda", "pim")
    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=pim") as telefono:
        tv.receive_json()
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Suoniamo la campana"})
        voce = ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")
        assert voce["voce"]["testo"] == "Siete stati bravissimi, e la partita finisce qui, tra i rintocchi."
        stato = ricevi_fino_a(tv, lambda m: m["tipo"] == "stato" and m["stato"]["conclusa"])["stato"]
        assert stato["attesi"] == []  # no "scrivete le vostre azioni" after the end


def test_dice_wait_for_the_voice(con_master, client, monkeypatch):
    import time
    import app.stanze as stanze
    monkeypatch.setattr(stanze, "reading_time", lambda text: 30)
    con_master([
        risposta("tool_use", blocco_testo("Il ponte scricchiola sotto i vostri piedi."),
                 strumento("t1", "chiedi_tiro", {"personaggio": "brina", "facce": 20, "numero": 1,
                                                 "modificatore": 2, "motivo": "Acrobazia", "cd": 12})),
        risposta("end_turn", blocco_testo("Arrivi dall'altra parte.")),
    ])
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    partita_iniziata(codice, "brina")
    stanza = server.locanda.trova(codice)
    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        tv.receive_json()
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Attraverso il ponte"})
        prima = ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")
        numero = prima["voce"]["reading_id"]
        time.sleep(0.3)
        assert stanza.tiro_atteso is None  # the TV is still reading: no dice yet
        tv.send_json({"tipo": "letto", "reading_id": numero - 1})  # an old reading changes nothing
        time.sleep(0.2)
        assert stanza.tiro_atteso is None
        tv.send_json({"tipo": "letto", "reading_id": numero})
        richiesta = ricevi_fino_a(telefono, lambda m: m["tipo"] == "stato" and m["stato"]["tiro_atteso"])
        assert richiesta["stato"]["tiro_atteso"]["motivo"] == "Acrobazia"
        telefono.send_json({"tipo": "dado"})
        ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")


def test_without_voice_nothing_waits(con_master, client):
    con_master([
        risposta("tool_use", blocco_testo("Un topo sbuca dal buio."),
                 strumento("t1", "tira_dado", {"facce": 20, "numero": 1, "modificatore": 0, "motivo": "morso"})),
        risposta("end_turn", blocco_testo("Il topo manca il colpo.")),
    ])
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    partita_iniziata(codice, "brina")
    server.locanda.trova(codice).voce = "nessuna"
    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        tv.receive_json()
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Avanzo"})
        prima = ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")
        assert "reading_id" not in prima["voce"]
        ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "dado")


def test_il_master_aspetta_le_azioni_di_tutti(con_master, client):
    finto = con_master([
        risposta("end_turn", blocco_testo("Il ponte trema. Che fate?\nTocca a: tutti")),
        risposta("end_turn", blocco_testo("Pim, il ponte regge?\nTocca a: Pim")),
        risposta("end_turn", blocco_testo("Regge.")),
    ])
    codice = client.post("/api/demo", json={}).json()["codice"]
    partita_iniziata(codice, "ilda", "pim")
    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=ilda") as uno, \
         client.websocket_connect(f"/ws/{codice}?personaggio=pim") as due:
        for ws in (tv, uno, due):
            ws.receive_json()
        uno.send_json({"tipo": "azione", "testo": "Guardo il ponte"})
        voce = ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")
        assert voce["voce"]["testo"] == "Il ponte trema. Che fate?"  # la riga del turno non si legge
        stato = ricevi_fino_a(tv, lambda m: m["tipo"] == "stato")["stato"]
        assert sorted(stato["attesi"]) == ["ilda", "pim"]

        uno.send_json({"tipo": "azione", "testo": "Mi aggrappo alla corda"})
        stato = ricevi_fino_a(tv, lambda m: m["tipo"] == "stato")["stato"]
        assert stato["hanno_scritto"] == ["ilda"]
        assert len(finto.richieste) == 1  # il master aspetta Pim

        due.send_json({"tipo": "azione", "testo": "Corro dall'altra parte"})
        ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")
        stato = ricevi_fino_a(tv, lambda m: m["tipo"] == "stato")["stato"]
        assert stato["attesi"] == ["pim"]
        # Ora tocca solo a Pim: l'azione di Ilda non fa partire il master.
        uno.send_json({"tipo": "azione", "testo": "Intervengo io"})
        due.send_json({"tipo": "azione", "testo": "Salto"})
        ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")

    secondo = finto.richieste[1]["messages"][-1]["content"]
    assert "Mi aggrappo alla corda" in secondo and "Corro dall'altra parte" in secondo
    assert "Intervengo io" not in finto.richieste[2]["messages"][-1]["content"]


def test_old_reasoning_does_not_travel():
    """Finished turns lose their thinking blocks; the turn in progress keeps them."""
    pensiero = {"type": "thinking", "thinking": "", "signature": "firma"}
    storia = [
        {"role": "user", "content": "Entro"},
        {"role": "assistant", "content": [pensiero, {"type": "text", "text": "La porta cigola."}]},
        {"role": "user", "content": "Apro"},
        {"role": "assistant", "content": [pensiero, {"type": "tool_use", "id": "t1", "name": "tira_dado", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "12"}]},
    ]
    inviata = master_mod.without_old_thinking(storia, keep_from=2)
    assert inviata[1]["content"] == [{"type": "text", "text": "La porta cigola."}]
    assert inviata[3]["content"][0] == pensiero  # the turn in progress keeps its reasoning
    assert storia[1]["content"][0] == pensiero  # the saved story is not touched
    # Without a turn in progress (the summary), no reasoning at all.
    assert all(b["type"] != "thinking" for m in master_mod.without_old_thinking(storia)
               if m["role"] == "assistant" for b in m["content"])
    # An answer made only of reasoning does not become empty.
    solo = master_mod.without_old_thinking([{"role": "assistant", "content": [pensiero]}])
    assert solo[0]["content"] == [{"type": "text", "text": "..."}]


def test_instructions_stay_the_same_for_the_whole_turn(con_master, client, monkeypatch):
    """Even if the instructions change in the middle of a turn (a place painted
    by a tool, for example), every call of that turn sends the same ones."""
    pensiero = SimpleNamespace(type="thinking", thinking="", signature="firma")
    finto = con_master([
        risposta("tool_use", pensiero, strumento("t1", "cambia_scena", {"titolo": "La cripta"})),
        risposta("end_turn", blocco_testo("Scendete nella cripta. Cosa fate?")),
        risposta("end_turn", blocco_testo("Il buio vi avvolge. Cosa fate?")),
    ])
    versione = iter(range(100))
    monkeypatch.setattr(master_mod, "sistema", lambda stanza: f"istruzioni {next(versione)}")
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    partita_iniziata(codice, "brina")
    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        tv.receive_json()
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Scendo"})
        ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")
        ricevi_fino_a(tv, lambda m: m["tipo"] == "stato")
        telefono.send_json({"tipo": "azione", "testo": "Accendo la torcia"})
        ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master"
                      and "buio" in m["voce"]["testo"])
    primo, secondo, terzo = finto.richieste
    assert primo["system"] == secondo["system"]  # same turn, same instructions
    assert terzo["system"] != primo["system"]  # a new turn may have new ones
    # In the middle of the first turn the reasoning goes back as it was...
    assert secondo["messages"][1]["content"][0]["type"] == "thinking"
    # ...in the next turn it does not travel any more.
    assert all(b["type"] != "thinking" for m in terzo["messages"]
               if m["role"] == "assistant" for b in m["content"])


def test_the_session_closes_even_if_the_master_cannot_summarise(con_master, client):
    con_master([
        risposta("end_turn", blocco_testo("Il mulino cigola nel buio. Cosa fai?")),
        RuntimeError("400: invalid signature in thinking block"),
        RuntimeError("the comic cannot be made either"),
    ])
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    partita_iniziata(codice, "brina")
    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        tv.receive_json()
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Entro nel mulino"})
        ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "master")
        ricevi_fino_a(tv, lambda m: m["tipo"] == "stato")
        tv.send_json({"tipo": "chiudi_sessione"})
        fine = ricevi_fino_a(tv, lambda m: m["tipo"] == "sessione_chiusa")
        assert fine["sessione"] == 2
    riassunti = campagne.leggi_testo("prova", "riassunti.md")
    assert "Riassunto automatico" in riassunti
    assert "Il mulino cigola nel buio" in riassunti


def test_a_demo_left_half_way_is_resumed_after_a_restart(client):
    """After a restart no room is open: opening the demo must not wipe tonight's game (7/12)."""
    codice = client.post("/api/demo", json={}).json()["codice"]
    stanza = server.locanda.trova(codice)
    stanza.iniziata = True
    stanza.storia = [{"role": "user", "content": "Entriamo"},
                     {"role": "assistant", "content": [{"type": "text", "text": "La porta cigola."}]}]
    stanza.salva()
    server.locanda.stanze.clear()  # the server restarts

    demo = client.get("/api/campagne").json()["demo"]
    assert demo["in_corso"] is True and demo["conclusa"] is False
    nuovo = client.post("/api/demo", json={}).json()["codice"]
    assert server.locanda.trova(nuovo).storia[1]["content"][0]["text"] == "La porta cigola."

    # "Ricomincia" still starts again from scratch.
    server.locanda.stanze.clear()
    da_capo = client.post("/api/demo", json={"da_capo": True}).json()["codice"]
    assert server.locanda.trova(da_capo).storia == []


def test_a_fight_never_starts_with_dice(con_master, client):
    """The turn that brings the enemies has no dice: initiative comes in the next one (7/12)."""
    finto = con_master([
        risposta("tool_use", blocco_testo("La botola cede."),
                 strumento("t1", "aggiungi_nemici", {"nemici": [{"nome": "Topo gigante", "tipo": "bestia", "pf": 7}]}),
                 strumento("t2", "tira_dado", {"facce": 20, "modificatore": 2, "numero": 1,
                                                "motivo": "iniziativa del topo"})),
        risposta("end_turn", blocco_testo("Un topo enorme vi sbarra la scala. Tocca a: Brina")),
        risposta("tool_use", strumento("t3", "tira_dado", {"facce": 20, "modificatore": 2, "numero": 1,
                                                          "motivo": "iniziativa del topo"})),
        risposta("end_turn", blocco_testo("Il topo e' piu' lento di te.")),
    ])
    codice = client.post("/api/campagne", json={"nome": "Prova"}).json()["codice"]
    partita_iniziata(codice, "brina")
    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        tv.receive_json()
        telefono.receive_json()
        telefono.send_json({"tipo": "azione", "testo": "Apro la botola"})
        ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"].get("testo", "").startswith("Un topo enorme"))
        aggiunti, tiro = finto.richieste[1]["messages"][-1]["content"]
        assert "niente dadi" in json.loads(aggiunti["content"])["adesso"]
        assert tiro["is_error"] and "turno dopo" in tiro["content"]
        assert not any(v["tipo"] == "dado" for v in server.locanda.trova(codice).diario)
        # The next turn the initiative is rolled as usual.
        telefono.send_json({"tipo": "azione", "testo": "Tiro l'iniziativa"})
        ricevi_fino_a(tv, lambda m: m["tipo"] == "voce" and m["voce"].get("testo", "").startswith("Il topo"))
        assert any(v["tipo"] == "dado" for v in server.locanda.trova(codice).diario)
