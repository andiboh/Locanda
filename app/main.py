"""Il server della Locanda.

Avvio in locale:
    uvicorn app.main:app --host 0.0.0.0 --port 8000

Indirizzi:
    /                      pagina iniziale: continua o crea una campagna, oppure entra con un codice
    /tv/CODICE             la vista per la TV
    /telefono/CODICE       la vista per il telefono di un giocatore
    /ws/CODICE             il canale WebSocket in tempo reale della stanza
    /bottega               la Bottega dei Volti: apre e chiude le sessioni dei ritratti
    /bottega/CODICE        una sessione della bottega, per telefoni e tablet
    /gestione              tutte le porte in una pagina, da tenere sul telefono
    /personali             le botteghe personali: si creano e si seguono da qui
    /di/NOME               la bottega personale di qualcuno, con la sua parola segreta
    /pixel                 il laboratorio pixel: ritratti in pixel art, separato dal gioco
    /api/campagne          elenco delle campagne (GET) o nuova campagna (POST)
    /api/campagne/ID/fissa fissa o sgancia una campagna in cima all'elenco
    /api/demo              apre la demo, o la ricomincia da capo
    /api/stanze/CODICE/costi   token usati e costo stimato del master
    /api/stanze/CODICE/qr      il codice QR per entrare dal telefono (immagine SVG)
    /api/stanze/CODICE/voce    un pezzo del racconto letto dalla voce a consumo (MP3)

Il master si accende da solo se nel file .env c'e' ANTHROPIC_API_KEY.
La voce a consumo compare tra le scelte se c'e' GOOGLE_TTS_API_KEY.
"""

import asyncio
import base64
import binascii
import hmac
import io
import logging
from pathlib import Path
from types import SimpleNamespace

from dotenv import load_dotenv

# Legge il file .env prima di tutto il resto, cosi' la chiave API e le
# impostazioni del master sono gia' disponibili quando servono.
load_dotenv()

import segno
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import accesso, battle_maps, bots, gemini_voice, campagne, creazione, dadi, events, face_people, face_shop, growth, innkeeper, listening, mappa, personal_routes, personal_shop, pixel_lab, portraits, preparazione, prologue, rete, seasons, su_misura, travellers, voce
from app import cues as stage, evening_comic, moments, scenes, shots
from app import teams as squadre
from app.master import DIFFICOLTA, MODALITA, MODELLI, TIPI_NEMICO, apertura, crea_master, esegui_strumento, separa_turno
from app.stanze import STORY_STYLES, STORY_VIEWS, TEMI, Locanda, Stanza, TiroAnnullato, costi_vuoti, voci_disponibili

CARTELLA_STATIC = Path(__file__).resolve().parent / "static"
LUNGHEZZA_MAX_AZIONE = 500
MAX_GIOCATORI = 5
# Come si tirano i dadi: li tira la Locanda, oppure dadi veri sul tavolo.
DADI = {"virtuali": "dadi virtuali", "fisici": "dadi veri"}

app = FastAPI(title="La Locanda dei Viandanti")
app.mount("/static", StaticFiles(directory=CARTELLA_STATIC), name="static")


@app.middleware("http")
async def senza_copie_vecchie(richiesta, chiama):
    """Il browser deve sempre chiedere al server se una pagina e' cambiata.

    Senza questa intestazione alcuni browser del telefono riusano per giorni la
    copia salvata di una pagina, e dopo un aggiornamento mostrano il codice vecchio.
    Con "no-cache" la copia si puo' tenere, ma va ricontrollata ogni volta: se il
    file non e' cambiato il server risponde in un attimo con "304, non modificato".
    """
    risposta = await chiama(richiesta)
    risposta.headers.setdefault("Cache-Control", "no-cache")
    return risposta
@app.middleware("http")
async def controlla_accesso(richiesta: Request, chiama):
    """Con la parola d'ordine attiva, ogni richiesta deve avere il gettone.

    Il gettone arriva nel cookie, oppure nell'indirizzo (?chiave=...) quando si
    entra dal codice QR: in quel caso lo trasformiamo subito in cookie.
    """
    percorso = richiesta.url.path
    if not accesso.attivo() or accesso.libero(percorso):
        return await chiama(richiesta)
    dal_qr = richiesta.query_params.get("chiave")
    if accesso.gettone_valido(richiesta.cookies.get(accesso.NOME_COOKIE)):
        return await chiama(richiesta)
    if dal_qr and accesso.gettone_valido(dal_qr):
        risposta = await chiama(richiesta)
        imposta_cookie(risposta, richiesta)
        return risposta
    if percorso.startswith("/api/"):
        return JSONResponse({"detail": "Serve la parola d'ordine"}, status_code=401)
    return RedirectResponse(f"/accesso?dopo={percorso}", status_code=303)


# Added last, so it is the first to see a request: before the password too.
app.add_middleware(personal_routes.OwnAddress)


def imposta_cookie(risposta: Response, richiesta: Request) -> None:
    risposta.set_cookie(
        accesso.NOME_COOKIE, accesso.gettone(),
        max_age=365 * 24 * 3600,        # un anno: non si riscrive a ogni serata
        httponly=True,                  # il JavaScript della pagina non lo puo' leggere
        samesite="lax",                 # non parte da siti di altri
        secure=richiesta.url.scheme == "https",
    )


locanda = Locanda()
master = crea_master()
turni_in_corso: set[asyncio.Task] = set()
log = logging.getLogger("locanda")
try:
    face_shop.recover()
except (OSError, ValueError, LookupError):
    # A damaged file of the shop must never stop the Locanda from starting.
    log.exception("Bottega: una sessione salvata non si legge")
try:
    personal_shop.recover()
except Exception:
    log.exception("Bottega personale: un archivio salvato non si legge")


# Pagine HTML ---------------------------------------------------------------

@app.get("/")
def pagina_iniziale():
    return FileResponse(CARTELLA_STATIC / "home.html")


@app.get("/accesso")
def pagina_accesso():
    return FileResponse(CARTELLA_STATIC / "accesso.html")


class Accesso(BaseModel):
    parola: str


@app.post("/api/accesso")
async def entra(richiesta_accesso: Accesso, richiesta: Request):
    if not accesso.attivo():
        return {"ok": True}
    if not accesso.parola_giusta(richiesta_accesso.parola):
        # Un secondo di attesa a ogni errore: provare migliaia di parole a caso
        # diventa lentissimo.
        await asyncio.sleep(1)
        raise HTTPException(401, "Parola d'ordine sbagliata")
    risposta = JSONResponse({"ok": True})
    imposta_cookie(risposta, richiesta)
    return risposta


@app.get("/tv/{codice}")
def pagina_tv(codice: str):
    return FileResponse(CARTELLA_STATIC / "tv.html")


@app.get("/telefono/{codice}")
def pagina_telefono(codice: str):
    return FileResponse(CARTELLA_STATIC / "telefono.html")


@app.get("/master/{codice}")
def pagina_master(codice: str):
    return FileResponse(CARTELLA_STATIC / "master.html")


@app.get("/fumetto/{id_campagna}/{sessione}")
def comic_page(id_campagna: str, sessione: int):
    """The comic of an evening (app/evening_comic.py): a page to keep and share."""
    return FileResponse(CARTELLA_STATIC / "fumetto.html")


@app.get("/evento/{event_id}")
def event_page(event_id: str):
    """The home page of a special event (see app/events.py), opened by its launcher."""
    return FileResponse(CARTELLA_STATIC / "evento.html")


@app.get("/pixel")
def pixel_page():
    """The pixel laboratory (see app/pixel_lab.py): a tool apart from the game."""
    return FileResponse(CARTELLA_STATIC / "pixel.html")


@app.get("/bottega")
def face_shop_host_page():
    """The Bottega dei Volti (see app/face_shop.py), for whoever runs the evening."""
    return FileResponse(CARTELLA_STATIC / "bottega.html")


@app.get("/bottega/{code}")
def face_shop_page(code: str):
    """One session of the shop, for the guests: its code is the only key."""
    return FileResponse(CARTELLA_STATIC / "bottega-ritratto.html", headers={"Referrer-Policy": "no-referrer"})


# API -----------------------------------------------------------------------

class FileCaricato(BaseModel):
    nome: str = ""
    tipo: str
    dati: str  # il contenuto in base64


class NuovaCampagna(BaseModel):
    nome: str
    # With AI or without, as chosen at the door of the Locanda (see set_ai in app/stanze.py).
    ai: bool = True
    ambientazione: str = campagne.AMBIENTAZIONE_PREDEFINITA
    master: str = "pieno"
    difficolta: str = "media"
    # "nuovi": ogni giocatore crea il suo dal telefono; "pronti": quelli dell'ambientazione.
    personaggi: str = "pronti"
    # Per l'ambientazione "su_misura": gli spunti dei giocatori.
    spunti: str = ""
    # Per l'ambientazione "importata": il testo incollato e/o un PDF in base64.
    testo: str = ""
    pdf: str = ""
    note: str = ""
    # Per l'ambientazione "in_corso": cosa e' successo finora e le schede (PDF o foto).
    finora: str = ""
    schede: list["FileCaricato"] = []
    # Le mappe del gruppo per i combattimenti (immagini). Vuoto: le genera il programma.
    mappe: list["FileCaricato"] = []


class NuovoPersonaggio(BaseModel):
    nome: str
    giocatore: str = ""
    specie: str
    classe: str
    origine: str
    storia: str = ""
    # Per rifare una scheda appena creata, invece di aggiungerne un'altra.
    sostituisci: str | None = None


class AperturaStanza(BaseModel):
    campagna: str
    ai: bool = True


class Fissaggio(BaseModel):
    fissata: bool


class AperturaDemo(BaseModel):
    da_capo: bool = False
    ai: bool = True
    master: str | None = None
    difficolta: str | None = None


def claude_for(stanza: Stanza):
    """Claude for the paid work of this room (writing, preparing, proposing), or None.

    None when the key is missing, and when the room plays without AI: that
    choice, made at the door of the Locanda, switches off every paid call.
    """
    return master if master is not None and stanza.ai else None


def master_di(stanza: Stanza):
    """Il master Claude di questa stanza, o None se racconta un essere umano.

    None anche quando manca la chiave API, o si gioca senza AI: allora l'unica
    scelta e' il master umano.
    """
    return claude_for(stanza) if stanza.master != "umano" else None


def scegli_master(stanza: Stanza, scelta: str | None) -> None:
    if not stanza.ai:
        stanza.master = "umano"  # without AI the master is always a person
        return
    if scelta in MODALITA and (scelta == "umano" or master is not None):
        stanza.master = scelta
    elif master is None:
        stanza.master = "umano"


def scegli_difficolta(stanza: Stanza, scelta: str | None) -> None:
    if scelta in DIFFICOLTA:
        stanza.difficolta = scelta


def stanza_aperta(id_campagna: str) -> Stanza | None:
    return next((s for s in locanda.stanze.values() if s.campagna == id_campagna), None)


def saved_demo() -> dict:
    """The demo's save on disk, if a game was started in it; else {}.

    After a restart no room is open, but the demo played tonight is still on
    disk: it must be resumed, not wiped (bug of 7/12).
    """
    try:
        save = campagne.leggi_salvataggio(campagne.ID_DEMO)
    except (OSError, ValueError):
        return {}
    return save if save.get("iniziata") else {}


