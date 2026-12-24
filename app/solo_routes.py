"""The doors of the solo game (app/solo_game.py).

- /solo and /api/solo-serate are for the keeper, behind the password of the Locanda:
  an evening is opened there, with its QR and its limit.
- /solo/CODE and /api/solo/CODE are for the players: the code opens that evening and
  nothing else, and the cookie of the device opens only the games started on it.
"""

import asyncio
import json
import logging
import secrets
from collections.abc import Awaitable, Callable
from pathlib import Path
from types import SimpleNamespace

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app import portraits, rete, solo_game, solo_master, solo_store

STATIC = Path(__file__).resolve().parent / "static"
PIERALDO = solo_game.FOLDER.parent / "pieraldo"
COOKIE = "solo_dispositivo"
log = logging.getLogger("locanda.solo")

# The faces of the page. Andiboh's portrait is not ready yet: whoever has one puts it in
# campagne/_solo/andiboh.png (or .jpg, .webp), or for everybody in esempi/solo/.
FACES = {"viandante": PIERALDO / "master.jpg", "locandiere": PIERALDO / "master-locandiere.jpg"}

# How long a player waits for Claude before the written story, and what is set aside for
# one call: the most it can cost, with every token of the answer used.
SECONDS = {"economico": 20, "pieno": 40}
RESERVE = {"economico": 0.005, "pieno": 0.09}
MAX_TOKENS = 3000


class NewSession(BaseModel):
    name: str = ""
    limit: float = Field(solo_store.DEFAULT_LIMIT, gt=0)
    master: str = Field("economico", pattern="^(economico|pieno)$")


class SessionState(BaseModel):
    open: bool


class NewGame(BaseModel):
    player: str


class Move(BaseModel):
    step: int
    choice: int | None = None
    words: str = ""


class Roll(BaseModel):
    step: int


