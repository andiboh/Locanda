"""Lo schermo del master umano: entra solo con la chiave e tira i fili della serata."""

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import app.main as server
from tests.aiuti import partita_iniziata


@pytest.fixture
def client():
    with TestClient(server.app) as c:
        yield c


def stanza_umana(client):
    codice = client.post("/api/campagne", json={"nome": "Serata", "master": "umano"}).json()["codice"]
    partita_iniziata(codice, "brina")
    stanza = server.locanda.trova(codice)
    return codice, stanza


def ricevi_fino_a(ws, condizione, massimo=20):
    for _ in range(massimo):
        messaggio = ws.receive_json()
        if condizione(messaggio):
            return messaggio
    raise AssertionError("Messaggio atteso non arrivato")


def test_senza_chiave_niente_segreti(client):
    codice, stanza = stanza_umana(client)
    assert client.get(f"/api/stanze/{codice}/materiale").status_code == 403
    assert client.get(f"/api/stanze/{codice}/materiale?m=sbagliata").status_code == 403
    dati = client.get(f"/api/stanze/{codice}/materiale?m={stanza.chiave_master}").json()
    assert "Ambientazione" in dati["storia"]
    # La chiave non viaggia mai nello stato che ricevono TV e telefoni.
    assert stanza.chiave_master not in str(stanza.stato())
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/ws/{codice}?m=sbagliata") as ws:
            ws.receive_json()


def test_qr_del_master_solo_con_master_umano(client):
    codice, stanza = stanza_umana(client)
    assert client.get(f"/api/stanze/{codice}/qr-master").headers["content-type"] == "image/svg+xml"
    stanza.master = "pieno"
    assert client.get(f"/api/stanze/{codice}/qr-master").status_code == 404


def test_il_master_racconta_e_chiede_un_tiro(client):
    codice, stanza = stanza_umana(client)
    with client.websocket_connect(f"/ws/{codice}?m={stanza.chiave_master}") as master, \
         client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        master.receive_json()
        telefono.receive_json()
        master.send_json({"tipo": "racconta", "testo": "La porta cigola."})
        voce = ricevi_fino_a(telefono, lambda m: m["tipo"] == "voce")["voce"]
        assert voce == {"tipo": "master", "autore": "Master", "testo": "La porta cigola."}
        master.send_json({"tipo": "chiedi_tiro", "personaggio": "brina", "facce": 20, "numero": 1,
                          "modificatore": 3, "cd": 12, "motivo": "Prova di Atletica"})
        stato = ricevi_fino_a(telefono, lambda m: m["tipo"] == "stato" and m["stato"]["tiro_atteso"])["stato"]
        assert stato["tiro_atteso"]["cd"] == 12
        # Il giocatore tira dal telefono: il tiro si chiude e tutti vedono l'esito.
        telefono.send_json({"tipo": "dado", "facce": 20})
        dado = ricevi_fino_a(master, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "dado")["voce"]
        assert dado["motivo"] == "Prova di Atletica" and dado["risultato"]["modificatore"] == 3
        assert stanza.tiro_atteso is None