@app.get("/api/campagne")
def elenco_campagne():
    demo = stanza_aperta(campagne.ID_DEMO)
    saved = saved_demo() if demo is None else {}
    return {
        # Le scelte del master per la pagina iniziale. Senza chiave API resta solo quello umano.
        "modalita_master": MODALITA,
        "master_disponibile": master is not None,
        "difficolta": DIFFICOLTA,
        "ambientazioni": campagne.elenca_ambientazioni(),
        "ambientazioni_scritte": AMBIENTAZIONI_SCRITTE,
        "demo": {
            "nome": campagne.NOME_DEMO,
            "in_corso": demo is not None or bool(saved),
            "conclusa": demo.conclusa if demo is not None else bool(saved.get("conclusa")),
        },
        "campagne": campagne.elenca(),
        # The season of today, if any: the home page dresses up by itself.
        "stagione": seasons.for_home(),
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
    """Apre la demo. Se si chiede da capo, o se non c'e' una partita da riprendere, riparte pulita."""
    stanza = stanza_aperta(campagne.ID_DEMO)
    if stanza is None and saved_demo() and not richiesta.da_capo:
        # A demo left half way (the server was restarted): it goes on from its save.
        stanza = locanda.apri(campagne.ID_DEMO)
        if stanza.ai != richiesta.ai:
            stanza.set_ai(richiesta.ai)
            stanza.salva()
        return {"codice": stanza.codice}
    if stanza is None:
        campagne.prepara_demo()
        stanza = locanda.apri(campagne.ID_DEMO)
        stanza.set_ai(richiesta.ai)
        scegli_master(stanza, richiesta.master)
        scegli_difficolta(stanza, richiesta.difficolta)
        stanza.salva()
        return {"codice": stanza.codice}
    if richiesta.da_capo:
        # Interrompiamo un eventuale tiro in attesa, aspettiamo che il master
        # finisca il turno in corso, poi azzeriamo tutto.
        stanza.annulla_tiro()
        async with stanza.turno_master:
            campagne.prepara_demo()
            scelta = richiesta.master or stanza.master
            difficolta = richiesta.difficolta or stanza.difficolta
            stanza.ricarica()
            stanza.set_ai(richiesta.ai)
            scegli_master(stanza, scelta)
            scegli_difficolta(stanza, difficolta)
            stanza.salva()
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    elif stanza.ai != richiesta.ai:
        # The demo is open and now it is played the other way: the screens change at once.
        stanza.set_ai(richiesta.ai)
        stanza.salva()
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    return {"codice": stanza.codice}


# Le due ambientazioni speciali: non stanno nel catalogo, le scrive il master.
AMBIENTAZIONI_SCRITTE = {
    "su_misura": "Date qualche spunto e il master scrive un'avventura tutta vostra.",
    "importata": "Incollate o caricate un'avventura trovata: il master la adatta alla Locanda.",
    "in_corso": "Portate una campagna che state già giocando: appunti, cosa è successo e le vostre schede.",
}


@app.post("/api/campagne")
async def nuova_campagna(richiesta: NuovaCampagna):
    pronti = richiesta.personaggi != "nuovi"
    costi = costi_vuoti()
    if not richiesta.ai and richiesta.ambientazione in AMBIENTAZIONI_SCRITTE:
        raise HTTPException(400, "Senza AI si gioca con le ambientazioni pronte: queste avventure le scrive Claude.")
    try:
        if richiesta.ambientazione in AMBIENTAZIONI_SCRITTE:
            id_campagna = await campagna_scritta(richiesta, pronti, costi)
        else:
            id_campagna = campagne.crea(richiesta.nome, richiesta.ambientazione, personaggi_pronti=pronti)
    except FileExistsError as errore:
        raise HTTPException(status_code=409, detail=str(errore))
    except ValueError as errore:
        raise HTTPException(status_code=400, detail=str(errore))
    stanza = locanda.apri(id_campagna)
    stanza.set_ai(richiesta.ai)
    # Quello che e' costato scrivere l'avventura va nel conto della prima serata.
    stanza.costi = {k: stanza.costi.get(k, 0) + costi.get(k, 0) for k in stanza.costi}
    scegli_master(stanza, richiesta.master)
    scegli_difficolta(stanza, richiesta.difficolta)
    # Chi ha caricato le sue mappe le usa nei combattimenti, in ordine.
    stanza.mappe_proprie = bool(campagne.mappe_caricate(id_campagna))
    stanza.salva()
    return {"codice": stanza.codice}


@app.get("/api/stanze/{codice}/mappe/{nome}")
def immagine_mappa(codice: str, nome: str):
    """Un'immagine di mappa caricata dal gruppo. Solo i nomi che conosciamo: niente percorsi."""
    stanza = locanda.trova(codice)
    if stanza is None or nome not in campagne.mappe_caricate(stanza.campagna):
        raise HTTPException(status_code=404, detail="Mappa non trovata")
    return FileResponse(campagne.cartella(stanza.campagna) / "mappe" / nome)


@app.get("/api/mappe-dipinte/{nome}")
def painted_map(nome: str):
    """A battle map painted by Gemini (app/battle_maps.py). Only names of the library index."""
    path = battle_maps.file_path(nome)
    if path is None:
        raise HTTPException(status_code=404, detail="Mappa non trovata")
    return FileResponse(path)


class PortraitRequest(BaseModel):
    nome: str
    descrizione: str = ""
    foto: FileCaricato | None = None  # an image, optional
    # "genera": Google draws it; "carica": the image is used as it is, free.
    modo: str = "genera"
    # With "genera" and an image: "volto" (resemble this photo) or "disegno" (redraw this drawing).
    riferimento: str = portraits.REFERENCE_FACE


def room_or_404(codice: str) -> Stanza:
    stanza = locanda.trova(codice)
    if stanza is None:
        raise HTTPException(status_code=404, detail="Stanza non trovata")
    return stanza


def portrait_key_or_404(key: str) -> str:
    """Only keys that are already safe names: no paths from outside."""
    try:
        if portraits.key_for(key) == key:
            return key
    except portraits.PortraitError:
        pass
    raise HTTPException(status_code=404, detail="Ritratto non trovato")


def image_given(file: FileCaricato | None) -> bytes | None:
    """The bytes of an image sent by a page, checked, or None if there is none."""
    if file is None:
        return None
    if file.tipo not in portraits.EXTENSIONS:
        raise HTTPException(status_code=400, detail="L'immagine deve essere PNG, JPEG o WebP.")
    try:
        image = base64.b64decode(file.dati.split(",")[-1], validate=True)
    except ValueError:
        raise HTTPException(status_code=400, detail="L'immagine non si legge.")
    if len(image) > portraits.MAX_PHOTO_BYTES:
        raise HTTPException(status_code=400, detail="L'immagine è troppo grande: al massimo sei megabyte.")
    return image


@app.post("/api/stanze/{codice}/ritratti")
async def make_portrait(codice: str, richiesta: PortraitRequest):
    """Makes a draft portrait: drawn by Google (a few cents) or the image given, as it is.

    The draft is shown big on the TV; it becomes the portrait only with "tieni".
    """
    stanza = room_or_404(codice)
    if not stanza.ai and richiesta.modo != "carica":
        raise HTTPException(409, "Partita senza AI: usate un'immagine vostra, oppure il volto disegnato dalla Locanda.")
    name = richiesta.nome.strip()[:60]
    photo = image_given(richiesta.foto)
    try:
        if richiesta.modo == "carica":
            if photo is None:
                raise portraits.PortraitError("Scegliete l'immagine da usare.")
            key = portraits.key_for(name)
            version = portraits.save(stanza.campagna, key, photo, richiesta.foto.tipo, draft=True)
            costo = 0.0
        else:
            reference = richiesta.riferimento if richiesta.riferimento in (
                portraits.REFERENCE_FACE, portraits.REFERENCE_DRAWING) else portraits.REFERENCE_FACE
            key, version = await portraits.generate(stanza.campagna, name, richiesta.descrizione.strip()[:portraits.DESCRIPTION_LIMIT], photo,
                                           richiesta.foto.tipo if richiesta.foto else "image/jpeg", reference)
            costo = portraits.price()
    except portraits.PortraitError as error:
        raise HTTPException(status_code=502 if richiesta.modo != "carica" else 400, detail=str(error))
    if costo:
        # The portraits have their own line in the bill: "dollari" is only the master.
        stanza.costi["dollari_ritratti"] = round(stanza.costi.get("dollari_ritratti", 0.0) + costo, 4)
        stanza.costi["ritratti"] = stanza.costi.get("ritratti", 0) + 1
        stanza.salva()
    return {"bozza": key, "versione": version, "costo": costo}


@app.get("/api/stanze/{codice}/ritratti/bozze/{key}")
def portrait_versions(codice: str, key: str):
    """Every image made for this name, newest first: none is ever lost."""
    stanza = room_or_404(codice)
    return {"versioni": portraits.history(stanza.campagna, portrait_key_or_404(key))}


@app.get("/api/stanze/{codice}/ritratti/bozze/{key}/{version}")
def portrait_version(codice: str, key: str, version: str):
    stanza = room_or_404(codice)
    found = portraits.version_file(stanza.campagna, portrait_key_or_404(key), version)
    if found is None:
        raise HTTPException(status_code=404, detail="Versione non trovata")
    # A version never changes: the browser can keep it.
    return FileResponse(found, headers={"Cache-Control": "max-age=86400"})


@app.delete("/api/stanze/{codice}/ritratti/bozze/{key}/{version}")
def discard_portrait(codice: str, key: str, version: str):
    stanza = room_or_404(codice)
    portraits.discard(stanza.campagna, portrait_key_or_404(key), version)
    return {"scartata": version}


class KeepRequest(BaseModel):
    versione: str | None = None  # which version; the newest if missing


@app.post("/api/stanze/{codice}/ritratti/{key}/tieni")
async def keep_portrait(codice: str, key: str, richiesta: KeepRequest | None = None):
    """A version becomes the portrait, and every screen shows it at once."""
    stanza = room_or_404(codice)
    try:
        kept = portraits.keep(stanza.campagna, portrait_key_or_404(key), richiesta.versione if richiesta else None)
    except portraits.PortraitError as error:
        raise HTTPException(status_code=404, detail=str(error))
    await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    return {"ritratto": key, "versione": kept}


# The pixel laboratory (see app/pixel_lab.py) --------------------------------

class PixelRequest(BaseModel):
    nome: str
    descrizione: str = ""
    espressione: str = pixel_lab.NEUTRAL
    varianti: int = 3


@app.get("/api/pixel")
def pixel_status():
    return {"possibile": portraits.api_key() is not None, "prezzo": portraits.price(),
            "misura": pixel_lab.DEFAULT_SIZE, "misure": pixel_lab.SIZES,
            "espressioni": list(pixel_lab.EXPRESSIONS), "personaggi": pixel_lab.characters()}


@app.post("/api/pixel")
async def pixel_generate(richiesta: PixelRequest):
    try:
        key, made, errors = await pixel_lab.generate(richiesta.nome.strip()[:60], richiesta.descrizione,
                                                     richiesta.espressione, richiesta.varianti)
    except portraits.PortraitError as error:
        raise HTTPException(502, str(error))
    return {"chiave": key, "versioni": made, "errori": errors, "costo": round(len(made) * portraits.price(), 4)}


@app.get("/api/pixel/{key}/{version}/originale")
def pixel_original(key: str, version: str):
    found = pixel_lab.original(key, version)
    if found is None:
        raise HTTPException(404, "Versione non trovata")
    return FileResponse(found, headers={"Cache-Control": "max-age=86400"})


@app.get("/api/pixel/{key}/{version}/sprite")
def pixel_sprite(key: str, version: str, misura: int = pixel_lab.DEFAULT_SIZE):
    """The small transparent PNG, made again from the large original at the size asked."""
    try:
        name, image = pixel_lab.sprite_file(key, version, misura)
    except portraits.PortraitError as error:
        raise HTTPException(422, str(error))
    return Response(image, media_type="image/png", headers={"Content-Disposition": f'inline; filename="{name}"'})


@app.post("/api/pixel/{key}/{version}/base")
def pixel_choose_base(key: str, version: str):
    try:
        pixel_lab.choose_base(key, version)
    except portraits.PortraitError as error:
        raise HTTPException(422, str(error))
    return {"base": version}


# The Bottega dei Volti (see app/face_shop.py) ---------------------------------
#
# /api/botteghe is for the host, behind the password; /api/bottega/CODE is for the
# guests, who only need the code. All of them are "async def" on purpose: they run
# one at a time in the event loop, so they never write a session together.

class NewFaceShop(BaseModel):
    name: str = ""
    limit: float = face_shop.DEFAULT_LIMIT


class FaceShopState(BaseModel):
    open: bool


class FaceAnswers(BaseModel):
    role: str = ""
    mood: str = ""
    detail: str = ""


class FaceRequest(BaseModel):
    name: str = ""
    source: str = "zero"
    image: FileCaricato | None = None
    answers: FaceAnswers = FaceAnswers()
    replaces: str = ""  # the portrait being made again: it goes to the drafts


class FaceDraft(BaseModel):
    draft: bool


class FacePerson(BaseModel):
    """Who uses the device now: a name to say, or the id of somebody already known there."""
    name: str = ""
    id: str = ""


class NewName(BaseModel):
    name: str


FACE_COOKIE = "bottega_dispositivo"


def face_person(request: Request) -> dict:
    """The person on this device: without a name there is no wall to put a portrait on."""
    person = face_people.current(request.cookies.get(FACE_COOKIE))
    if person is None:
        raise HTTPException(409, "Prima diteci come vi chiamate.")
    return person


def face_shop_or_404(code: str) -> dict:
    try:
        return face_shop.read(code)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error


def claude_for_shop(code: str):
    """Claude's small jobs for the shop, with the economic model, on the bill of the session."""
    if master is None:
        return None

    async def ask(instructions: str, request: str, schema: dict) -> dict:
        bill = SimpleNamespace(costi=costi_vuoti(), codice="bottega")
        try:
            return await master.risposta_json(bill, MODELLI["economico"], instructions, request, schema,
                                              max_tokens=4000, effort="low")
        finally:
            face_shop.add_cost(code, bill.costi["dollari"])
    return ask


@app.get("/api/botteghe")
async def face_shops():
    return {"theme": seasons.default_theme(),
            "possible": portraits.api_key() is not None, "claude": master is not None,
            "default_limit": face_shop.DEFAULT_LIMIT, "max_limit": face_shop.MAX_LIMIT,
            "sessions": [face_shop.for_host(s) for s in face_shop.sessions()]}


@app.post("/api/botteghe")
async def new_face_shop(request: NewFaceShop):
    return face_shop.for_host(face_shop.create(request.name, request.limit))


@app.post("/api/botteghe/{code}")
async def open_or_close_face_shop(code: str, request: FaceShopState):
    face_shop_or_404(code)
    return face_shop.for_host(face_shop.set_open(code, request.open))


@app.get("/api/botteghe/{code}/qr")
async def face_shop_qr(code: str, request: Request):
    """The QR of one session. Unlike the one of the TV, it has no key of the Locanda in it."""
    face_shop_or_404(code)
    return immagine_qr(rete.indirizzo_per_telefono(request.url.hostname, request.url.port,
                                                   f"/bottega/{code}", request.url.scheme))


@app.get("/api/botteghe/{code}/ritratti")
async def whole_face_wall(code: str):
    return {"portraits": face_shop.whole_wall(face_shop_or_404(code))}


@app.get("/api/botteghe/{code}/ritratti/{portrait}")
async def face_image_for_host(code: str, portrait: str):
    face_shop_or_404(code)
    return face_file(code, portrait)


@app.delete("/api/botteghe/{code}/{portrait}")
async def remove_face(code: str, portrait: str):
    try:
        face_shop.remove(code, portrait)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    return {"removed": portrait}


@app.get("/api/bottega/{code}")
async def face_shop_status(code: str, request: Request):
    session = face_shop_or_404(code)
    device = request.cookies.get(FACE_COOKIE)
    person = face_people.current(device)
    return {"theme": seasons.default_theme(), "person": person, "people": face_people.on_device(device),
            **face_shop.for_guests(session, person and person["id"])}


@app.post("/api/bottega/{code}/persona")
async def who_is_here(code: str, person: FacePerson, request: Request, response: Response):
    """Somebody says their name, or takes the device back. The device is known by its cookie."""
    face_shop_or_404(code)
    device = request.cookies.get(FACE_COOKIE)
    try:
        if person.id:
            face_people.choose(device, person.id)
        else:
            device = face_people.enter(device, person.name)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    # Set by the server and not by the page: Safari forgets after a week what a page
    # writes by itself. Renewed at every choice; 400 days is the most a browser allows.
    response.set_cookie(FACE_COOKIE, device, max_age=400 * 24 * 3600, path="/api/bottega/", httponly=True,
                        samesite="lax", secure=request.url.scheme == "https")
    return face_people.current(device)


@app.post("/api/bottega/{code}/persona/nome")
async def rename_face_person(code: str, new: NewName, request: Request):
    face_shop_or_404(code)
    person = face_person(request)
    try:
        old = face_people.rename(person["id"], new.name)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    face_shop.rename_person(person["id"], old, face_people.clean(new.name))
    return face_person(request)


@app.get("/api/bottega/{code}/domanda")
async def first_face_question(code: str):
    face_shop_or_404(code)
    return face_shop.first_question()


@app.post("/api/bottega/{code}/domande")
async def next_face_questions(code: str, answers: FaceAnswers):
    session = face_shop_or_404(code)
    # Claude costs too, if little: closed or out of money, only the ready-made ideas.
    ask = claude_for_shop(code) if session["open"] and face_shop.portraits_left(session) else None
    return {"questions": await face_shop.next_questions(answers.role.strip()[:120], ask)}


@app.post("/api/bottega/{code}/ritratti")
async def ask_for_face(code: str, request: FaceRequest, http: Request):
    """Starts a portrait and answers at once: the phone then looks at the wall until it is ready.

    Drawing takes up to a minute: a request open that long would be lost whenever a
    phone goes dark, while the wall is still there when it wakes up."""
    face_shop_or_404(code)
    person = face_person(http)
    if request.source not in face_shop.SOURCES:
        raise HTTPException(422, "Partenza sconosciuta.")
    image = image_given(request.image) if request.source != "zero" else None
    if request.source != "zero" and image is None:
        raise HTTPException(422, "Manca l'immagine da cui partire.")
    name = face_people.clean(request.name) or person["name"]
    try:
        key = face_shop.start(code, name, request.source, person["id"], request.replaces)
    except portraits.PortraitError as error:
        raise HTTPException(409, str(error)) from error
    answers = {k: " ".join(v.split())[:120] for k, v in request.answers.model_dump().items()}
    avvia_in_sottofondo(face_shop.draw(code, key, name, request.source, answers, image,
                                       request.image.tipo if image else "", claude_for_shop(code)))
    return {"id": key}


@app.get("/api/bottega/{code}/ritratti/{portrait}")
async def face_image(code: str, portrait: str, request: Request):
    """A portrait, for its owner only."""
    face_shop_or_404(code)
    person = face_people.current(request.cookies.get(FACE_COOKIE))
    try:
        return face_file(face_shop.find(code, portrait, person and person["id"]), portrait)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error


@app.post("/api/bottega/{code}/ritratti/{portrait}/nome")
async def rename_face(code: str, portrait: str, new: NewName, request: Request):
    face_shop_or_404(code)
    name = face_people.clean(new.name)
    if not name:
        raise HTTPException(422, "Scrivete un nome.")
    try:
        face_shop.change(code, portrait, face_person(request)["id"], name=name)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    return {"name": name}


@app.post("/api/bottega/{code}/ritratti/{portrait}/bozza")
async def draft_face(code: str, portrait: str, where: FaceDraft, request: Request):
    """Out of the gallery and into the drafts, or back."""
    face_shop_or_404(code)
    try:
        face_shop.change(code, portrait, face_person(request)["id"], draft=where.draft)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    return {"draft": where.draft}


@app.post("/api/bottega/{code}/ritratti/{portrait}/mio")
async def claim_face(code: str, portrait: str, request: Request):
    face_shop_or_404(code)
    try:
        face_shop.claim(code, portrait, face_person(request)["id"])
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    return {"claimed": portrait}


def face_file(code: str, portrait: str) -> FileResponse:
    found = face_shop.image_file(code, portrait)
    if found is None:
        raise HTTPException(404, "Ritratto non trovato")
    # A portrait never changes: the browser can keep it.
    return FileResponse(found, headers={"Cache-Control": "private, max-age=86400"})


# The personal shops (see app/personal_shop.py). The lambdas look the names up when a
# request arrives: "master" can change, and the functions are defined further down.
app.include_router(personal_routes.build(
    claude=lambda: master, background=lambda work: avvia_in_sottofondo(work), read_image=image_given,
    empty_bill=costi_vuoti, economic_model=MODELLI["economico"]))


@app.get("/api/stanze/{codice}/momenti/{nome}")
def moment_image(codice: str, nome: str):
    """The image of a key moment (app/moments.py). Only names we know: no paths from outside."""
    stanza = locanda.trova(codice)
    found = moments.paths(stanza.campagna) if stanza else {}
    if nome not in found:
        raise HTTPException(status_code=404, detail="Momento non trovato")
    return FileResponse(found[nome], headers={"Cache-Control": "max-age=3600"})


@app.get("/api/stanze/{codice}/inquadrature/{nome}")
def shot_image(codice: str, nome: str):
    """The picture of a shot (app/shots.py). Only names we know: no paths from outside."""
    stanza = locanda.trova(codice)
    found = shots.paths(stanza.campagna) if stanza else {}
    if nome not in found:
        raise HTTPException(status_code=404, detail="Inquadratura non trovata")
    return FileResponse(found[nome], headers={"Cache-Control": "max-age=3600"})


# The comic of the evening and its pictures, by campaign: the page lives after
# the room is closed, so it cannot ask a room for anything.

def campaign_or_404(id_campagna: str) -> str:
    try:
        campagne.cartella(id_campagna)
    except ValueError:
        raise HTTPException(status_code=404, detail="Campagna non trovata")
    return id_campagna


@app.get("/api/campagne/{id_campagna}/fumetti")
def comic_list(id_campagna: str):
    return {"sessioni": evening_comic.sessions(campaign_or_404(id_campagna))}


@app.get("/api/campagne/{id_campagna}/fumetti/{sessione}")
def comic_data(id_campagna: str, sessione: int):
    page = evening_comic.load(campaign_or_404(id_campagna), sessione)
    if page is None:
        raise HTTPException(status_code=404, detail="Fumetto non trovato")
    return page


@app.get("/api/campagne/{id_campagna}/fumetti/{sessione}/qr")
def comic_qr(id_campagna: str, sessione: int, richiesta: Request):
    """A QR on the TV: the phones open the comic, with the key if the Locanda has a password."""
    path = f"/fumetto/{campaign_or_404(id_campagna)}/{sessione}"
    if accesso.attivo():
        path += f"?chiave={accesso.gettone()}"
    return immagine_qr(rete.indirizzo_per_telefono(
        richiesta.url.hostname, richiesta.url.port, path, richiesta.url.scheme))


@app.get("/api/campagne/{id_campagna}/immagini/scena")
def comic_scene_image(id_campagna: str, source: str, file: str):
    if source == "inquadratura":
        # A shot of the story (app/shots.py): looked up by name, never by path.
        path = shots.paths(campaign_or_404(id_campagna)).get(file)
    else:
        path = scenes.file_of(campaign_or_404(id_campagna), {"source": source, "file": file})
    if path is None:
        raise HTTPException(status_code=404, detail="Immagine non trovata")
    return FileResponse(path, headers={"Cache-Control": "max-age=86400"})


@app.get("/api/campagne/{id_campagna}/immagini/momento/{nome}")
def comic_moment_image(id_campagna: str, nome: str):
    found = moments.paths(campaign_or_404(id_campagna))
    if nome not in found:
        raise HTTPException(status_code=404, detail="Momento non trovato")
    return FileResponse(found[nome], headers={"Cache-Control": "max-age=3600"})


@app.get("/api/campagne/{id_campagna}/immagini/ritratto/{nome}")
def comic_portrait_image(id_campagna: str, nome: str):
    found = portraits.paths(campaign_or_404(id_campagna))
    if nome not in found:
        raise HTTPException(status_code=404, detail="Ritratto non trovato")
    return FileResponse(found[nome], headers={"Cache-Control": "max-age=3600"})


@app.get("/api/stanze/{codice}/scena")
def scene_image(codice: str):
    """The picture of the place shown now (app/scenes.py): the address carries the
    file name as version, so a new picture is never hidden by the browser cache."""
    stanza = locanda.trova(codice)
    path = scenes.file_of(stanza.campagna, stanza.scene_image) if stanza else None
    if path is None:
        raise HTTPException(status_code=404, detail="Nessuna immagine per questa scena")
    return FileResponse(path, headers={"Cache-Control": "max-age=86400"})


@app.get("/api/stanze/{codice}/ritratti/{nome}")
def portrait_image(codice: str, nome: str):
    """A portrait of the campaign. Only names we know: no paths from outside."""
    stanza = locanda.trova(codice)
    found = portraits.paths(stanza.campagna) if stanza else {}
    if nome not in found:
        raise HTTPException(status_code=404, detail="Ritratto non trovato")
    # Portraits never change during the evening: the browser can keep them.
    return FileResponse(found[nome],
                        headers={"Cache-Control": "max-age=3600"})


async def campagna_scritta(richiesta: NuovaCampagna, pronti: bool, costi: dict) -> str:
    """Il master scrive il campagna.md: dagli spunti, da un'avventura importata, o
    dal materiale di una campagna gia' in corso.

    Controlliamo il nome prima di chiamare il master, cosi' non si paga una
    scrittura che poi non si puo' salvare. Il modello e' quello del master
    scelto, ma con il master umano usiamo quello pieno: e' una spesa sola e
    l'avventura serve anche a chi racconta.
    """
    if master is None:
        raise ValueError("Per scrivere un'avventura serve il master Claude: manca la chiave API")
    campagne.controlla_nome_nuovo(richiesta.nome)
    personaggi = "pronti" if pronti else "nuovi"
    schema, schede_lavoro = su_misura.SCHEMA_CAMPAGNA, None
    if richiesta.ambientazione == "su_misura":
        contenuto = su_misura.contenuto_su_misura(richiesta.spunti)
    elif richiesta.ambientazione == "in_corso":
        contenuto = su_misura.contenuto_in_corso(richiesta.testo, richiesta.pdf, richiesta.finora, richiesta.note)
        schema, personaggi = su_misura.SCHEMA_CAMPAGNA_IN_CORSO, "propri"
        if richiesta.schede:
            schede_lavoro = su_misura.contenuto_schede([s.model_dump() for s in richiesta.schede])
    else:
        contenuto = su_misura.contenuto_importato(richiesta.testo, richiesta.pdf, richiesta.note)
    fonti = file_originali(richiesta)
    modello = MODELLI["economico"] if richiesta.master == "economico" else MODELLI["pieno"]
    conto = SimpleNamespace(costi=costi, codice="nuova campagna")
    lavori = [master.risposta_json(conto, modello, su_misura.istruzioni(personaggi), contenuto,
                                   schema, max_tokens=32000)]
    if schede_lavoro:
        # Le schede si trascrivono nello stesso momento della storia: due chiamate
        # in parallelo, e si aspetta la piu' lenta invece della somma delle due.
        lavori.append(master.risposta_json(conto, modello, creazione.ISTRUZIONI_SCHEDE_IMPORTATE, schede_lavoro,
                                           creazione.SCHEMA_SCHEDE_IMPORTATE, max_tokens=32000))
    try:
        risultati = await asyncio.gather(*lavori)
    except Exception as errore:
        log.exception("Il master non ha scritto l'avventura")
        raise ValueError("Il master non e' riuscito a scrivere l'avventura. Riprovate tra poco.") from errore
    scritta = risultati[0]
    schede = creazione.schede_importate(risultati[1]) if schede_lavoro else None
    return campagne.crea_scritta(richiesta.nome, scritta["campagna"], personaggi=personaggi, fonti=fonti,
                                 schede=schede, riassunti=scritta.get("riassunti", ""))


MAX_MAPPE, MAX_MAPPE_BYTE = 10, 20 * 1024 * 1024
ESTENSIONI_MAPPA = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}


