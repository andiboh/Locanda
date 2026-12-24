"""The doors of the personal shops (app/personal_shop.py).

Three of them:
- /di/SHOP and /api/di/SHOP are for the owner. The page itself is empty and open;
  every request for data needs the cookie given in exchange for the password.
- /personali and /api/personali are for the keeper, behind the password of the
  Locanda like everything else.
- OwnAddress: when a request arrives from the internet address of a shop, the rest
  of the Locanda does not exist.
"""

import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from types import SimpleNamespace

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

from app import face_shop, personal_shop, portraits
from app.personal_shop import STYLES

STATIC = Path(__file__).resolve().parent / "static"


class OwnAddress:
    """Lets the internet address of a shop open that shop and nothing else.

    A plain ASGI middleware, not @app.middleware("http"): that one never sees the
    WebSockets, and the rooms of the Locanda live there."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        host = next((v.decode("latin-1") for k, v in scope["headers"] if k == b"host"), "")
        shop = personal_shop.addresses.get(host.split(":")[0].lower().rstrip("."))
        if shop is None:
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            return await send({"type": "websocket.close", "code": 1008})
        path = scope["path"]
        if path == "/":
            return await RedirectResponse(f"/di/{shop}", status_code=302)(scope, receive, send)
        if path.startswith("/static/") or path in (f"/di/{shop}", f"/api/di/{shop}") or path.startswith(
                (f"/di/{shop}/", f"/api/di/{shop}/")):
            return await self.app(scope, receive, send)
        return await JSONResponse({"detail": "Qui non c'è niente."}, status_code=404)(scope, receive, send)


class ShopRequest(BaseModel):
    owner: str = ""
    keeper: str = ""
    password: str
    limit: float = personal_shop.DEFAULT_LIMIT
    address: str = ""
    kind: str = "bottega"


class ShopChange(BaseModel):
    password: str | None = None
    limit: float | None = None
    address: str | None = None
    kind: str | None = None


class ShopDeletion(BaseModel):
    owner: str   # the name, written by hand


class WishAnswer(BaseModel):
    done: bool = True
    reply: str = ""


class Password(BaseModel):
    password: str


class Switch(BaseModel):
    on: bool


class Words(BaseModel):
    text: str


class Verdict(BaseModel):
    verdict: str
    reason: str = ""


class Look(BaseModel):
    name: str | None = None
    motto: str | None = None
    sign: str | None = None
    accent: str | None = None
    palette: str | None = None
    lettering: str | None = None
    frame: str | None = None
    pattern: str | None = None


class Picture(BaseModel):
    tipo: str
    dati: str


class Choice(BaseModel):
    """One question as it was on screen: what was offered and what was touched."""
    question: str = Field(pattern="^(role|mood|detail|style)$")
    offered: list[str] = Field(max_length=12)
    chosen: str = ""
    how: str = Field(pattern="^(choice|outside|own|surprise)$")


class PortraitOrder(BaseModel):
    name: str = ""
    source: str = "zero"
    style: str = ""   # empty: the shop chooses
    image: Picture | None = None
    trail: list[Choice] = Field(default=[], max_length=4)


def tidy(text: str, longest: int = 120) -> str:
    return " ".join(text.split())[:longest]


def build(claude: Callable[[], object | None], background: Callable[[Awaitable], None],
          read_image: Callable[[Picture | None], bytes | None], empty_bill: Callable[[], dict],
          economic_model: str, with_locanda: bool = True) -> APIRouter:
    """The routes. What they need from app/main.py is handed over here, because
    main imports this file and the two cannot import each other. Without the Locanda
    (app/shops.py) the management page hides the doors that lead nowhere."""
    router = APIRouter()

    def ask_for(shop: str):
        """Claude's small jobs, on the monthly bill of the shop. None: no key, or no money left."""
        master = claude()
        if master is None or personal_shop.portraits_left(shop) < 1:
            return None

        async def ask(instructions: str, request: str, schema: dict) -> dict:
            bill = SimpleNamespace(costi=empty_bill(), codice="personale")
            try:
                return await master.risposta_json(bill, economic_model, instructions, request, schema,
                                                  max_tokens=4000, effort="low")
            finally:
                personal_shop.add_cost(shop, "claude", bill.costi["dollari"])
        return ask

    # The owner --------------------------------------------------------------

    def cookie(shop: str) -> str:
        return f"bottega_{shop}"

    async def owner(shop: str, request: Request) -> str:
        """Only who has the key. "async" like all the routes: one at a time (see personal_shop)."""
        try:
            allowed = personal_shop.has_key(shop, request.cookies.get(cookie(shop)))
        except LookupError as error:
            raise HTTPException(404, str(error)) from error
        if not allowed:
            raise HTTPException(401, "Serve la parola segreta.")
        return shop

    async def attempt(work: Callable, *arguments):
        """The errors of the shop, said in the language of HTTP."""
        try:
            return work(*arguments)
        except LookupError as error:
            raise HTTPException(404, str(error)) from error
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @router.get("/di/{shop}")
    async def shop_page(shop: str):
        return FileResponse(STATIC / "personale.html", headers={"Referrer-Policy": "no-referrer"})

    @router.get("/di/{shop}/manifest.webmanifest")
    async def manifest(shop: str):
        """What a phone needs to keep the shop among its apps. Open: it says nothing private."""
        kind = await attempt(personal_shop.kind_of, shop)
        icon = "/static/icone/bottega-personale.png"
        return JSONResponse({"name": "Il mio atelier" if kind == "atelier" else "La mia bottega", "short_name": kind.capitalize(),
                             # Not for the phone but for our own door: the look every place of
                             # this kind starts from, never the one its owner has chosen.
                             "first_look": personal_shop.KINDS[kind]["look"], "lang": "it",
                             "start_url": f"/di/{shop}", "scope": f"/di/{shop}", "display": "standalone",
                             "background_color": "#1d1712", "theme_color": "#1d1712",
                             "icons": [{"src": icon, "sizes": "512x512", "type": "image/png"}]},
                            media_type="application/manifest+json")

    @router.post("/api/di/{shop}/entra")
    async def enter(shop: str, request: Password, http: Request):
        try:
            token = await attempt(personal_shop.enter, shop, request.password)
        except PermissionError as error:
            raise HTTPException(429, str(error)) from error
        if token is None:
            raise HTTPException(401, "Non è questa la parola segreta.")
        answer = JSONResponse({"ok": True})
        answer.set_cookie(cookie(shop), token, max_age=365 * 24 * 3600, httponly=True, samesite="lax",
                          secure=http.url.scheme == "https")
        return answer

    @router.post("/api/di/{shop}/esci")
    async def leave(shop: str = Depends(owner)):
        answer = JSONResponse({"ok": True})
        answer.delete_cookie(cookie(shop))
        return answer

    @router.get("/api/di/{shop}")
    async def status(shop: str = Depends(owner)):
        return {**personal_shop.for_owner(shop), "look_choices": personal_shop.LOOK_CHOICES}

    @router.get("/api/di/{shop}/aspetto.css")
    async def custom_css(shop: str = Depends(owner)):
        return Response(personal_shop.custom_css(shop), media_type="text/css")

    @router.post("/api/di/{shop}/benvenuto")
    async def welcome(request: Switch, shop: str = Depends(owner)):
        personal_shop.welcome(shop, request.on)
        return {"ok": True}

    @router.post("/api/di/{shop}/aspetto")
    async def change_look(request: Look, shop: str = Depends(owner)):
        return personal_shop.set_look(shop, request.model_dump(exclude_none=True))

    @router.get("/api/di/{shop}/domanda")
    async def first_question(shop: str = Depends(owner)):
        return personal_shop.first_question(shop)

    @router.post("/api/di/{shop}/domande")
    async def next_questions(request: Words, shop: str = Depends(owner)):
        return {"questions": await personal_shop.next_questions(shop, tidy(request.text), ask_for(shop))}

    @router.get("/api/di/{shop}/stili")
    async def styles(shop: str = Depends(owner)):
        return personal_shop.style_question(shop)

    @router.post("/api/di/{shop}/ritratti")
    async def order(request: PortraitOrder, shop: str = Depends(owner)):
        """Starts a portrait and answers at once: the page then looks at the wall until it is ready."""
        if request.source not in face_shop.SOURCES:
            raise HTTPException(422, "Partenza sconosciuta.")
        if request.style and request.style not in STYLES:
            raise HTTPException(422, "Stile sconosciuto.")
        image = read_image(request.image) if request.source != "zero" else None
        if request.source != "zero" and image is None:
            raise HTTPException(422, "Manca l'immagine da cui partire.")
        name = tidy(request.name, 40) or "Senza nome"
        style = request.style or personal_shop.choose_style(shop)
        trail = [{"question": c.question, "offered": [tidy(o) for o in c.offered], "chosen": tidy(c.chosen), "how": c.how}
                 for c in request.trail]
        # Taken before the cost of this portrait is set aside: the last one of the
        # month deserves its description too.
        ask = ask_for(shop)
        try:
            key = personal_shop.start(shop, name, request.source, style, trail)
        except portraits.PortraitError as error:
            raise HTTPException(409, str(error)) from error
        answers = {c["question"]: c["chosen"] for c in trail}
        background(personal_shop.draw(shop, key, name, request.source, style, answers, image,
                                      request.image.tipo if image else "", ask))
        return {"id": key}

    @router.get("/api/di/{shop}/ritratti/{portrait}")
    async def image(portrait: str, shop: str = Depends(owner)):
        found = personal_shop.image_file(shop, portrait)
        if found is None:
            raise HTTPException(404, "Ritratto non trovato.")
        # A portrait never changes: the browser can keep it.
        return FileResponse(found, headers={"Cache-Control": "private, max-age=86400"})

    @router.post("/api/di/{shop}/ritratti/{portrait}")
    async def judge(portrait: str, request: Verdict, shop: str = Depends(owner)):
        if await attempt(personal_shop.judge, shop, portrait, request.verdict, request.reason):
            background(personal_shop.learn(shop, ask_for(shop)))
        return {"ok": True}

    @router.delete("/api/di/{shop}/ritratti/{portrait}")
    async def remove(portrait: str, shop: str = Depends(owner)):
        await attempt(personal_shop.remove, shop, portrait)
        return {"ok": True}

    @router.get("/api/di/{shop}/gusti")
    async def tastes(shop: str = Depends(owner)):
        return personal_shop.tastes(shop)

    @router.post("/api/di/{shop}/gusti")
    async def add_taste(request: Words, shop: str = Depends(owner)):
        await attempt(personal_shop.add_taste, shop, request.text)
        return personal_shop.tastes(shop)

    @router.delete("/api/di/{shop}/gusti/{taste}")
    async def remove_taste(taste: int, shop: str = Depends(owner)):
        personal_shop.remove_taste(shop, taste)
        return personal_shop.tastes(shop)

    @router.post("/api/di/{shop}/memoria")
    async def memory(request: Switch, shop: str = Depends(owner)):
        personal_shop.set_learning(shop, request.on)
        return personal_shop.tastes(shop)

    @router.delete("/api/di/{shop}/memoria")
    async def forget(shop: str = Depends(owner)):
        personal_shop.forget(shop)
        return personal_shop.tastes(shop)

    @router.get("/api/di/{shop}/dati")
    async def export(shop: str = Depends(owner)):
        return Response(json.dumps(personal_shop.export(shop), ensure_ascii=False, indent=2), media_type="application/json",
                        headers={"Content-Disposition": 'attachment; filename="i-miei-ricordi.json"'})

    @router.get("/api/di/{shop}/desideri")
    async def wishes(shop: str = Depends(owner)):
        return personal_shop.wishes(shop)

    @router.post("/api/di/{shop}/desideri")
    async def add_wish(request: Words, shop: str = Depends(owner)):
        await attempt(personal_shop.add_wish, shop, request.text)
        return personal_shop.wishes(shop)

    # The keeper ---------------------------------------------------------------

    @router.get("/gestione")
    async def management_page():
        """One page with every door, to keep on a phone or to link from elsewhere."""
        return FileResponse(STATIC / "gestione.html")

    @router.get("/api/gestione")
    async def management():
        places = [personal_shop.for_keeper(shop) for shop in personal_shop.shops()]
        return {"locanda": with_locanda, "open_sessions": sum(s["open"] for s in face_shop.sessions()),
                "places": [{"shop": p["shop"], "title": p["title"], "address": p["address"],
                            "wishes": sum(not w["done"] for w in p["wishes"])} for p in places],
                "missing": [name for name, there in (("la chiave di Google", portraits.api_key()),
                                                     ("la chiave di Claude", claude())) if there is None]}

    @router.get("/personali")
    async def keeper_page():
        return FileResponse(STATIC / "personali.html")

    def everything() -> dict:
        return {"possible": portraits.api_key() is not None, "claude": claude() is not None,
                "default_limit": personal_shop.DEFAULT_LIMIT, "max_limit": personal_shop.MAX_LIMIT,
                "kinds": {kind: k["label"] for kind, k in personal_shop.KINDS.items()},
                "shops": [personal_shop.for_keeper(shop) for shop in personal_shop.shops()]}

    @router.get("/api/personali")
    async def all_shops():
        return everything()

    @router.post("/api/personali")
    async def create(request: ShopRequest):
        await attempt(personal_shop.create, request.owner, request.keeper, request.password, request.limit,
                      request.address, request.kind)
        return everything()

    @router.post("/api/personali/{shop}")
    async def change(shop: str, request: ShopChange):
        await attempt(personal_shop.update, shop, request.password or None, request.limit, request.address,
                      request.kind)
        return everything()

    @router.delete("/api/personali/{shop}")
    async def delete(shop: str, request: ShopDeletion):
        await attempt(personal_shop.delete, shop, request.owner)
        return everything()

    @router.post("/api/personali/{shop}/desideri/{wish}")
    async def answer_wish(shop: str, wish: int, request: WishAnswer):
        await attempt(personal_shop.answer_wish, shop, wish, request.done, request.reply)
        return everything()

    return router
