"""Il server della Locanda.

Avvio in locale:
    uvicorn app.main:app --host 0.0.0.0 --port 8000

Indirizzi:
    /                      pagina iniziale: continua o crea una campagna, oppure entra con un codice
    /tv/CODICE             la vista per la TV
    /telefono/CODICE       la vista per il telefono di un giocatore
    /ws/CODICE             il canale WebSocket in tempo reale della stanza
    /api/campagne          elenco delle campagne (GET) o nuova campagna (POST)
    /api/campagne/ID/fissa fissa o sgancia una campagna in cima all'elenco
    /api/demo              apre la demo, o la ricomincia da capo
    /api/stanze/CODICE/costi   token usati e costo stimato del master
    /api/stanze/CODICE/qr      il codice QR per entrare dal telefono (immagine SVG)

Il master si accende da solo se nel file .env c'e' ANTHROPIC_API_KEY.
"""

import asyncio
import io
import logging
from pathlib import Path

from dotenv import load_dotenv

# Legge il file .env prima di tutto il resto, cosi' la chiave API e le
# impostazioni del master sono gia' disponibili quando servono.
load_dotenv()

import segno
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import campagne, dadi, rete
from app.master import crea_master
from app.stanze import TEMI, Locanda, Stanza

CARTELLA_STATIC = Path(__file__).resolve().parent / "static"
LUNGHEZZA_MAX_AZIONE = 500

app = FastAPI(title="La Locanda dei Viandanti")
app.mount("/static", StaticFiles(directory=CARTELLA_STATIC), name="static")
locanda = Locanda()
master = crea_master()
turni_in_corso: set[asyncio.Task] = set()
log = logging.getLogger("locanda")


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

class NuovaCampagna(BaseModel):
    nome: str


class AperturaStanza(BaseModel):
    campagna: str


class Fissaggio(BaseModel):
    fissata: bool


class AperturaDemo(BaseModel):
    da_capo: bool = False


def stanza_aperta(id_campagna: str) -> Stanza | None:
    return next((s for s in locanda.stanze.values() if s.campagna == id_campagna), None)


@app.get("/api/campagne")
def elenco_campagne():
    return {
        "demo": {"nome": campagne.NOME_DEMO, "in_corso": stanza_aperta(campagne.ID_DEMO) is not None},
        "campagne": campagne.elenca(),
    }


@app.post("/api/campagne/{id_campagna}/fissa")
def fissa_campagna(id_campagna: str, richiesta: Fissaggio):
    try:
        campagne.fissa(id_campagna, richiesta.fissata)
    except (ValueError, FileNotFoundError):
        raise HTTPException(status_code=404, detail="Campagna non trovata")
    return {"fissata": richiesta.fissata}


@app.post("/api/demo")
async def apri_demo(richiesta: AperturaDemo):
    """Apre la demo. Se non e' gia' aperta, o se si chiede da capo, riparte pulita."""
    stanza = stanza_aperta(campagne.ID_DEMO)
    if stanza is None:
        campagne.prepara_demo()
        return {"codice": locanda.apri(campagne.ID_DEMO).codice}
    if richiesta.da_capo:
        # Aspettiamo che il master finisca il turno in corso, poi azzeriamo tutto.
        async with stanza.turno_master:
            campagne.prepara_demo()
            stanza.ricarica()
            stanza.salva()
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    return {"codice": stanza.codice}


@app.post("/api/campagne")
def nuova_campagna(richiesta: NuovaCampagna):
    try:
        id_campagna = campagne.crea(richiesta.nome)
    except FileExistsError as errore:
        raise HTTPException(status_code=409, detail=str(errore))
    except ValueError as errore:
        raise HTTPException(status_code=400, detail=str(errore))
    return {"codice": locanda.apri(id_campagna).codice}


@app.post("/api/stanze")
def apri_stanza(richiesta: AperturaStanza):
    try:
        if not campagne.cartella(richiesta.campagna).exists():
            raise ValueError
    except ValueError:
        raise HTTPException(status_code=404, detail="Campagna non trovata")
    return {"codice": locanda.apri(richiesta.campagna).codice}


def trova_o_404(codice: str) -> Stanza:
    stanza = locanda.trova(codice)
    if stanza is None:
        raise HTTPException(status_code=404, detail="Stanza non trovata")
    return stanza


def indirizzo_telefono(richiesta: Request, stanza: Stanza) -> str:
    return rete.indirizzo_per_telefono(
        richiesta.url.hostname, richiesta.url.port, f"/telefono/{stanza.codice}")


@app.get("/api/stanze/{codice}")
def leggi_stanza(codice: str, richiesta: Request):
    stanza = trova_o_404(codice)
    return {
        "codice": stanza.codice,
        "campagna": stanza.nome_campagna,
        "indirizzo_telefono": indirizzo_telefono(richiesta, stanza),
        # Per la scelta dal telefono: nome, descrizione e se qualcuno lo sta gia' usando.
        "personaggi": {
            chiave: {"nome": p["nome"], "descrizione": p["descrizione"],
                     "occupato": chiave in stanza.telefoni.values()}
            for chiave, p in stanza.personaggi.items()
        },
        "master": master is not None,
    }


@app.get("/api/stanze/{codice}/costi")
def costi_stanza(codice: str):
    return trova_o_404(codice).costi


