"""Il server della Locanda.

Avvio in locale:
    uvicorn app.main:app --host 0.0.0.0 --port 8000

Indirizzi:
    /                      pagina iniziale: crea una stanza o entra in una esistente
    /tv/CODICE             la vista per la TV
    /telefono/CODICE       la vista per il telefono di un giocatore
    /ws/CODICE             il canale WebSocket in tempo reale della stanza
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import dadi
from app.stanze import Locanda

CARTELLA_STATIC = Path(__file__).resolve().parent / "static"
LUNGHEZZA_MAX_AZIONE = 500

app = FastAPI(title="La Locanda dei Viandanti")
app.mount("/static", StaticFiles(directory=CARTELLA_STATIC), name="static")
locanda = Locanda()


# Pagine HTML ---------------------------------------------------------------

@app.get("/")
def pagina_iniziale():
    return FileResponse(CARTELLA_STATIC / "home.html")


@app.get("/tv/{codice}")
def pagina_tv(codice: str):
    return FileResponse(CARTELLA_STATIC / "tv.html")


@app.get("/telefono/{codice}")
def pagina_telefono(codice: str):
    return FileResponse(CARTELLA_STATIC / "telefono.html")


# API -----------------------------------------------------------------------

@app.post("/api/stanze")
def crea_stanza():
    stanza = locanda.nuova_stanza()
    return {"codice": stanza.codice}


@app.get("/api/stanze/{codice}")
def leggi_stanza(codice: str):
    stanza = locanda.trova(codice)
    if stanza is None:
        raise HTTPException(status_code=404, detail="Stanza non trovata")
    return {
        "codice": stanza.codice,
        "personaggi": {chiave: p["nome"] for chiave, p in stanza.personaggi.items()},
    }


# Tempo reale ---------------------------------------------------------------

@app.websocket("/ws/{codice}")
async def canale_stanza(ws: WebSocket, codice: str, personaggio: str | None = None):
    stanza = locanda.trova(codice)
    if stanza is None:
        await ws.close(code=4404)
        return
    if personaggio is not None and personaggio not in stanza.personaggi:
        await ws.close(code=4400)
        return

    await ws.accept()
    stanza.connessioni.add(ws)
    await ws.send_json({"tipo": "stato", "stato": stanza.stato()})

    try:
        while True:
            messaggio = await ws.receive_json()
            if personaggio is None:
                continue  # la TV guarda soltanto, non manda azioni
            voce = crea_voce(stanza.personaggi[personaggio]["nome"], messaggio)
            if voce is None:
                continue
            stanza.annota(voce)
            await stanza.trasmetti({"tipo": "voce", "voce": voce})
    except WebSocketDisconnect:
        pass
    finally:
        stanza.connessioni.discard(ws)


def crea_voce(autore: str, messaggio: dict) -> dict | None:
    """Trasforma un messaggio del telefono in una voce del diario."""
    tipo = messaggio.get("tipo")

    if tipo == "azione":
        testo = str(messaggio.get("testo", "")).strip()[:LUNGHEZZA_MAX_AZIONE]
        if not testo:
            return None
        return {"tipo": "azione", "autore": autore, "testo": testo}

    if tipo == "dado":
        try:
            risultato = dadi.tira(int(messaggio.get("facce", 20)))
        except (TypeError, ValueError):
            return None
        return {"tipo": "dado", "autore": autore, "risultato": risultato}

    return None