def build(claude: Callable[[], object | None], background: Callable[[Awaitable], None],
          qr: Callable[[str], Response], empty_bill: Callable[[], dict], models: dict[str, str]) -> APIRouter:
    """The routes. What they need from app/main.py is handed over here (as in app/face_routes.py)."""
    router = APIRouter()

    def ask_for(code: str, master_kind: str) -> solo_master.Ask:
        """Claude, on the bill of the evening. None as an answer: no key, no money, no time."""
        async def ask(instructions: str, request: dict, schema: dict) -> dict | None:
            master, reserve = claude(), RESERVE[master_kind]
            if master is None or not solo_store.reserve(code, reserve):
                return None
            bill = SimpleNamespace(costi=empty_bill(), codice="solo")
            spent = 0.0
            try:
                answer = await asyncio.wait_for(master.risposta_json(
                    bill, models[master_kind], instructions, json.dumps(request, ensure_ascii=False), schema,
                    max_tokens=MAX_TOKENS, effort="low"), SECONDS[master_kind])
                return answer
            except TimeoutError:
                # The answer is lost but may be paid all the same: nothing goes back.
                log.warning("Solo: il master ci mette troppo, continua la storia scritta")
                spent = reserve
                return None
            finally:
                solo_store.give_back(code, reserve - max(spent, bill.costi["dollari"]))
        return ask

    def session_or_404(code: str) -> dict:
        try:
            return solo_store.session(code)
        except LookupError as error:
            raise HTTPException(404, str(error)) from error

    def work(code: str, key: str) -> None:
        background(solo_master.advance(key, ask_for(code, solo_store.session(code)["master"])))

    # The keeper -------------------------------------------------------------------

    @router.get("/solo")
    async def keeper_page():
        return FileResponse(STATIC / "solo-serate.html")

    def everything() -> dict:
        return {"claude": claude() is not None, "default_limit": solo_store.DEFAULT_LIMIT,
                "max_limit": solo_store.MAX_LIMIT, "sessions": solo_store.sessions()}

    @router.get("/api/solo-serate")
    async def all_sessions():
        return everything()

    @router.post("/api/solo-serate")
    async def new_session(request: NewSession):
        solo_store.create_session(request.name, request.limit, request.master)
        return everything()

    @router.post("/api/solo-serate/{code}")
    async def open_or_close(code: str, request: SessionState):
        session_or_404(code)
        solo_store.set_open(code, request.open)
        return everything()

    @router.get("/api/solo-serate/{code}/qr")
    async def session_qr(code: str, request: Request):
        session_or_404(code)
        return qr(rete.indirizzo_per_telefono(request.url.hostname, request.url.port, f"/solo/{code}",
                                              request.url.scheme))

    # The players ------------------------------------------------------------------

    @router.get("/solo/{code}")
    async def player_page(code: str):
        return FileResponse(STATIC / "solo.html", headers={"Referrer-Policy": "no-referrer"})

    @router.get("/api/solo/{code}")
    async def welcome(code: str, request: Request):
        session, chapter, hero = session_or_404(code), solo_game.load_chapter(), solo_game.load_hero()
        return {"open": bool(session["open"]), "title": chapter["title"], "tagline": chapter["tagline"],
                "hero": {"name": hero["nome"], "line": hero["frase"], "description": hero["descrizione"],
                         "face": hero_face() is not None},
                "games": solo_store.games_of(code, request.cookies.get(COOKIE))}

    def hero_face() -> Path | None:
        return next((f for folder in (solo_store.root(), solo_game.FOLDER) for f in sorted(folder.glob("andiboh.*"))
                     if f.suffix in portraits.PORTRAIT_TYPES), None)

    @router.get("/api/solo/{code}/volti/{who}")
    async def face(code: str, who: str):
        session_or_404(code)
        found = hero_face() if who == "andiboh" else FACES.get(who)
        if found is None:
            raise HTTPException(404, "Volto non trovato.")
        return FileResponse(found, headers={"Cache-Control": "private, max-age=600"})

    @router.post("/api/solo/{code}/partite")
    async def new_game(code: str, new: NewGame, request: Request, response: Response):
        if not session_or_404(code)["open"]:
            raise HTTPException(409, "La serata è chiusa: si possono solo finire le partite già cominciate.")
        player = " ".join(new.player.split())[:30]
        if not player:
            raise HTTPException(422, "Scrivi il tuo nome.")
        device = request.cookies.get(COOKIE)
        if not solo_store.device_ok(device):
            device = secrets.token_hex(16)
        try:
            key = solo_store.create_game(code, device, solo_game.new_game(player, solo_game.load_chapter(), solo_game.load_hero()))
        except ValueError as error:
            raise HTTPException(409, str(error)) from error
        response.set_cookie(COOKIE, device, max_age=400 * 24 * 3600, path="/api/solo/", httponly=True,
                            samesite="lax", secure=request.url.scheme == "https")
        return {"id": key}

    async def mine(code: str, key: str, request: Request) -> str:
        """Only the games started on this device."""
        if not solo_store.belongs(key, code, request.cookies.get(COOKIE)):
            raise HTTPException(404, "Partita non trovata.")
        return key

    def shown(game: dict) -> dict:
        return solo_game.view(game, solo_game.load_chapter(game["chapter"]))

    @router.get("/api/solo/{code}/partite/{key}")
    async def look(code: str, key: str = Depends(mine)):
        game = solo_store.load(key)
        if game["phase"] in (solo_game.JUDGING, solo_game.TELLING):
            work(code, key)   # does nothing if somebody is already at it; picks it up after a restart
        return shown(game)

    async def play(code: str, key: str, move: Callable[[dict, dict], None]) -> dict:
        game = solo_store.load(key)
        try:
            move(game, solo_game.load_chapter(game["chapter"]))
        except ValueError as error:
            raise HTTPException(409, str(error)) from error
        solo_store.save(key, game)
        work(code, key)
        return shown(game)

    @router.post("/api/solo/{code}/partite/{key}/azione")
    async def act(code: str, move: Move, key: str = Depends(mine)):
        return await play(code, key, lambda game, chapter: solo_game.choose(game, chapter, move.step, move.choice, move.words))

    @router.post("/api/solo/{code}/partite/{key}/tiro")
    async def throw(code: str, move: Roll, key: str = Depends(mine)):
        return await play(code, key, lambda game, chapter: solo_game.roll(game, chapter, move.step))

    return router