def mappe_caricate(richiesta: NuovaCampagna) -> list:
    """Le mappe caricate, in ordine: mappe/mappa-01.png, mappe/mappa-02.jpg..."""
    if len(richiesta.mappe) > MAX_MAPPE:
        raise ValueError("Al massimo dieci mappe")
    fonti = []
    for i, m in enumerate(richiesta.mappe, start=1):
        if m.tipo not in ESTENSIONI_MAPPA:
            raise ValueError("Le mappe devono essere immagini PNG, JPEG o WebP")
        try:
            dati = base64.b64decode(m.dati, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError("Una mappa non si legge: provate a caricarla di nuovo")
        fonti.append((f"mappe/mappa-{i:02d}.{ESTENSIONI_MAPPA[m.tipo]}", dati))
    if sum(len(d) for _, d in fonti) > MAX_MAPPE_BYTE:
        raise ValueError("Le mappe sono troppo grandi: al massimo venti megabyte in tutto")
    return fonti


def file_originali(richiesta: NuovaCampagna) -> list:
    """I file caricati, da tenere nella cartella della campagna cosi' come sono."""
    def decodifica(dati: str) -> bytes:
        try:
            return base64.b64decode(dati, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError("Un file non si legge: provate a caricarlo di nuovo")

    fonti = mappe_caricate(richiesta)
    if richiesta.ambientazione == "su_misura":
        return fonti
    if richiesta.pdf:
        fonti.append(("originale.pdf", decodifica(richiesta.pdf)))
    elif richiesta.testo.strip():
        fonti.append(("originale.md", richiesta.testo.encode("utf-8")))
    if richiesta.finora.strip():
        fonti.append(("finora.md", richiesta.finora.encode("utf-8")))
    estensioni = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp",
                  "image/gif": "gif"}
    for i, scheda in enumerate(richiesta.schede, start=1):
        fonti.append((f"scheda-{i}.{estensioni.get(scheda.tipo, 'bin')}", decodifica(scheda.dati)))
    return fonti


@app.post("/api/stanze")
async def apri_stanza(richiesta: AperturaStanza):
    try:
        if not campagne.cartella(richiesta.campagna).exists():
            raise ValueError
    except ValueError:
        raise HTTPException(status_code=404, detail="Campagna non trovata")
    stanza = locanda.apri(richiesta.campagna)
    if stanza.ai != richiesta.ai:
        # The last choice at the door wins, also for a room already open.
        stanza.set_ai(richiesta.ai)
        stanza.salva()
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    return {"codice": stanza.codice}


def trova_o_404(codice: str) -> Stanza:
    stanza = locanda.trova(codice)
    if stanza is None:
        raise HTTPException(status_code=404, detail="Stanza non trovata")
    return stanza


def indirizzo_telefono(richiesta: Request, stanza: Stanza, con_chiave: bool = False,
                       master: bool = False) -> str:
    percorso = f"/master/{stanza.codice}?m={stanza.chiave_master}" if master else f"/telefono/{stanza.codice}"
    if con_chiave and accesso.attivo():
        # Nel QR mettiamo anche il gettone: il telefono entra senza scrivere la parola d'ordine.
        percorso += ("&" if master else "?") + f"chiave={accesso.gettone()}"
    return rete.indirizzo_per_telefono(
        richiesta.url.hostname, richiesta.url.port, percorso, richiesta.url.scheme)


@app.get("/api/stanze/{codice}")
def leggi_stanza(codice: str, richiesta: Request):
    stanza = trova_o_404(codice)
    return {
        "codice": stanza.codice,
        "campagna": stanza.nome_campagna,
        "indirizzo_telefono": indirizzo_telefono(richiesta, stanza),
        # Per la scelta dal telefono: nome, descrizione e se qualcuno lo sta gia' usando.
        # For the gallery on the phone: name, description, a line of their own,
        # and whether another phone is already using it.
        "personaggi": {
            chiave: {"nome": p["nome"], "descrizione": p["descrizione"], "frase": p.get("frase", ""),
                     "occupato": (chiave in stanza.telefoni.values()
                                  or squadre.team_of(stanza.teams, chiave) is not None)}
            for chiave, p in stanza.personaggi.items()
        },
        "portraits": portraits.versions(stanza.campagna),
        "story_phase": stanza.story_phase(),
        # Pieraldo, the innkeeper who tells the story and asks for volunteers.
        "master_name": innkeeper.name_of(stanza),
        # Playing in teams: the phone first chooses its team.
        "play_mode": stanza.play_mode,
        "teams": stanza.teams,
        "master": stanza.master,
        "master_attivo": master_di(stanza) is not None,
        "master_disponibile": claude_for(stanza) is not None,
        "ai": stanza.ai,
        "difficolta": stanza.difficolta,
        "scelte_difficolta": DIFFICOLTA,
        "tema": stanza.tema,
        # Si possono creare personaggi nuovi finche' la sessione non comincia.
        "creazione_aperta": not stanza.iniziata,
        "master_crea_schede": claude_for(stanza) is not None,
        # The microphone: can the server write down a recording, for the phones
        # whose browser cannot? And does the house want it always (LOCANDA_ASCOLTO=google)?
        "ascolto_google": stanza.ai and listening.available(),
        "ascolto_sempre_google": stanza.ai and listening.always_google(),
    }


@app.get("/api/creazione")
def scelte_creazione():
    """Specie, classi e origini tra cui scegliere, con una frase ciascuna."""
    return creazione.catalogo()


class IdeaPersonaggio(BaseModel):
    nome: str = ""
    idea: str


@app.post("/api/stanze/{codice}/proposta")
async def proponi_personaggio(codice: str, richiesta: IdeaPersonaggio):
    """Il giocatore racconta il personaggio che vorrebbe; il master propone le scelte.

    Non crea ancora niente: restituisce specie, classe e origine, che il telefono
    mostra al giocatore. Poi la scheda nasce come sempre, da crea_personaggio.
    """
    stanza = trova_o_404(codice)
    if claude_for(stanza) is None:
        raise HTTPException(503, "Serve Claude per farsi guidare dal master: scegli passo passo.")
    idea = richiesta.idea.strip()
    if len(idea) < 3:
        raise HTTPException(400, "Racconta almeno qualcosa del personaggio che vorresti")
    try:
        return await master.proponi_personaggio(stanza, richiesta.nome.strip()[:40], idea[:1500])
    except Exception as errore:
        log.exception("Il master non ha proposto un personaggio.")
        raise HTTPException(502, "Il master non ha risposto. Riprova, o scegli passo passo.") from errore


@app.post("/api/stanze/{codice}/personaggi")
async def crea_personaggio(codice: str, richiesta: NuovoPersonaggio):
    """Un giocatore crea il suo personaggio dal telefono.

    Prima facciamo i conti con le regole (scheda_di_base), poi, se c'e' Claude,
    il master rifinisce la scheda. Se il master non risponde teniamo la base:
    il personaggio nasce comunque.
    """
    stanza = trova_o_404(codice)
    if stanza.iniziata:
        raise HTTPException(409, "La sessione e' gia' cominciata: i personaggi si creano prima di iniziare.")
    scelte = richiesta.model_dump(exclude={"sostituisci"})
    try:
        base = creazione.scheda_di_base(scelte)
    except ValueError as errore:
        raise HTTPException(400, str(errore)) from errore
    scheda = base
    if claude_for(stanza) is not None:
        try:
            scheda = await master.crea_scheda(stanza, scelte, base)
        except Exception:
            log.exception("Il master non ha rifinito la scheda: teniamo quella di base.")
    # Si puo' rifare solo una scheda appena creata da un telefono, non una
    # qualsiasi: per esempio non quella di un altro giocatore gia' pronto.
    vecchia = richiesta.sostituisci
    if vecchia in stanza.appena_creati and vecchia not in stanza.partecipanti:
        stanza.personaggi.pop(vecchia, None)
        stanza.appena_creati.discard(vecchia)
    chiave = creazione.chiave_libera(scheda["nome"], stanza.personaggi)
    stanza.personaggi[chiave] = scheda
    stanza.appena_creati.add(chiave)
    stanza.salva()
    await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    return {"chiave": chiave, "scheda": scheda}


class Traveller(BaseModel):
    viandante: str  # "campaign/key", as /viandanti lists it


@app.get("/api/stanze/{codice}/viandanti")
def known_travellers(codice: str):
    """The characters of the other campaigns, who can volunteer for this adventure too."""
    stanza = trova_o_404(codice)
    return {"viandanti": travellers.known(stanza.campagna)}


@app.post("/api/stanze/{codice}/viandanti")
async def bring_traveller(codice: str, richiesta: Traveller):
    """A traveller from another adventure joins this one: their sheet is copied here."""
    stanza = trova_o_404(codice)
    if stanza.iniziata:
        raise HTTPException(409, "La sessione e' gia' cominciata: i viandanti si scelgono prima di iniziare.")
    try:
        chiave, scheda = travellers.bring(stanza.campagna, stanza.personaggi, richiesta.viandante)
    except LookupError as errore:
        raise HTTPException(404, str(errore)) from errore
    stanza.salva()
    await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    return {"chiave": chiave, "scheda": scheda}


# Growing a level (app/growth.py) --------------------------------------------

class LevelChoices(BaseModel):
    """What the player chose for the new level. What is missing or wrong is refused with a reason."""
    punteggi: dict[str, int] = {}
    trucchetti: list[str] = []
    incantesimi: list[str] = []


def _growing(codice: str, personaggio: str) -> tuple[Stanza, dict]:
    stanza = trova_o_404(codice)
    sheet = stanza.personaggi.get(personaggio)
    if sheet is None:
        raise HTTPException(404, "Personaggio non trovato")
    if stanza.nemici or stanza.tiro_atteso:
        raise HTTPException(409, "Si sale di livello con calma: prima finite il combattimento o il tiro.")
    return stanza, sheet


@app.get("/api/stanze/{codice}/livello/{personaggio}")
def level_options(codice: str, personaggio: str):
    """What the next level brings, and the choices to make."""
    _, sheet = _growing(codice, personaggio)
    try:
        return growth.options(sheet)
    except ValueError as error:
        raise HTTPException(409, str(error)) from error


@app.post("/api/stanze/{codice}/livello/{personaggio}")
async def level_up(codice: str, personaggio: str, choices: LevelChoices):
    """The player has chosen: the sheet grows, the table sees it, the master learns it."""
    stanza, sheet = _growing(codice, personaggio)
    try:
        changed = growth.level_up(sheet, choices.model_dump())
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    entry = {"tipo": "sistema", "autore": "Locanda", "testo": f"{sheet['nome']} sale al livello {changed['livello']}!"}
    stanza.annota(entry)
    news = [*changed["privilegi"], *changed["magie"], *(f"{k} +{v}" for k, v in changed["punteggi"].items())]
    line = f"[Crescita] {sheet['nome']} ora è di livello {changed['livello']}. Novità: {', '.join(news) or 'più punti ferita'}."
    if changed["sottoclasse"]:
        line += f" Prende la sottoclasse {changed['sottoclasse']}."
    stanza.novita.append(line)
    stanza.salva()
    await stanza.trasmetti({"tipo": "voce", "voce": entry})
    await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    return changed


@app.get("/api/stanze/{codice}/costi")
def costi_stanza(codice: str):
    return trova_o_404(codice).costi


@app.post("/api/stanze/{codice}/ascolta")
async def listen(codice: str, richiesta: Request, secondi: float = 0):
    """A spoken action recorded on a phone, written down by Gemini (see app/listening.py).

    The body is the audio itself, with its type in Content-Type. The answer is
    only the text: the phone puts it in the box, and the player sends it.
    """
    stanza = room_or_404(codice)
    if not stanza.ai:
        raise HTTPException(409, "Partita senza AI: si parla con il microfono del telefono, gratis.")
    if int(richiesta.headers.get("content-length") or 0) > listening.MAX_AUDIO_BYTES:
        raise HTTPException(413, "Registrazione troppo lunga: dillo in poche frasi.")
    if listening.google_type(richiesta.headers.get("content-type", "")) is None:
        raise HTTPException(415, "Questo telefono registra in un formato che Google non legge.")
    audio = await richiesta.body()
    try:
        testo, output_tokens = await listening.transcribe(audio, richiesta.headers.get("content-type", ""))
    except listening.ListeningError as error:
        raise HTTPException(502 if listening.available() else 409, str(error)) from error
    seconds = min(max(secondi, 0), listening.MAX_SECONDS)
    stanza.costi["dollari_ascolto"] = round(stanza.costi.get("dollari_ascolto", 0.0)
                                            + listening.price(seconds, output_tokens), 6)
    stanza.costi["ascolti"] = stanza.costi.get("ascolti", 0) + 1
    return {"testo": testo}


class RichiestaVoce(BaseModel):
    testo: str
    pezzo: int = 0


@app.post("/api/stanze/{codice}/voce")
async def voce_stanza(codice: str, richiesta: RichiestaVoce):
    """Un pezzo del racconto del master, letto dalla voce di Google (MP3).

    La TV manda il testo e il numero del pezzo. Leggiamo solo i racconti che il
    master ha davvero scritto in questa stanza: la voce si paga a caratteri, e
    nessuno deve poterla usare per leggere altro a nostre spese.
    L'intestazione X-Pezzi dice quanti caratteri ha ogni pezzo, cosi' la TV sa
    quanti pezzi chiedere e a che punto del racconto e' arrivata la voce.

    With the live story (app/story_stream.py) the TV asks for a few sentences
    at a time, often before the story is complete: so a piece of a story is
    fine too, as long as it is really inside one the master wrote, or inside
    the one he is writing now, or the prologue.
    """
    stanza = trova_o_404(codice)
    if not stanza.ai or stanza.voce not in voci_disponibili() or stanza.voce not in ("a_consumo", "gemini"):
        raise HTTPException(409, "La voce a consumo non e' attiva in questa stanza.")
    racconti = [v.get("testo") or "" for v in stanza.diario[-20:] if v.get("tipo") == "master"]
    racconti += [stanza.live_text, prologue.read(stanza.campagna) or ""]
    testo = richiesta.testo.strip()
    if not testo or not any(testo in r for r in racconti if r):
        raise HTTPException(404, "Questo testo non e' un racconto del master.")
    if stanza.voce == "gemini":
        return await voce_gemini(stanza, testo, racconti)
    elenco = voce.pezzi(richiesta.testo)
    if richiesta.pezzo == 0 and len(testo.encode()) <= voce.MASSIMO_BYTE:
        # A few sentences of the live story: one request, even if a sentence is very long.
        elenco = [testo]
    if not 0 <= richiesta.pezzo < len(elenco):
        raise HTTPException(404, "Pezzo inesistente.")
    try:
        audio = await voce.sintetizza(elenco[richiesta.pezzo])
    except voce.VoceNonDisponibile as errore:
        log.warning("Voce a consumo non disponibile: %s", errore)
        raise HTTPException(502, "La voce di Google non risponde.") from errore
    stanza.costi["caratteri_voce"] = stanza.costi.get("caratteri_voce", 0) + len(elenco[richiesta.pezzo])
    return Response(audio, media_type="audio/mpeg",
                    headers={"X-Pezzi": ",".join(str(len(p)) for p in elenco)})


async def voce_gemini(stanza: Stanza, testo: str, racconti: list[str]) -> Response:
    """A piece of story read by Gemini, with the voice of whoever speaks in it.

    The TV sends the first paragraph of a story alone, then all the rest in
    one piece: app/gemini_voice.py turns it into as few requests as it can
    (two voices per request). X-Segni says where each part ends, in
    characters and seconds, so the lit words follow the voice.
    When no Gemini model has requests left today, the Google voice reads it
    (one voice for all); without that either, the TV uses the browser's.
    """
    if len(testo) > gemini_voice.MAX_CHARS:
        raise HTTPException(413, "Pezzo troppo lungo.")
    try:
        lettura = await gemini_voice.read_aloud(testo, stanza, racconti)
    except gemini_voice.QuotaExhausted as errore:
        log.warning("%s", errore)
        if voce.disponibile():
            return await voce_google_di_riserva(stanza, testo)
        raise HTTPException(503, "Voce Gemini finita per oggi: legge la voce del browser.") from errore
    except gemini_voice.GeminiVoiceError as errore:
        log.warning("Voce Gemini non disponibile: %s", errore)
        raise HTTPException(502, "La voce di Gemini non risponde.") from errore
    stanza.costi["caratteri_voce"] = stanza.costi.get("caratteri_voce", 0) + len(testo)
    stanza.costi["dollari_voce"] = round(stanza.costi.get("dollari_voce", 0.0) + lettura.dollars, 6)
    stanza.costi["richieste_voce"] = stanza.costi.get("richieste_voce", 0) + lettura.requests
    segni = ",".join(f"{fine}:{secondi}" for fine, secondi in lettura.marks)
    return Response(lettura.audio, media_type="audio/wav",
                    headers={"X-Pezzi": str(len(testo)), "X-Voce": ",".join(lettura.voices), "X-Segni": segni})


async def voce_google_di_riserva(stanza: Stanza, testo: str) -> Response:
    """The Gemini voice is over for today: the Google voice reads the piece.

    Google takes 4500 bytes at a time: a long piece is read in more parts and
    the MP3s are put one after the other, which every browser plays as one.
    """
    try:
        audio = b"".join([await voce.sintetizza(p) for p in voce.pezzi(testo)])
    except voce.VoceNonDisponibile as errore:
        log.warning("Anche la voce di Google non risponde: %s", errore)
        raise HTTPException(503, "Nessuna voce a consumo disponibile: legge il browser.") from errore
    stanza.costi["caratteri_voce"] = stanza.costi.get("caratteri_voce", 0) + len(testo)
    return Response(audio, media_type="audio/mpeg", headers={"X-Pezzi": str(len(testo)), "X-Voce": "google"})


@app.get("/api/stanze/{codice}/qr")
def qr_stanza(codice: str, richiesta: Request):
    """Il codice QR che porta il telefono dritto alla stanza, come immagine SVG.

    Lo generiamo noi con la libreria segno, senza servizi esterni: la Locanda
    funziona anche senza internet, basta il Wi-Fi di casa.
    """
    return immagine_qr(indirizzo_telefono(richiesta, trova_o_404(codice), con_chiave=True))


@app.get("/api/stanze/{codice}/qr-master")
def qr_master(codice: str, richiesta: Request):
    """Il QR per chi fa il master umano: porta al suo schermo, con la chiave.

    Si mostra sulla TV prima di cominciare. Come il QR dei giocatori, vale la
    regola di casa: chi vede la TV e' al tavolo.
    """
    stanza = trova_o_404(codice)
    if stanza.master != "umano":
        raise HTTPException(404, "Stasera il master e' Claude.")
    return immagine_qr(indirizzo_telefono(richiesta, stanza, con_chiave=True, master=True))


def immagine_qr(indirizzo: str) -> Response:
    qr = segno.make(indirizzo, error="m")
    immagine = io.BytesIO()
    qr.save(immagine, kind="svg", scale=10, border=2, dark="#000", light="#fff", omitsize=True, xmldecl=False)
    return Response(immagine.getvalue(), media_type="image/svg+xml")


def chiave_master_giusta(stanza: Stanza, chiave: str | None) -> bool:
    return chiave is not None and hmac.compare_digest(chiave, stanza.chiave_master)


@app.get("/api/stanze/{codice}/materiale")
def materiale_master(codice: str, m: str | None = None):
    """Quello che il master umano legge prima e durante la serata: la storia
    con i suoi segreti, i riassunti delle serate passate e le schede."""
    stanza = trova_o_404(codice)
    if not chiave_master_giusta(stanza, m):
        raise HTTPException(403, "Serve il codice QR del master, quello sulla TV.")
    return {
        "campagna": stanza.nome_campagna,
        "storia": campagne.leggi_testo(stanza.campagna, "campagna.md"),
        "riassunti": campagne.leggi_testo(stanza.campagna, "riassunti.md"),
        "tipi_nemico": sorted(TIPI_NEMICO),
        "facce": sorted(dadi.FACCE_VALIDE),
        # La storia a scene e brani, se c'e' gia'; altrimenti si puo' far preparare.
        "preparazione": preparazione.leggi(stanza.campagna),
        "si_puo_preparare": claude_for(stanza) is not None,
        # Le mappe caricate dal gruppo, da scegliere per un combattimento.
        "mappe": campagne.mappe_caricate(stanza.campagna),
    }


@app.post("/api/stanze/{codice}/preparazione")
async def prepara_storia(codice: str, m: str | None = None):
    """Claude legge la campagna una volta e la prepara per il master umano.

    Una chiamata sola, con il modello pieno: la preparazione si usa per tutta la
    serata, quindi conviene che sia fatta bene. Si paga una volta, poi resta nel
    file master.json della campagna.
    """
    stanza = trova_o_404(codice)
    if not chiave_master_giusta(stanza, m):
        raise HTTPException(403, "Serve il codice QR del master, quello sulla TV.")
    if claude_for(stanza) is None:
        raise HTTPException(503, "Per preparare la storia serve Claude, cioe' la chiave API (e la partita con AI).")
    try:
        dal_master = await master.risposta_json(stanza, MODELLI["pieno"], preparazione.ISTRUZIONI,
                                                 preparazione.contenuto(stanza.campagna), preparazione.SCHEMA,
                                                 max_tokens=24000)
    except Exception as errore:
        log.exception("Il master non ha preparato la storia")
        raise HTTPException(502, "Claude non e' riuscito a preparare la storia. Riprovate tra poco.") from errore
    pronta = preparazione.pulisci(dal_master)
    preparazione.salva(stanza.campagna, pronta)
    stanza.salva()  # il costo della preparazione resta nel conto della serata
    return pronta


# Special events (see app/events.py) ----------------------------------------

def load_event_or_404(event_id: str) -> dict:
    try:
        return events.load(event_id)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    except ValueError as error:  # a JSON file written badly
        raise HTTPException(500, f"Il file dell'evento non si legge: {error}") from error


@app.get("/api/eventi/{event_id}")
def event_info(event_id: str):
    """What the event page shows: title, welcome, names, background, and if the story is ready."""
    event = load_event_or_404(event_id)
    open_room = stanza_aperta(event["campagna"])
    return {**{k: event[k] for k in ("id", "nome", "tema", "master_nome", "home", "al_tavolo")},
            "campagna": event["campagna"],
            "pronta": events.campaign_ready(event) or bool(event["crea_da"]),
            "in_corso": open_room is not None and open_room.iniziata,
            "ai": event["ai"],
            "master_disponibile": master is not None and event["ai"]}


@app.post("/api/eventi/{event_id}/apri")
async def open_event(event_id: str):
    """Opens the game of the event, with its settings, and returns the room code for the TV."""
    event = load_event_or_404(event_id)
    try:
        events.make_campaign(event)
    except LookupError as error:
        raise HTTPException(409, str(error)) from error
    except (ValueError, FileExistsError) as error:
        raise HTTPException(400, str(error)) from error
    stanza = locanda.apri(event["campagna"])
    apply_event(stanza, event)
    stanza.salva()
    await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    return {"codice": stanza.codice}


def apply_event(stanza: Stanza, event: dict) -> None:
    """The settings of the event. A game already started keeps its own: only the names change.

    With AI or without is the exception: the event says it, and it always holds.
    """
    stanza.set_ai(event["ai"])
    if event["tema"] in TEMI:
        stanza.tema, stanza.theme_chosen = event["tema"], True
    stanza.master_name = event["master_nome"]
    if stanza.iniziata:
        return
    game = event["partita"]
    if "master" in game:
        scegli_master(stanza, game["master"])
    if "difficolta" in game:
        scegli_difficolta(stanza, game["difficolta"])
    if game.get("voce") in stanza.voices():
        stanza.voce = game["voce"]
    elif game.get("voce") in ("a_consumo", "gemini"):
        stanza.voce = "gratis"  # the Google voice is not set up: the free one
    if game.get("dadi") in DADI:
        stanza.dadi = game["dadi"]
    if game.get("modo") in ("single", "teams") and game["modo"] != stanza.play_mode:
        stanza.play_mode = game["modo"]
        stanza.people, stanza.teams, stanza.partecipanti, stanza.giocatori_attesi = None, [], [], None
    if game.get("tempo_risposta") in squadre.ANSWER_TIMES:
        stanza.answer_seconds = game["tempo_risposta"]
    elif stanza.play_mode == "teams" and not stanza.answer_seconds:
        stanza.answer_seconds = squadre.DEFAULT_ANSWER_SECONDS


# Tests with bot players (see app/bots.py) ----------------------------------

class BotTest(BaseModel):
    sorgente: str               # "campagna:ID", "demo:demo" or "ambientazione:ID"
    modo: str = "teams"         # "single" or "teams"
    persone: int = 6
    bambini: int = 0
    master: str = "pieno"       # "pieno" or "economico": the master being tried
    turni: int = bots.DEFAULT_TURNS
    voce: bool = False          # False: fast, silent; True: at the pace of the voice on the TV
    stile: str = "variabile"    # how much the master tells: see STORY_STYLES


@app.get("/api/prove")
def bot_tests():
    """What can be tried with the bots, and the bills of the tests done so far."""
    return {"sorgenti": campagne.sorgenti_prova(), "storico": campagne.storico_prove(),
            "turni": bots.TURN_CHOICES, "master_disponibile": master is not None,
            "max_squadre": squadre.MAX_PEOPLE, "max_singoli": bots.MAX_SINGLE}


@app.post("/api/prove")
async def start_bot_test(richiesta: BotTest):
    """Copies the adventure, fills the table with bots and lets the master start.

    The TV then opens the room and simply watches. Everything runs on the
    copy: the real adventure, its save and its bill are not touched.
    """
    if master is None:
        raise HTTPException(503, "Per provare con i bot serve il master Claude, cioè la chiave API.")
    if richiesta.master not in ("pieno", "economico"):
        raise HTTPException(400, "Con i bot il master è Claude: pieno o economico.")
    if richiesta.stile not in STORY_STYLES:
        raise HTTPException(400, "Il racconto può essere essenziale, variabile o ricco.")
    try:
        bots.check(richiesta.modo, richiesta.persone, richiesta.bambini, richiesta.turni)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    if richiesta.sorgente.startswith("evento:"):
        # From the page of a special event: its campaign, made first if it is still missing.
        event = load_event_or_404(richiesta.sorgente.split(":", 1)[1])
        try:
            events.make_campaign(event)
        except LookupError as error:
            raise HTTPException(409, str(error)) from error
        richiesta.sorgente = f"campagna:{event['campagna']}"
    # A test of the same adventure still open: it stops, and the copy starts again.
    try:
        id_prova = campagne.da_nome_a_id(f"prova bot {richiesta.sorgente.replace(':', ' ')}")
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    stanza = stanza_aperta(id_prova)
    if stanza is not None:
        if stanza.bots:
            stanza.bots["attivi"] = False
        stanza.annulla_tiro()
        async with stanza.turno_master:
            stanza.storia, stanza.novita = [], []
    try:
        id_prova, nome = campagne.crea_prova(richiesta.sorgente)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    if stanza is None:
        stanza = locanda.apri(id_prova)
    else:
        stanza.ricarica()
        stanza.new_turn()
    stanza.master = richiesta.master
    stanza.story_style = richiesta.stile
    stanza.voce = ("a_consumo" if "a_consumo" in voci_disponibili() else "gratis") if richiesta.voce else "nessuna"
    stanza.prologue_done = True  # the bots do not need the story told before the characters
    if richiesta.modo == "teams" and not stanza.answer_seconds:
        stanza.answer_seconds = squadre.DEFAULT_ANSWER_SECONDS
    bots.seat(stanza, richiesta.modo, richiesta.persone, richiesta.bambini)
    stanza.bots = bots.new_run(nome, richiesta.modo, richiesta.persone, richiesta.bambini, richiesta.turni,
                               richiesta.master, MODELLI[richiesta.master], stanza.voce, costi_vuoti(),
                               style=richiesta.stile)
    stanza.salva()
    await avvia_sessione(stanza)
    return {"codice": stanza.codice}


async def bots_after_master(stanza: Stanza, ended: bool, failed: bool) -> None:
    """After every master turn of a test: go on, or write the bill and stop."""
    run = stanza.bots
    if not run or not run["attivi"]:
        return
    if failed:
        run["errori"] += 1
    else:
        run["turni"] += 1
        run["errori"] = 0
    if ended or stanza.conclusa:
        await finish_bot_test(stanza, "avventura conclusa")
    elif run["errori"] >= bots.MAX_ERRORS:
        await finish_bot_test(stanza, "il master non risponde")
    elif run["turni"] >= run["max_turni"]:
        await finish_bot_test(stanza, "turni finiti")
    elif failed:
        # The actions are still there (see turno_master): the master tries again in a moment.
        avvia_in_sottofondo(retry_master(stanza))
    else:
        avvia_in_sottofondo(bots_play(stanza, stanza.turn_serial))


async def retry_master(stanza: Stanza) -> None:
    await asyncio.sleep(bots.PAUSE_S)
    if stanza.bots and stanza.bots["attivi"]:
        await turno_master(stanza)


async def bots_play(stanza: Stanza, serial: int) -> None:
    """The bots answer the master, as if they wrote from their phones.

    One call to the cheap model writes the actions of everybody the master is
    waiting for. Its cost goes in the bill of the bots, apart from the master's.
    """
    await stanza.wait_reading()
    await asyncio.sleep(bots.PAUSE_S)
    if not (stanza.bots and stanza.bots["attivi"]) or stanza.turn_serial != serial or not stanza.iniziata:
        return
    answers = bots.who_answers(stanza)
    if not answers:
        return
    texts = {key: bots.FALLBACK for key, _ in answers}
    try:
        conto = SimpleNamespace(costi=stanza.bots["costi"], codice=f"{stanza.codice} (bot)")
        answer = await master.risposta_json(conto, MODELLI["economico"], bots.INSTRUCTIONS,
                                            bots.request(stanza, answers), bots.schema(answers), max_tokens=4000)
        texts = bots.actions(answer, answers)
    except Exception:
        log.exception("I bot non hanno risposto: azioni di riserva")
    for key, speaker in answers:
        if not (stanza.bots and stanza.bots["attivi"]) or stanza.turn_serial != serial:
            return  # stopped, or the turn went on without them (time out)
        await bot_says(stanza, key, speaker, texts[key])


async def bot_says(stanza: Stanza, key: str, speaker: str, text: str) -> None:
    """A bot action takes the same road as a phone's: same checks, same turn."""
    if stanza.play_mode == "teams":
        team = (squadre.find(stanza.teams, key.split(":", 1)[1]) if key.startswith("squadra:")
                else squadre.team_of(stanza.teams, speaker))
        if team is not None:
            await message_from_team(stanza, None, team["id"], {"tipo": "azione", "chi": speaker, "testo": text})
        return
    await messaggio_dal_telefono(stanza, speaker, {"tipo": "azione", "testo": text})


async def finish_bot_test(stanza: Stanza, reason: str) -> None:
    """The test is over: the bill goes in the history and on the TV."""
    run = stanza.bots
    if not run or not run["attivi"]:
        return
    run["attivi"], run["fine"] = False, reason
    row = bots.report(run, stanza.costi, stanza.codice)
    campagne.registra_prova(row)
    voce = {"tipo": "sistema", "autore": "Locanda", "testo": bots.in_words(row)}
    stanza.annota(voce)
    stanza.new_turn()
    stanza.salva()
    await stanza.trasmetti({"tipo": "voce", "voce": voce})
    await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})