def test_il_master_usa_gli_strumenti_di_claude(client):
    codice, stanza = stanza_umana(client)
    with client.websocket_connect(f"/ws/{codice}?m={stanza.chiave_master}") as master:
        master.receive_json()
        master.send_json({"tipo": "strumento", "nome": "aggiungi_nemici",
                          "dati": {"nemici": [{"nome": "Coboldo", "tipo": "umanoide", "pf": 5}] * 2}})
        stato = ricevi_fino_a(master, lambda m: m["tipo"] == "stato")["stato"]
        assert [n["nome"] for n in stato["nemici"]] == ["Coboldo", "Coboldo 2"]
        master.send_json({"tipo": "strumento", "nome": "ferisci_nemico", "dati": {"nome": "Coboldo", "variazione": -5}})
        stato = ricevi_fino_a(master, lambda m: m["tipo"] == "stato")["stato"]
        assert stato["nemici"][0]["pf"] == 0
        master.send_json({"tipo": "strumento", "nome": "modifica_pf", "dati": {"personaggio": "brina", "variazione": -2}})
        stato = ricevi_fino_a(master, lambda m: m["tipo"] == "stato")["stato"]
        assert stato["personaggi"]["brina"]["pf"] == stato["personaggi"]["brina"]["pf_max"] - 2
        # Un nemico che non c'e', o uno strumento che il master umano non ha: un errore, non un crollo.
        master.send_json({"tipo": "strumento", "nome": "ferisci_nemico", "dati": {"nome": "Drago", "variazione": -5}})
        assert ricevi_fino_a(master, lambda m: m["tipo"] == "errore")["testo"].startswith("Non sono riuscito")
        master.send_json({"tipo": "strumento", "nome": "concludi_avventura", "dati": {}})
        master.send_json({"tipo": "tiro_nascosto", "facce": 20, "modificatore": 2})
        nascosto = ricevi_fino_a(master, lambda m: m["tipo"] == "tiro_nascosto")
        assert nascosto["risultato"]["modificatore"] == 2
    # Il tiro nascosto non finisce nel diario.
    assert not any(v["tipo"] == "dado" for v in stanza.diario)
    assert stanza.fine_in_arrivo is None


def test_con_claude_lo_schermo_del_master_e_spento(client):
    codice, stanza = stanza_umana(client)
    stanza.master = "pieno"
    with client.websocket_connect(f"/ws/{codice}?m={stanza.chiave_master}") as master:
        master.receive_json()
        master.send_json({"tipo": "racconta", "testo": "Ciao"})
        assert master.receive_json()["tipo"] == "errore"
    assert not any(v["tipo"] == "master" for v in stanza.diario)


def test_dadi_veri_il_giocatore_scrive_il_numero(client):
    codice, stanza = stanza_umana(client)
    with client.websocket_connect(f"/ws/{codice}") as tv, \
         client.websocket_connect(f"/ws/{codice}?m={stanza.chiave_master}") as master, \
         client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        tv.receive_json()
        master.receive_json()
        telefono.receive_json()
        tv.send_json({"tipo": "scegli_dadi", "dadi": "fisici"})
        assert ricevi_fino_a(telefono, lambda m: m["tipo"] == "stato")["stato"]["dadi"] == "fisici"
        master.send_json({"tipo": "chiedi_tiro", "personaggio": "brina", "facce": 20, "numero": 1,
                          "modificatore": 3, "cd": 15, "motivo": "Prova di Atletica"})
        ricevi_fino_a(telefono, lambda m: m["tipo"] == "stato" and m["stato"]["tiro_atteso"])
        # Un numero impossibile per un d20 non conta: il tiro resta aperto.
        telefono.send_json({"tipo": "dado", "valore": 25})
        telefono.send_json({"tipo": "dado", "valore": "tanto"})
        telefono.send_json({"tipo": "dado", "valore": 14})
        voce = ricevi_fino_a(telefono, lambda m: m["tipo"] == "voce" and m["voce"]["tipo"] == "dado")["voce"]
        assert voce["risultato"]["tiri"] == [14] and voce["risultato"]["totale"] == 17
    assert stanza.tiro_atteso is None and stanza.dadi == "fisici"


def test_la_storia_preparata_per_il_master(client, monkeypatch):
    import json
    from app import campagne
    from app.master import Master
    codice, stanza = stanza_umana(client)
    url = f"/api/stanze/{codice}/materiale?m={stanza.chiave_master}"
    # Il Guado delle Lucciole ha gia' la sua preparazione: scene, brani e nemici.
    prep = client.get(url).json()["preparazione"]
    assert prep["scene"][0]["brani"] and {n["nome"] for n in prep["nemici"]} >= {"Rana gigante", "Fuoco fatuo"}
    # Senza preparazione, Claude la scrive una volta e resta nella campagna.
    (campagne.cartella(stanza.campagna) / "master.json").unlink()
    assert client.get(url).json()["preparazione"] is None
    assert client.post(f"/api/stanze/{codice}/preparazione?m={stanza.chiave_master}").status_code == 503
    dal_master = {"scene": [{"titolo": "Scena uno", "brani": ["Piove."], "note": "Segreto.", "nemici": ["Lupo"]}],
                  "nemici": [{"nome": "Lupo", "tipo": "drago_finto", "pf": 9999, "ca": 13, "attacco": "morso"}]}

    from tests.test_master import FintoClient, blocco_testo, risposta
    monkeypatch.setattr(server, "master", Master(FintoClient([risposta("end_turn", blocco_testo(json.dumps(dal_master)))])))
    assert client.post(f"/api/stanze/{codice}/preparazione?m=sbagliata").status_code == 403
    pronta = client.post(f"/api/stanze/{codice}/preparazione?m={stanza.chiave_master}").json()
    # Il codice controlla quello che arriva: tipo sconosciuto e punti ferita assurdi corretti.
    assert pronta["nemici"][0] == {"nome": "Lupo", "tipo": "mostro", "pf": 500, "ca": 13, "attacco": "morso"}
    assert client.get(url).json()["preparazione"]["scene"][0]["brani"] == ["Piove."]


