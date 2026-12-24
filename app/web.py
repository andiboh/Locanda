"""What every server of the Locanda has in common: password, files, images, QR.

There are two servers: the whole Locanda (app/main.py) and the portrait shops
alone (app/shops.py). install() gives both the same door, so a change to the
password can never reach one and miss the other.
"""

import asyncio
import base64
import io
import logging
from pathlib import Path

import segno
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import accesso, face_shop, personal_routes, personal_shop, portraits

STATIC = Path(__file__).resolve().parent / "static"
log = logging.getLogger("locanda")
turni_in_corso: set[asyncio.Task] = set()


def imposta_cookie(risposta: Response, richiesta: Request) -> None:
    risposta.set_cookie(
        accesso.NOME_COOKIE, accesso.gettone(),
        max_age=365 * 24 * 3600,        # un anno: non si riscrive a ogni serata
        httponly=True,                  # il JavaScript della pagina non lo puo' leggere
        samesite="lax",                 # non parte da siti di altri
        secure=richiesta.url.scheme == "https",
    )


class Accesso(BaseModel):
    parola: str


def install(app: FastAPI) -> None:
    """The static files, the password and the internet addresses of the personal shops."""
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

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

    @app.get("/accesso")
    def pagina_accesso():
        return FileResponse(STATIC / "accesso.html")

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

    # Added last, so it is the first to see a request: before the password too.
    app.add_middleware(personal_routes.OwnAddress)


def recover_shops() -> None:
    """At the start: what was being drawn when the server stopped will never arrive."""
    try:
        face_shop.recover()
    except (OSError, ValueError, LookupError):
        # A damaged file of the shop must never stop the Locanda from starting.
        log.exception("Bottega: una sessione salvata non si legge")
    try:
        personal_shop.recover()
    except Exception:
        log.exception("Bottega personale: un archivio salvato non si legge")


class FileCaricato(BaseModel):
    nome: str = ""
    tipo: str
    dati: str  # il contenuto in base64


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


def immagine_qr(indirizzo: str) -> Response:
    qr = segno.make(indirizzo, error="m")
    immagine = io.BytesIO()
    qr.save(immagine, kind="svg", scale=10, border=2, dark="#000", light="#fff", omitsize=True, xmldecl=False)
    return Response(immagine.getvalue(), media_type="image/svg+xml")


def avvia_in_sottofondo(lavoro) -> None:
    """Fa partire un lavoro del master in sottofondo.

    Cosi' il canale di chi l'ha chiesto resta libero mentre Claude pensa.
    Teniamo un riferimento al task, altrimenti Python potrebbe cancellarlo.
    """
    task = asyncio.create_task(lavoro)
    turni_in_corso.add(task)
    task.add_done_callback(turni_in_corso.discard)
