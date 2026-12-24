"""The portrait shops alone, without the Locanda: a server small enough to live online.

    uvicorn app.shops:app --host 0.0.0.0 --port 8080 --proxy-headers

It opens the Bottega dei Volti (/bottega), the personal shops (/di/NAME) and
their management (/gestione, /personali). No campaigns, no rooms, no WebSocket.
The routes are the same as in app/main.py: a change to the shops reaches both.

Two things to know:
- it does not start without LOCANDA_PAROLA_DORDINE. At home an open Locanda is a
  choice; here anybody on the internet could open a session and spend our keys;
- LOCANDA_CAMPAGNE says where the data are, and on a server it must be a disk that
  survives a restart. Never run this and the Locanda on the same folder: the
  shops write one request at a time only inside a single process.
"""

import logging

from dotenv import load_dotenv

# Before the imports of app: they read their settings when they are loaded.
load_dotenv()

from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from app import accesso, face_routes, personal_routes, web
from app.master import MODELLI, crea_master
from app.stanze import costi_vuoti

if not accesso.attivo():
    raise RuntimeError("Manca LOCANDA_PAROLA_DORDINE: senza, chiunque potrebbe usare le vostre chiavi.")

logging.basicConfig(level=logging.INFO)
app = FastAPI(title="Le botteghe della Locanda")
web.install(app)
web.recover_shops()
master = crea_master()


@app.get("/")
def front_door():
    return RedirectResponse("/gestione", status_code=303)


app.include_router(face_routes.build(
    claude=lambda: master, background=web.avvia_in_sottofondo, read_image=web.image_given,
    qr=web.immagine_qr, empty_bill=costi_vuoti, economic_model=MODELLI["economico"]))
app.include_router(personal_routes.build(
    claude=lambda: master, background=web.avvia_in_sottofondo, read_image=web.image_given,
    empty_bill=costi_vuoti, economic_model=MODELLI["economico"], with_locanda=False))