# Tempo reale ---------------------------------------------------------------

@app.websocket("/ws/{codice}")
async def canale_stanza(ws: WebSocket, codice: str, personaggio: str | None = None, m: str | None = None,
                        squadra: str | None = None, spettatore: str | None = None):
    """The live channel of a room. Who connects decides what it may do:

    - personaggio=KEY: the phone of one player;
    - squadra=ID: the phone of a team, which speaks for all its members;
    - m=KEY: the screen of the human master;
    - spettatore=1: a phone still choosing (the gallery): it only listens;
    - nothing: the TV.
    """
    stanza = locanda.trova(codice)
    if stanza is None:
        await ws.close(code=4404)
        return
    if squadra is not None and squadre.find(stanza.teams, squadra) is None:
        await ws.close(code=4400)
        return
    # Lo schermo del master si collega con la sua chiave; una chiave sbagliata non entra.
    if m is not None and not chiave_master_giusta(stanza, m):
        await ws.close(code=4403)
        return
    if personaggio is not None and personaggio not in stanza.personaggi:
        await ws.close(code=4400)
        return
    # I WebSocket non passano dal middleware http: il gettone si controlla qui.
    if not accesso.gettone_valido(ws.cookies.get(accesso.NOME_COOKIE)):
        await ws.close(code=4401)
        return

    await ws.accept()
    is_tv = personaggio is None and m is None and squadra is None and spettatore is None
    if personaggio is not None:
        stanza.telefoni[ws] = personaggio
    elif squadra is not None:
        stanza.team_phones[ws] = squadra
    elif is_tv:
        stanza.tv_screens.add(ws)  # the TV reads aloud: the dice wait for it
    stanza.connessioni.add(ws)
    await ws.send_json({"tipo": "stato", "stato": stanza.stato()})
    if is_tv:
        # The TV is here: if the story to tell before the characters is
        # missing, the master writes it now, while people settle down.
        avvia_in_sottofondo(write_prologue(stanza))

    try:
        while True:
            messaggio = await ws.receive_json()
            if m is not None:
                await messaggio_dal_master(stanza, ws, messaggio)
            elif squadra is not None:
                await message_from_team(stanza, ws, squadra, messaggio)
            elif personaggio is not None:
                await messaggio_dal_telefono(stanza, personaggio, messaggio)
            elif is_tv:
                await messaggio_dalla_tv(stanza, messaggio)
    except WebSocketDisconnect:
        pass
    finally:
        stanza.connessioni.discard(ws)
        stanza.telefoni.pop(ws, None)
        stanza.team_phones.pop(ws, None)
        stanza.tv_screens.discard(ws)
        if not stanza.tv_screens:
            # No TV left to read aloud: nobody waits for the voice anymore.
            stanza.reading_done.set()