def test_sfondi_scena_controllati():
    """Un ambiente sconosciuto non cambia lo sfondo; la preparazione ha sempre ambiente e momento."""
    import asyncio

    from app import master, preparazione
    from app.stanze import Stanza

    stanza = Stanza(codice="SFON", campagna="x", nome_campagna="x", personaggi={})

    async def nessuno(_):
        return None

    asyncio.run(master.esegui_strumento(stanza, "cambia_scena",
                                        {"titolo": "Il bosco", "ambiente": "foresta", "momento": "giorno"}, nessuno))
    assert (stanza.scena, stanza.ambiente, stanza.momento) == ("Il bosco", "foresta", "giorno")
    asyncio.run(master.esegui_strumento(stanza, "cambia_scena",
                                        {"titolo": "Altrove", "ambiente": "luna", "momento": "mezzodi"}, nessuno))
    assert (stanza.scena, stanza.ambiente, stanza.momento) == ("Altrove", "foresta", "giorno")

    pulita = preparazione.pulisci({"scene": [{"titolo": "Uno", "brani": ["a"], "note": "", "nemici": [],
                                              "ambiente": "spazio"}], "nemici": []})
    assert (pulita["scene"][0]["ambiente"], pulita["scene"][0]["momento"]) == ("locanda", "notte")


def test_sfondi_uguali_nel_codice_e_nel_disegno():
    """Gli ambienti che il master puo' scegliere sono tutti disegnati in sfondi.js."""
    from pathlib import Path

    from app import master
    disegni = (Path(__file__).parent.parent / "app" / "static" / "sfondi.js").read_text(encoding="utf-8")
    for ambiente in master.AMBIENTI:
        assert f"  {ambiente}:" in disegni or f"  {ambiente}(" in disegni, ambiente


def test_weather_follows_the_scene():
    """The weather comes with cambia_scena; a new place without it is clear again."""
    import asyncio
    from pathlib import Path

    from app import master
    from app.stanze import Stanza

    stanza = Stanza(codice="METE", campagna="x", nome_campagna="x", personaggi={})

    async def nobody(_):
        return None

    asyncio.run(master.esegui_strumento(stanza, "cambia_scena", {"titolo": "Il passo", "ambiente": "montagna",
                                                                 "momento": "notte", "meteo": "neve"}, nobody))
    assert stanza.weather == "neve" and stanza.stato()["weather"] == "neve"
    # The human master screen may not send it: the new place is clear.
    asyncio.run(master.esegui_strumento(stanza, "cambia_scena", {"titolo": "La valle", "ambiente": "foresta",
                                                                 "momento": "giorno"}, nobody))
    assert stanza.weather == "sereno"
    asyncio.run(master.esegui_strumento(stanza, "cambia_scena", {"titolo": "Boh", "ambiente": "foresta",
                                                                 "momento": "giorno", "meteo": "grandine"}, nobody))
    assert stanza.weather == "sereno"
    # Every weather the master can choose is drawn on the TV.
    drawn = (Path(__file__).parent.parent / "app" / "static" / "atmosphere.js").read_text(encoding="utf-8")
    for weather in master.WEATHERS[1:]:
        assert f"    {weather}: {{" in drawn, weather