@app.get("/api/stanze/{codice}/qr")
def qr_stanza(codice: str, richiesta: Request):
    """Il codice QR che porta il telefono dritto alla stanza, come immagine SVG.

    Lo generiamo noi con la libreria segno, senza servizi esterni: la Locanda
    funziona anche senza internet, basta il Wi-Fi di casa.
    """
    qr = segno.make(indirizzo_telefono(richiesta, trova_o_404(codice)), error="m")
    immagine = io.BytesIO()
    qr.save(immagine, kind="svg", scale=10, border=2, dark="#000", light="#fff", omitsize=True, xmldecl=False)
    return Response(immagine.getvalue(), media_type="image/svg+xml")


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
    if personaggio is not None:
        stanza.telefoni[ws] = personaggio
        if stanza.siede(personaggio):
            # Un personaggio nuovo al tavolo: il master lo leggera' nello stato
            # al prossimo turno, e da li' in poi racconta anche per lui.
            stanza.salva()
    stanza.connessioni.add(ws)
    await ws.send_json({"tipo": "stato", "stato": stanza.stato()})

    try:
        while True:
            messaggio = await ws.receive_json()
            if personaggio is None:
                # La TV non manda azioni, ma puo' scegliere il tema della stanza.
                # E puo' chiudere la sessione.
                if messaggio.get("tipo") == "tema" and messaggio.get("tema") in TEMI:
                    stanza.tema = messaggio["tema"]
                    stanza.salva()
                    await stanza.trasmetti({"tipo": "tema", "tema": stanza.tema})
                elif messaggio.get("tipo") == "chiudi_sessione":
                    avvia_in_sottofondo(chiudi_sessione(stanza))
                continue
            voce = crea_voce(stanza.personaggi[personaggio]["nome"], messaggio)
            if voce is None:
                continue
            stanza.annota(voce)
            await stanza.trasmetti({"tipo": "voce", "voce": voce})
            stanza.novita.append(descrivi(voce))
            stanza.salva()
            if voce["tipo"] == "azione" and master is not None:
                avvia_in_sottofondo(turno_master(stanza))
    except WebSocketDisconnect:
        pass
    finally:
        stanza.connessioni.discard(ws)
        stanza.telefoni.pop(ws, None)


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


def descrivi(voce: dict) -> str:
    """Come raccontiamo al master quello che e' successo al tavolo."""
    if voce["tipo"] == "dado":
        r = voce["risultato"]
        return f"{voce['autore']} ha tirato un d{r['facce']} dal telefono: {r['totale']}."
    return f"{voce['autore']}: {voce['testo']}"


# Il master ---------------------------------------------------------------

def avvia_in_sottofondo(lavoro) -> None:
    """Fa partire un lavoro del master in sottofondo.

    Cosi' il canale di chi l'ha chiesto resta libero mentre Claude pensa.
    Teniamo un riferimento al task, altrimenti Python potrebbe cancellarlo.
    """
    task = asyncio.create_task(lavoro)
    turni_in_corso.add(task)
    task.add_done_callback(turni_in_corso.discard)


async def turno_master(stanza: Stanza) -> None:
    # Un turno alla volta per stanza. Se nel frattempo arrivano altre azioni,
    # il turno successivo le racconta tutte insieme.
    async with stanza.turno_master:
        if not stanza.novita:
            return
        novita, stanza.novita = stanza.novita, []
        await imposta_al_lavoro(stanza, True)
        try:
            testo = await master.turno(stanza, novita, stanza.trasmetti)
            voce = {"tipo": "master", "autore": "Master", "testo": testo}
        except Exception:
            log.exception("Il master non ha risposto")
            stanza.novita = novita + stanza.novita  # le riproviamo al prossimo turno
            voce = {
                "tipo": "sistema", "autore": "Locanda",
                "testo": "Il master non risponde. Controllate la connessione e riprovate.",
            }
        finally:
            await imposta_al_lavoro(stanza, False)
        stanza.annota(voce)
        stanza.salva()
        await stanza.trasmetti({"tipo": "voce", "voce": voce})


async def chiudi_sessione(stanza: Stanza) -> None:
    """Fine serata: il master scrive il riassunto e la sessione dopo riparte da li'.

    Il riassunto si aggiunge a riassunti.md della campagna; la conversazione
    con il master e il diario ripartono da zero, cosi' la sessione nuova costa
    meno e il master ricorda la storia grazie ai riassunti.
    """
    async with stanza.turno_master:
        await imposta_al_lavoro(stanza, True)
        try:
            testo = await master.riassunto(stanza) if master is not None else ""
        except Exception:
            log.exception("Il master non ha scritto il riassunto")
            await imposta_al_lavoro(stanza, False)
            voce = {"tipo": "sistema", "autore": "Locanda",
                    "testo": "Il master non riesce a scrivere il riassunto. La sessione resta aperta: riprovate."}
            stanza.annota(voce)
            await stanza.trasmetti({"tipo": "voce", "voce": voce})
            return
        campagne.aggiungi_riassunto(
            stanza.campagna, stanza.sessione, testo or "Sessione chiusa senza riassunto del master.")
        stanza.sessione += 1
        stanza.storia, stanza.novita, stanza.diario = [], [], []
        if testo:
            stanza.annota({"tipo": "master", "autore": "Master", "testo": testo})
        stanza.annota({"tipo": "sistema", "autore": "Locanda",
                       "testo": f"Sessione chiusa e salvata. Alla prossima: sessione {stanza.sessione}."})
        stanza.salva()
        await imposta_al_lavoro(stanza, False)
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
        # Gli schermi tornano alla pagina iniziale: la serata e' finita.
        await stanza.trasmetti({"tipo": "sessione_chiusa", "sessione": stanza.sessione})


async def imposta_al_lavoro(stanza: Stanza, attivo: bool) -> None:
    stanza.master_al_lavoro = attivo
    await stanza.trasmetti({"tipo": "master", "al_lavoro": attivo})