async def messaggio_dalla_tv(stanza: Stanza, messaggio: dict) -> None:
    """La TV non manda azioni: sceglie il tema, quanti giocatori, e chiude la sessione."""
    tipo = messaggio.get("tipo")
    if tipo == "letto":
        # The narrator finished reading a master text: the dice can appear.
        stanza.finish_reading(messaggio.get("reading_id"))
        return
    if tipo == "racconta_storia" and prologue.still_to_tell(stanza):
        # While the story is told and the characters chosen, the story's shots
        # are painted in the background, unseen (app/shots.py).
        shots.prepare(stanza)
        # The story before the characters: the TV shows it and reads it aloud.
        text = prologue.read(stanza.campagna)
        if text:
            stanza.prologue_told = True
            stanza.salva()
            await stanza.trasmetti({"tipo": "prologo", "testo": text})
        return
    if tipo == "storia_finita" and prologue.still_to_tell(stanza):
        # Told or skipped: now the phones open the characters.
        shots.prepare(stanza)
        stanza.prologue_done = True
        stanza.salva()
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
        return
    if tipo == "tema" and messaggio.get("tema") in TEMI:
        stanza.tema, stanza.theme_chosen = messaggio["tema"], True
        stanza.salva()
        await stanza.trasmetti({"tipo": "tema", "tema": stanza.tema})
    elif tipo == "scegli_voce" and messaggio.get("voce") in stanza.voices():
        # La voce si puo' cambiare anche a partita in corso: solo la TV la usa.
        stanza.voce = messaggio["voce"]
        stanza.salva()
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    elif (tipo == "voce_personaggio" and isinstance(messaggio.get("nome"), str)
          and messaggio["nome"] in stanza.npc_voices and messaggio.get("voce") in gemini_voice.CATALOGUE):
        # A character's Gemini voice, changed by hand in the settings of the TV.
        stanza.npc_voices[messaggio["nome"]] = messaggio["voce"]
        stanza.salva()
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    elif tipo == "scegli_dadi" and messaggio.get("dadi") in DADI:
        stanza.dadi = messaggio["dadi"]
        stanza.salva()
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    elif tipo == "story_view" and messaggio.get("view") in STORY_VIEWS:
        # Like the voice, the view can change during the game: only the TV uses it.
        stanza.story_view = messaggio["view"]
        stanza.salva()
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    elif tipo == "story_style" and messaggio.get("style") in STORY_STYLES:
        # How much the master tells: it works from the next turn (see app/master.py).
        stanza.story_style = messaggio["style"]
        stanza.salva()
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    elif tipo == "scene_ai" and isinstance(messaggio.get("on"), bool):
        # Pictures of the places painted by Google, or only the drawn backgrounds.
        stanza.scene_ai = messaggio["on"]
        stanza.salva()
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    elif tipo == "scene_new":
        # Another picture of this place: it costs, so only when someone asks.
        # The new one goes to the library too, as one more variant.
        scenes.paint(stanza, force=True)
    elif tipo == "modo_gioco" and not stanza.iniziata and messaggio.get("modo") in ("single", "teams"):
        # A phone each, or teams: chosen on the TV before starting.
        stanza.play_mode = messaggio["modo"]
        stanza.people, stanza.teams = None, []
        stanza.partecipanti, stanza.giocatori_attesi = [], None
        if stanza.play_mode == "teams" and not stanza.answer_seconds:
            stanza.answer_seconds = squadre.DEFAULT_ANSWER_SECONDS
        stanza.salva()
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    elif tipo == "persone" and not stanza.iniziata and stanza.play_mode == "teams":
        # How many people: the program makes the teams.
        numero = messaggio.get("numero")
        if isinstance(numero, int) and squadre.MIN_PEOPLE <= numero <= squadre.MAX_PEOPLE:
            stanza.people = numero
            stanza.teams = squadre.make(numero, stanza.teams)
            members = {k for t in stanza.teams for k in t["membri"]}
            stanza.partecipanti = [k for k in stanza.partecipanti if k in members]
            stanza.salva()
            await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    elif tipo == "sorteggio" and not stanza.iniziata and stanza.play_mode == "teams":
        # The TV draws the teams from the names, keeping each group together.
        gruppi = messaggio.get("gruppi")
        if not isinstance(gruppi, list) or not all(isinstance(g, list) for g in gruppi):
            return
        gruppi = [[str(n).strip()[:40] for n in g if str(n).strip()] for g in gruppi[:squadre.MAX_PEOPLE]]
        gruppi = [g for g in gruppi if g]
        try:
            teams = squadre.draw(gruppi)
        except ValueError as error:
            for tv in list(stanza.tv_screens):
                await tv.send_json({"tipo": "errore", "testo": str(error)})
            return
        for team in stanza.teams:
            for key in team["membri"]:
                stanza.personaggi.get(key, {}).pop("giocatore", None)
        stanza.lineup, stanza.teams = gruppi, teams
        stanza.people = sum(len(g) for g in gruppi)
        stanza.partecipanti = []
        stanza.salva()
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    elif tipo == "tempo_risposta" and messaggio.get("secondi") in squadre.ANSWER_TIMES:
        stanza.answer_seconds = messaggio["secondi"]
        stanza.salva()
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    elif tipo == "giocatori" and not stanza.iniziata:
        numero = messaggio.get("numero")
        # Fino a cinque: chi non ha ancora un personaggio puo' crearlo dal telefono.
        if isinstance(numero, int) and 1 <= numero <= MAX_GIOCATORI:
            stanza.giocatori_attesi = numero
            stanza.salva()
            await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
            await forse_si_comincia(stanza)
    elif tipo == "scegli_master" and not stanza.iniziata and messaggio.get("master") in MODALITA:
        scegli_master(stanza, messaggio.get("master"))
        stanza.salva()
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    elif tipo == "scegli_difficolta" and not stanza.iniziata and messaggio.get("difficolta") in DIFFICOLTA:
        scegli_difficolta(stanza, messaggio["difficolta"])
        stanza.salva()
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    elif tipo == "inizia_ora" and not stanza.iniziata and stanza.partecipanti:
        await avvia_sessione(stanza)
    elif tipo == "ferma_bot":
        # The test with the bots stops here: the bill is written at once.
        stanza.annulla_tiro()
        await finish_bot_test(stanza, "fermata dalla TV")
    elif tipo == "tira_al_posto":
        # Il telefono di chi doveva tirare e' spento: la TV tira al suo posto.
        await risolvi_tiro(stanza, tutti=True)
    elif tipo == "chiudi_sessione":
        avvia_in_sottofondo(chiudi_sessione(stanza))


