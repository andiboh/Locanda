"""La mappa a quadretti: generazione, movimento, e il giro completo tra master e telefono."""

import base64

import pytest
from fastapi.testclient import TestClient

import app.main as server
from app import campagne, mappa
from app.master import AMBIENTI
from tests.test_schermo_master import ricevi_fino_a, stanza_umana


@pytest.fixture
def client():
    with TestClient(server.app) as c:
        yield c


@pytest.mark.parametrize("ambiente", AMBIENTI)
def test_ogni_mappa_si_attraversa(ambiente):
    """Qualunque ambiente, il gruppo (a sinistra) puo' sempre raggiungere i nemici (a destra)."""
    for seme in ("uno", "due", "tre"):
        griglia = mappa.genera(ambiente, seme)
        assert len(griglia) == mappa.ALTEZZA and all(len(r) == mappa.LARGHEZZA for r in griglia)
        m = {"griglia": griglia, "pedine": {}}
        partenza = mappa.libero_vicino(m, 1, 6, set())
        arrivo = mappa.libero_vicino(m, mappa.LARGHEZZA - 2, 6, set())
        assert arrivo in mappa.raggiungibili(griglia, partenza, 999, set())
    # Stesso ambiente e stesso seme: la stessa mappa.
    assert mappa.genera(ambiente, "uno") == mappa.genera(ambiente, "uno")


def test_movimento_terreno_difficile_e_ostacoli():
    griglia = ["." * mappa.LARGHEZZA for _ in range(mappa.ALTEZZA)]
    griglia[5] = "..~~" + "." * (mappa.LARGHEZZA - 4)
    griglia[4] = "...#" + "." * (mappa.LARGHEZZA - 4)
    costi = mappa.raggiungibili(griglia, (0, 5), 6, set())
    assert costi[(1, 5)] == 1
    assert costi[(2, 5)] == 3  # uno per arrivare accanto, due per entrare nell acqua
    assert (3, 4) not in costi  # il muro non si attraversa
    assert (7, 5) not in costi  # troppo lontano
    m = {"griglia": griglia, "pedine": {"pg:a": {"x": 0, "y": 5}, "nemico:b": {"x": 1, "y": 6}}}
    with pytest.raises(ValueError):
        mappa.muovi(m, "pg:a", 1, 6, 6)  # occupato
    with pytest.raises(ValueError):
        mappa.muovi(m, "pg:a", 10, 5, 6)  # troppo lontano
    mappa.muovi(m, "pg:a", 4, 5, 6)
    assert m["pedine"]["pg:a"] == {"x": 4, "y": 5}
    # Il nemico va verso il personaggio e si ferma accanto.
    assert mappa.muovi_verso(m, "nemico:b", "pg:a", 6) == 1


def test_nemici_in_campo_portano_la_mappa(client):
    codice, stanza = stanza_umana(client)
    with client.websocket_connect(f"/ws/{codice}?m={stanza.chiave_master}") as master, \
         client.websocket_connect(f"/ws/{codice}?personaggio=brina") as telefono:
        master.receive_json()
        telefono.receive_json()
        master.send_json({"tipo": "strumento", "nome": "aggiungi_nemici",
                          "dati": {"nemici": [{"nome": "Rana", "tipo": "bestia", "pf": 8}]}})
        stato = ricevi_fino_a(telefono, lambda m: m["tipo"] == "stato" and m["stato"]["mappa"])["stato"]
        pedine = stato["mappa"]["pedine"]
        assert set(pedine) == {"pg:brina", "nemico:Rana"}
        assert pedine["pg:brina"]["x"] < pedine["nemico:Rana"]["x"]  # il gruppo a sinistra
        assert stato["mappa"]["velocita"]["brina"] == 6  # nove metri

        # Il telefono muove la sua pedina di un quadretto libero: il server accetta.
        da = pedine["pg:brina"]
        griglia = stato["mappa"]["griglia"]
        meta = next((da["x"] + dx, da["y"] + dy) for dx, dy in mappa.DIREZIONI
                    if griglia[da["y"] + dy][da["x"] + dx] not in mappa.BLOCCANO)
        telefono.send_json({"tipo": "muovi", "x": 99, "y": 99})  # fuori mappa: ignorato
        telefono.send_json({"tipo": "muovi", "x": meta[0], "y": meta[1]})
        stato = ricevi_fino_a(telefono, lambda m: m["tipo"] == "stato"
                              and m["stato"]["mappa"]["pedine"]["pg:brina"] != da)["stato"]
        assert stato["mappa"]["pedine"]["pg:brina"] == {"x": meta[0], "y": meta[1]}

        # Il master porta la rana accanto a Brina, poi il combattimento finisce.
        master.send_json({"tipo": "strumento", "nome": "muovi_nemico",
                          "dati": {"nome": "Rana", "verso": "brina", "metri": 30}})
        ricevi_fino_a(telefono, lambda m: m["tipo"] == "stato" and mappa.distanza(
            tuple(m["stato"]["mappa"]["pedine"]["nemico:Rana"].values()),
            tuple(m["stato"]["mappa"]["pedine"]["pg:brina"].values())) == 1)
        from app.master import stato_per_il_master
        assert "Sulla mappa, Rana e' in mischia con Brina." in stato_per_il_master(stanza)
        master.send_json({"tipo": "strumento", "nome": "togli_nemici", "dati": {}})
        assert ricevi_fino_a(telefono, lambda m: m["tipo"] == "stato" and m["stato"]["mappa"] is None)


def test_mappe_caricate_dal_gruppo(client):
    """Le mappe caricate restano nella campagna e si usano nei combattimenti, in ordine."""
    codice, stanza = stanza_umana(client)
    cartella = campagne.cartella(stanza.campagna) / "mappe"
    cartella.mkdir()
    png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=")
    (cartella / "mappa-01.png").write_bytes(png)
    stanza.mappe_proprie = True
    assert client.get(f"/api/stanze/{codice}/mappe/mappa-01.png").content == png
    assert client.get(f"/api/stanze/{codice}/mappe/..%2Fcampagna.md").status_code == 404
    with client.websocket_connect(f"/ws/{codice}?m={stanza.chiave_master}") as master:
        master.receive_json()
        master.send_json({"tipo": "strumento", "nome": "aggiungi_nemici",
                          "dati": {"nemici": [{"nome": "Lupo", "tipo": "bestia", "pf": 11}]}})
        stato = ricevi_fino_a(master, lambda m: m["tipo"] == "stato" and m["stato"]["mappa"])["stato"]
    assert stato["mappa"]["immagine"] == f"/api/stanze/{codice}/mappe/mappa-01.png"
    assert set(stato["mappa"]["griglia"][0]) == {"."}  # su un'immagine si cammina ovunque


def test_nuova_campagna_con_le_mappe_rifiuta_file_strani():
    richiesta = server.NuovaCampagna(nome="x", mappe=[server.FileCaricato(tipo="application/pdf", dati="")])
    with pytest.raises(ValueError):
        server.mappe_caricate(richiesta)