async def messaggio_dal_telefono(stanza: Stanza, personaggio: str, messaggio: dict) -> None:
    tipo = messaggio.get("tipo")
    if tipo == "pronto":
        await giocatore_pronto(stanza, personaggio)
        return
    if tipo == "dado" and stanza.tiro_atteso and stanza.tiro_atteso["personaggio"] == personaggio:
        # Il master (Claude o umano) ha chiesto un tiro proprio a lui. Con i dadi
        # fisici il telefono manda il numero uscito: lo accettiamo solo se e'
        # un numero possibile per quel dado.
        valore = None
        if stanza.dadi == "fisici":
            try:
                valore = int(messaggio.get("valore"))
            except (TypeError, ValueError):
                return
            if not 1 <= valore <= stanza.tiro_atteso["facce"]:
                return
        await risolvi_tiro(stanza, valore=valore)
        return
    if tipo == "dado" and master_di(stanza) is not None:
        # Con Claude, i dadi si tirano solo quando li chiede il master.
        return
    if tipo == "muovi":
        # Il giocatore sposta la sua pedina: il server ricontrolla la velocita' e gli ostacoli.
        if stanza.mappa is None:
            return
        try:
            stanza.allinea_mappa()
            # Turn by turn: only in your turn, and only the movement you have left.
            stanza.move_character(personaggio, int(messaggio.get("x")), int(messaggio.get("y")))
        except (TypeError, ValueError):
            return
        stanza.salva()
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
        return
    if tipo == "fermo":
        # "Fermo qui": the move of this turn is over, and the master learns where the pawn is.
        await halt_pawn(stanza, personaggio)
        return
    # Con il master umano i dadi sono liberi: li tirate quando ve lo dice lui.
    voce = crea_voce(stanza.personaggi[personaggio]["nome"], messaggio)
    if voce is None:
        return
    # Il master ha chiesto ad altri: l'azione di chi non e' di turno non conta.
    if voce["tipo"] == "azione" and stanza.attesi:
        if personaggio not in stanza.attesi or personaggio in stanza.hanno_scritto:
            return
        stanza.hanno_scritto.append(personaggio)
    if voce["tipo"] == "azione":
        # First where the pawn went in this turn, then what it does.
        stanza.novita.extend(stanza.close_turn(personaggio))
    await record_action(stanza, voce)


async def halt_pawn(stanza: Stanza, key: str) -> None:
    """The pawn stops for this turn; its move reaches the master's notes before the action."""
    if stanza.mappa is None or not (stanza.attesi and stanza.my_turn(key)):
        return  # not this pawn's turn: nothing to stop
    line = stanza.halt(key)
    if line:
        stanza.novita.append(line)
    await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})


async def reveal_map(stanza: Stanza) -> None:
    """The map of a new fight appears once the TV has finished telling how it starts."""
    await stanza.wait_reading()
    if stanza.map_hidden:
        stanza.map_hidden = False
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})


async def record_action(stanza: Stanza, voce: dict) -> None:
    """An action (or a free roll) reaches the TV and the master's notes.

    Whoever writes has already been checked: it was their turn, and their
    answer is now in hanno_scritto.
    """
    stanza.annota(voce)
    await stanza.trasmetti({"tipo": "voce", "voce": voce})
    stanza.novita.append(descrivi(voce))
    stanza.salva()
    if voce["tipo"] == "azione" and master_di(stanza) is not None and stanza.iniziata:
        # Se il master ha chiesto a piu' giocatori, parte solo quando hanno scritto tutti,
        # unless he said the first answer is enough.
        everyone = stanza.turn_mode != "first"
        if everyone and stanza.attesi and len(stanza.hanno_scritto) < len(stanza.attesi):
            await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
            return
        stanza.new_turn()
        avvia_in_sottofondo(turno_master(stanza))


# The team phone ------------------------------------------------------------

async def message_from_team(stanza: Stanza, ws: WebSocket, team_id: str, messaggio: dict) -> None:
    """The phone of a team: it adds the members, then speaks for all of them.

    "chi" in the message says which member is speaking or moving: the phone
    shows one member at a time and passes from one to the other.
    """
    team = squadre.find(stanza.teams, team_id)
    if team is None:
        return
    tipo = messaggio.get("tipo")
    if tipo == "aggiungi_membro" and not stanza.iniziata:
        key = messaggio.get("personaggio")
        if key not in stanza.personaggi:
            return
        try:
            squadre.add_member(stanza.teams, team, key)
        except ValueError as error:
            await ws.send_json({"tipo": "errore", "testo": str(error)})
            return
        p = stanza.personaggi[key]
        p["giocatore"] = str(messaggio.get("giocatore") or "").strip()[:40]
        p["piccolo"] = bool(messaggio.get("piccolo"))
        stanza.salva()
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
        return
    if tipo == "togli_membro" and not stanza.iniziata:
        key = messaggio.get("personaggio")
        squadre.remove_member(team, key)
        if key in stanza.partecipanti:
            stanza.partecipanti.remove(key)
        stanza.salva()
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
        return
    if tipo == "squadra_pronta":
        await team_ready(stanza, team)
        return
    if not team["membri"]:
        return
    chi = messaggio.get("chi")
    if chi not in team["membri"]:
        chi = team["capogruppo"] or team["membri"][0]
    if tipo == "dado":
        # The roll the master asked of any member of this team.
        tiro = stanza.tiro_atteso
        if tiro and tiro["personaggio"] in team["membri"]:
            await messaggio_dal_telefono(stanza, tiro["personaggio"], messaggio)
        elif master_di(stanza) is None:
            await messaggio_dal_telefono(stanza, chi, messaggio)  # free dice with the human master
        return
    if tipo in ("muovi", "fermo"):
        await messaggio_dal_telefono(stanza, chi, messaggio)
        return
    if tipo != "azione":
        return
    found = team_turn(stanza, team, chi)
    if found is None:
        return  # the master is waiting for someone else
    turn_key, speaker = found
    voce = crea_voce(stanza.personaggi[speaker]["nome"], messaggio)
    if voce is None:
        return
    voce["squadra"] = team["nome"]
    if stanza.attesi:
        stanza.hanno_scritto.append(turn_key)
    stanza.novita.extend(stanza.close_turn(turn_key))
    await record_action(stanza, voce)


def team_turn(stanza: Stanza, team: dict, chi: str) -> tuple[str, str] | None:
    """Whether this team may write now, as what, and who is speaking.

    The master may be waiting for the whole team ("squadra:rossa": the member
    shown on the phone speaks, usually the captain) or for one member by name
    (that member speaks, whoever is shown). None: it is someone else's turn.
    """
    team_key = squadre.actor(team)
    if not stanza.attesi:
        return team_key, chi
    waiting = [k for k in stanza.attesi if k not in stanza.hanno_scritto]
    if team_key in waiting:
        return team_key, chi
    if chi in waiting:
        return chi, chi
    member = next((k for k in team["membri"] if k in waiting), None)
    return (member, member) if member else None


async def team_ready(stanza: Stanza, team: dict) -> None:
    """The team has added everybody: the master draws the captain, and they sit down."""
    if team["pronta"] or not team["membri"]:
        return
    squadre.draw_captain(team)
    for key in team["membri"]:
        if stanza.siede(key) and stanza.iniziata:
            stanza.novita.append(f"{stanza.personaggi[key]['nome']} si unisce al tavolo.")
    stanza.salva()
    await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    await forse_si_comincia(stanza)


# Lo schermo del master umano ----------------------------------------------

# Gli strumenti di Claude che il master umano usa cosi' come sono: tirare per i
# nemici, cambiare i punti ferita, mettere e togliere nemici, cambiare scena.
STRUMENTI_DEL_MASTER = {"tira_dado", "modifica_pf", "aggiungi_nemici", "ferisci_nemico",
                        "togli_nemici", "cambia_scena", "muovi_nemico", "muovi_pedina", "mappa"}


async def messaggio_dal_master(stanza: Stanza, ws: WebSocket, messaggio: dict) -> None:
    """Il master umano tira i fili dal suo telefono.

    Usa gli stessi strumenti di Claude (esegui_strumento): la TV e i telefoni
    non sanno, e non devono sapere, chi c'e' dietro. Solo due cose sono diverse:
    il racconto, che Claude scrive come risposta e qui arriva come messaggio, e
    il tiro chiesto, che qui non ferma nessun turno.
    """
    if stanza.master != "umano":
        await ws.send_json({"tipo": "errore", "testo": "Stasera il master e' Claude: lo schermo del master e' spento."})
        return
    tipo = messaggio.get("tipo")
    try:
        if tipo == "racconta":
            testo = str(messaggio.get("testo", "")).strip()[:4000]
            if testo:
                # A human master can write the same directions as Claude (app/cues.py).
                voce = stage.master_voice(testo)
                stanza.annota(voce)
                await stanza.trasmetti({"tipo": "voce", "voce": voce})
        elif tipo == "chiedi_tiro":
            chiave = messaggio["personaggio"]
            facce, numero = int(messaggio.get("facce", 20)), int(messaggio.get("numero", 1))
            dadi.tira(facce, numero=numero)  # solo per controllare che il tiro sia valido
            richiesta = {
                "personaggio": chiave, "nome": stanza.personaggi[chiave]["nome"],
                "facce": facce, "numero": numero, "modificatore": int(messaggio.get("modificatore", 0)),
                "motivo": str(messaggio.get("motivo", "")).strip()[:80] or "Tiro",
                "cd": int(messaggio.get("cd") or 0) or None,
            }
            attesa = stanza.apri_tiro(richiesta)
            # Nessun turno aspetta questo tiro: se viene annullato, l'errore si ignora.
            attesa.add_done_callback(lambda f: f.cancelled() or f.exception())
            await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
        elif tipo == "annulla_tiro":
            stanza.annulla_tiro()
            await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
        elif tipo == "tiro_nascosto":
            # Un tiro che vede solo il master: va solo al suo schermo.
            risultato = dadi.tira(int(messaggio.get("facce", 20)), int(messaggio.get("modificatore", 0)),
                                  int(messaggio.get("numero", 1)))
            await ws.send_json({"tipo": "tiro_nascosto", "motivo": str(messaggio.get("motivo", ""))[:80],
                                "risultato": risultato})
        elif tipo == "strumento" and messaggio.get("nome") in STRUMENTI_DEL_MASTER:
            await esegui_strumento(stanza, messaggio["nome"], messaggio.get("dati") or {}, stanza.trasmetti)
        else:
            return
    except (KeyError, TypeError, ValueError) as errore:
        await ws.send_json({"tipo": "errore", "testo": f"Non sono riuscito: {errore}"})
        return
    stanza.salva()


# Inizio della sessione e tiri dei giocatori -------------------------------

async def giocatore_pronto(stanza: Stanza, personaggio: str) -> None:
    """Un giocatore ha premuto Inizia: si siede al tavolo."""
    if not stanza.siede(personaggio):
        return
    if stanza.iniziata:
        # Arriva a partita gia' cominciata: il master lo sapra' al prossimo turno.
        stanza.novita.append(f"{stanza.personaggi[personaggio]['nome']} si unisce al tavolo.")
    stanza.salva()
    await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    await forse_si_comincia(stanza)


async def forse_si_comincia(stanza: Stanza) -> None:
    if stanza.play_mode == "teams":
        # In teams: when every team has added its people and said it is ready.
        if not stanza.iniziata and stanza.teams and all(t["pronta"] for t in stanza.teams):
            await avvia_sessione(stanza)
        return
    attesi = stanza.giocatori_attesi
    if not stanza.iniziata and attesi and len(stanza.partecipanti) >= attesi:
        await avvia_sessione(stanza)


async def avvia_sessione(stanza: Stanza) -> None:
    """Tutti pronti: si comincia. Il master apre la storia senza aspettare azioni."""
    if stanza.play_mode == "teams":
        # "Iniziate senza aspettare": the teams with people but not ready yet get
        # their captain now; the empty ones are left out of the game.
        for team in squadre.playing(stanza.teams):
            if not team["pronta"]:
                squadre.draw_captain(team)
            for key in team["membri"]:
                stanza.siede(key)
        stanza.teams = squadre.playing(stanza.teams)
    stanza.iniziata = True
    claude = master_di(stanza) is not None
    if claude:
        shots.prepare(stanza)  # the later sessions, or a story told without the prologue
    if claude:
        stanza.novita.insert(0, apertura(stanza))
    else:
        stanza.annota({"tipo": "sistema", "autore": "Locanda",
                       "testo": "Si comincia! Stasera il master e' uno di voi: racconta a voce o "
                                "dal suo telefono, e i dadi si tirano dal telefono."})
    stanza.salva()
    await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    if claude:
        avvia_in_sottofondo(turno_master(stanza))


async def risolvi_tiro(stanza: Stanza, tutti: bool = False, valore: int | None = None) -> None:
    if stanza.tiro_atteso is None:
        return
    voce = stanza.chiudi_tiro(tutti, valore)
    if voce is None:
        # Un dado tirato, ma ne mancano altri: telefono e TV mostrano i progressi.
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
        return
    stanza.salva()
    await stanza.trasmetti({"tipo": "voce", "voce": voce})
    await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})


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
    if voce.get("squadra"):
        return f"{voce['squadra']}, parla {voce['autore']}: {voce['testo']}"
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
            testo = await master_di(stanza).turno(stanza, novita, stanza.trasmetti)
            # L'ultima riga "Tocca a: ..." dice di chi e' il turno, e non si legge.
            al_tavolo = {stanza.personaggi[k]["nome"]: k for k in stanza.chi_al_tavolo()}
            team_names = squadre.names(stanza.teams) if stanza.play_mode == "teams" else None
            testo, attesi, mode = separa_turno(testo or "", al_tavolo, team_names)
            stanza.new_turn(attesi, mode)
            if stanza.fine_in_arrivo and stanza.campagna == campagne.ID_DEMO:
                # The demo is over: nobody has to write anything anymore.
                stanza.new_turn()
            # The camera and key moment lines become directions for the TV (app/cues.py).
            voce = stage.master_voice(testo) if testo else None
            if voce is not None and not voce["testo"]:
                voce = None
            # The last piece was already on the TV while it was written (app/story_stream.py).
            live, stanza.live = (stanza.live.close() if stanza.live else None), None
            if voce is not None and live is not None:
                voce["live"] = live
            elif live is not None:
                # Only the "Tocca a" line was missing: nothing to read, the TV drops it.
                await stanza.trasmetti({"tipo": "racconto", "id": live, "annullato": True})
        except TiroAnnullato:
            # La sessione si sta chiudendo mentre il master aspettava un dado.
            await imposta_al_lavoro(stanza, False)
            return
        except Exception:
            log.exception("Il master non ha risposto")
            stanza.novita = novita + stanza.novita  # le riproviamo al prossimo turno
            voce = {
                "tipo": "sistema", "autore": "Locanda",
                "testo": "Il master non risponde. Controllate la connessione e riprovate.",
            }
        if voce is not None and voce["tipo"] == "master":
            # The TV first finishes reading the text before, then this one starts.
            await stanza.wait_reading()
            stanza.start_reading(voce)
        await imposta_al_lavoro(stanza, False)
        if voce is not None:
            stanza.annota(voce)
        # Avventura finita: lo diciamo solo adesso, dopo l'ultimo testo del master.
        # La demo finisce li'; in una campagna si chiude solo un capitolo.
        titolo, stanza.fine_in_arrivo = stanza.fine_in_arrivo, None
        capitolo = None
        if titolo and stanza.campagna == campagne.ID_DEMO:
            stanza.conclusa = True
        elif titolo:
            stanza.avventure.append({"titolo": titolo, "sessione": stanza.sessione})
            capitolo = {"tipo": "sistema", "autore": "Locanda",
                        "testo": f"Fine del capitolo: {titolo}. La storia continua."}
            stanza.annota(capitolo)
        news, stanza.turn_news = stanza.turn_news, []
        for entry in news:
            stanza.annota(entry)
        stanza.salva()
        if voce is not None:
            await stanza.trasmetti({"tipo": "voce", "voce": voce})
        if capitolo is not None:
            await stanza.trasmetti({"tipo": "voce", "voce": capitolo})
        for entry in news:
            await stanza.trasmetti({"tipo": "voce", "voce": entry})
        # Lo stato dice anche a chi tocca adesso: telefoni e TV si aggiornano.
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
        if stanza.map_hidden:
            avvia_in_sottofondo(reveal_map(stanza))
        if stanza.attesi and stanza.answer_seconds:
            # The safety net: if nobody answers in time, the master goes on.
            avvia_in_sottofondo(turn_timer(stanza, stanza.turn_serial))
        if stanza.bots:
            # A test with bots: they answer, or the test ends here.
            await bots_after_master(stanza, ended=bool(titolo), failed=voce is not None and voce["tipo"] == "sistema")


async def turn_timer(stanza: Stanza, serial: int) -> None:
    """Waits for the answers, but not forever.

    The clock starts when the TV has finished reading the master's text: the
    time is for answering, not for listening. If in the meantime a new turn
    has started (everybody answered), turn_serial has changed and we stop.
    """
    await stanza.wait_reading()
    if stanza.turn_serial != serial or not stanza.attesi:
        return
    loop = asyncio.get_running_loop()
    stanza.deadline = loop.time() + stanza.answer_seconds
    await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    await asyncio.sleep(stanza.answer_seconds)
    if stanza.turn_serial != serial or not stanza.iniziata:
        return
    missing = [stanza.in_words(k) for k in stanza.attesi if k not in stanza.hanno_scritto]
    if not missing:
        return
    stanza.novita.append(f"[Tempo scaduto] Non hanno risposto in tempo: {', '.join(missing)}. "
                         "Decidi tu qualcosa di prudente per loro, oppure vai avanti.")
    voce = {"tipo": "sistema", "autore": "Locanda", "testo": f"Tempo scaduto: il master va avanti senza {', '.join(missing)}."}
    stanza.annota(voce)
    await stanza.trasmetti({"tipo": "voce", "voce": voce})
    stanza.new_turn()
    stanza.salva()
    avvia_in_sottofondo(turno_master(stanza))


# How many of the master's last pages go into a summary made without AI.
FALLBACK_PAGES = 6


def summary_without_ai(stanza: Stanza) -> str:
    """The summary of the session when the master cannot write it.

    No AI: the last pages the master told, as they were, plus the hit points.
    Plain, but enough for the master of the next session to start again.
    """
    pages = [v["testo"].strip() for v in stanza.diario
             if v.get("tipo") == "master" and str(v.get("testo") or "").strip()][-FALLBACK_PAGES:]
    lines = ["Riassunto automatico: il master non ha potuto scriverlo. Ecco gli ultimi momenti raccontati."]
    lines.extend(pages or ["(Nessun racconto salvato in questa sessione.)"])
    states = [f"{p['nome']}: {p.get('pf', '?')} punti ferita su {p.get('pf_max', '?')}"
              for k, p in stanza.personaggi.items() if k in stanza.chi_al_tavolo()]
    if states:
        lines.append("Stato dei personaggi: " + "; ".join(states) + ".")
    return "\n\n".join(lines)


async def chiudi_sessione(stanza: Stanza) -> None:
    """Fine serata: il master scrive il riassunto e la sessione dopo riparte da li'.

    Il riassunto si aggiunge a riassunti.md della campagna; la conversazione
    con il master e il diario ripartono da zero, cosi' la sessione nuova costa
    meno e il master ricorda la storia grazie ai riassunti.
    """
    # Se il master sta aspettando un dado, il turno si interrompe: altrimenti
    # terrebbe occupato il turno per sempre e la sessione non si chiuderebbe.
    stanza.annulla_tiro()
    await finish_bot_test(stanza, "sessione chiusa")
    async with stanza.turno_master:
        if not stanza.iniziata:
            # Nessuno ha giocato (il master non ha mai aperto la storia): non c'e'
            # niente da riassumere e la sessione non conta. Si salva e basta, e la
            # prossima volta si riparte dalla stessa sessione.
            stanza.partecipanti, stanza.giocatori_attesi = [], None
            stanza.salva()
            await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
            await stanza.trasmetti({"tipo": "sessione_chiusa", "sessione": stanza.sessione,
                                    "conclusa": stanza.conclusa, "costo": 0, "giocata": False})
            return
        await imposta_al_lavoro(stanza, True)
        try:
            claude = master_di(stanza)
            testo = await claude.riassunto(stanza) if claude is not None else ""
        except Exception:
            # The evening must close anyway: a summary made by the code, from the
            # last pages of the story, so the next session still knows where it was.
            log.exception("Il master non ha scritto il riassunto")
            testo = summary_without_ai(stanza)
            voce = {"tipo": "sistema", "autore": "Locanda",
                    "testo": "Il master non riesce a scrivere il riassunto: la Locanda salva gli ultimi "
                             "momenti della storia e chiude la sessione."}
            stanza.annota(voce)
            await stanza.trasmetti({"tipo": "voce", "voce": voce})
        campagne.aggiungi_riassunto(
            stanza.campagna, stanza.sessione, testo or "Sessione chiusa senza riassunto del master.")
        # The comic of the evening, from the log of the session: edited by the
        # cheap model with Claude, made by the code alone otherwise.
        comic_address = None
        try:
            page = await evening_comic.build(stanza, claude, MODELLI["economico"] if claude is not None else None)
            if page["pannelli"]:
                comic_address = evening_comic.save(page)
        except Exception:
            log.exception("Il fumetto della serata non e' stato salvato")
        stanza.scene_log = []
        # Il costo della serata va in costi.md, poi il contatore riparte da zero.
        costo = round(stanza.costi["dollari"], 4)
        caratteri_voce = stanza.costi.get("caratteri_voce", 0)
        bill = {"costo_ritratti": round(stanza.costi.get("dollari_ritratti", 0.0), 4),
                "ritratti": stanza.costi.get("ritratti", 0),
                "costo_ascolto": round(stanza.costi.get("dollari_ascolto", 0.0), 4),
                "ascolti": stanza.costi.get("ascolti", 0),
                "costo_scene": round(stanza.costi.get("dollari_scene", 0.0), 4),
                "costo_voce": round(stanza.costi.get("dollari_voce", 0.0), 4),
                "scene": stanza.costi.get("scene", 0),
                "fumetto": comic_address}
        campagne.registra_costo_serata(stanza.campagna, stanza.sessione, stanza.master, stanza.costi)
        stanza.costi = costi_vuoti()
        stanza.sessione += 1
        stanza.storia, stanza.novita, stanza.diario = [], [], []
        stanza.new_turn()
        # The teams stay the same, but they say again they are ready and get a new captain.
        for team in stanza.teams:
            team["pronta"], team["capogruppo"] = False, None
        # La prossima sessione riparte dalla scelta dei giocatori e da "Inizia".
        stanza.partecipanti, stanza.iniziata, stanza.fine_in_arrivo = [], False, None
        if testo:
            stanza.annota({"tipo": "master", "autore": "Master", "testo": testo})
        fine = ("L'avventura e' conclusa. Grazie per aver giocato!" if stanza.conclusa
                else f"Sessione chiusa e salvata. Alla prossima: sessione {stanza.sessione}.")
        stanza.annota({"tipo": "sistema", "autore": "Locanda", "testo": fine})
        stanza.salva()
        await imposta_al_lavoro(stanza, False)
        await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
        # Gli schermi tornano alla pagina iniziale: la serata e' finita.
        await stanza.trasmetti({"tipo": "sessione_chiusa", "sessione": stanza.sessione,
                                "conclusa": stanza.conclusa, "costo": costo, "giocata": True,
                                "caratteri_voce": caratteri_voce, **bill})


async def write_prologue(stanza: Stanza) -> None:
    """The master writes the story told before the characters, once per campaign.

    Only when it is needed (first session, not started yet), missing, and
    Claude is there. With the human master we still use Claude: it is a single
    short text, and the human master can read it aloud too.
    """
    if (claude_for(stanza) is None or stanza.prologue_writing or not prologue.still_to_tell(stanza)
            or prologue.read(stanza.campagna)):
        return
    stanza.prologue_writing = True
    await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    try:
        model = MODELLI["economico"] if stanza.master == "economico" else MODELLI["pieno"]
        story = campagne.leggi_testo(stanza.campagna, "campagna.md")[:12000]
        answer = await master.risposta_json(stanza, model, prologue.INSTRUCTIONS, story, prologue.SCHEMA,
                                            max_tokens=4000)
        text = str(answer.get("presentazione", "")).strip()
        if text:
            prologue.save(stanza.campagna, text)
    except Exception:
        # Without the story the phones simply go straight to the characters.
        log.exception("Il master non ha scritto la presentazione della storia")
    finally:
        stanza.prologue_writing = False
    stanza.salva()
    await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})


async def imposta_al_lavoro(stanza: Stanza, attivo: bool) -> None:
    stanza.master_al_lavoro = attivo
    await stanza.trasmetti({"tipo": "master", "al_lavoro": attivo})
