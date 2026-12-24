"""The doors of the Bottega dei Volti (app/face_shop.py).

/bottega and /api/botteghe are for the host, behind the password; /bottega/CODE
and /api/bottega/CODE are for the guests, who only need the code. All the API
routes are "async def" on purpose: they run one at a time in the event loop, so
they never write a session together.
"""

from collections.abc import Awaitable, Callable
from pathlib import Path
from types import SimpleNamespace

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app import face_people, face_shop, portraits, rete, seasons
from app.personal_routes import Picture

STATIC = Path(__file__).resolve().parent / "static"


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
    image: Picture | None = None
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


def face_file(code: str, portrait: str) -> FileResponse:
    found = face_shop.image_file(code, portrait)
    if found is None:
        raise HTTPException(404, "Ritratto non trovato")
    # A portrait never changes: the browser can keep it.
    return FileResponse(found, headers={"Cache-Control": "private, max-age=86400"})


def build(claude: Callable[[], object | None], background: Callable[[Awaitable], None],
          read_image: Callable[[Picture | None], bytes | None], qr: Callable[[str], Response],
          empty_bill: Callable[[], dict], economic_model: str) -> APIRouter:
    """The routes, for whichever server includes them (as in app/personal_routes.py)."""
    router = APIRouter()

    @router.get("/bottega")
    def face_shop_host_page():
        """The Bottega dei Volti (see app/face_shop.py), for whoever runs the evening."""
        return FileResponse(STATIC / "bottega.html")

    @router.get("/bottega/{code}")
    def face_shop_page(code: str):
        """One session of the shop, for the guests: its code is the only key."""
        return FileResponse(STATIC / "bottega-ritratto.html", headers={"Referrer-Policy": "no-referrer"})

    def claude_for_shop(code: str):
        """Claude's small jobs for the shop, with the economic model, on the bill of the session."""
        master = claude()
        if master is None:
            return None

        async def ask(instructions: str, request: str, schema: dict) -> dict:
            bill = SimpleNamespace(costi=empty_bill(), codice="bottega")
            try:
                return await master.risposta_json(bill, economic_model, instructions, request, schema,
                                                  max_tokens=4000, effort="low")
            finally:
                face_shop.add_cost(code, bill.costi["dollari"])
        return ask

    @router.get("/api/botteghe")
    async def face_shops():
        return {"theme": seasons.default_theme(),
                "possible": portraits.api_key() is not None, "claude": claude() is not None,
                "default_limit": face_shop.DEFAULT_LIMIT, "max_limit": face_shop.MAX_LIMIT,
                "sessions": [face_shop.for_host(s) for s in face_shop.sessions()]}

    @router.post("/api/botteghe")
    async def new_face_shop(request: NewFaceShop):
        return face_shop.for_host(face_shop.create(request.name, request.limit))

    @router.post("/api/botteghe/{code}")
    async def open_or_close_face_shop(code: str, request: FaceShopState):
        face_shop_or_404(code)
        return face_shop.for_host(face_shop.set_open(code, request.open))

    @router.get("/api/botteghe/{code}/qr")
    async def face_shop_qr(code: str, request: Request):
        """The QR of one session. Unlike the one of the TV, it has no key of the Locanda in it."""
        face_shop_or_404(code)
        return qr(rete.indirizzo_per_telefono(request.url.hostname, request.url.port,
                                                       f"/bottega/{code}", request.url.scheme))

    @router.get("/api/botteghe/{code}/ritratti")
    async def whole_face_wall(code: str):
        return {"portraits": face_shop.whole_wall(face_shop_or_404(code))}

    @router.get("/api/botteghe/{code}/ritratti/{portrait}")
    async def face_image_for_host(code: str, portrait: str):
        face_shop_or_404(code)
        return face_file(code, portrait)

    @router.delete("/api/botteghe/{code}/{portrait}")
    async def remove_face(code: str, portrait: str):
        try:
            face_shop.remove(code, portrait)
        except LookupError as error:
            raise HTTPException(404, str(error)) from error
        return {"removed": portrait}

    @router.get("/api/bottega/{code}")
    async def face_shop_status(code: str, request: Request):
        session = face_shop_or_404(code)
        device = request.cookies.get(FACE_COOKIE)
        person = face_people.current(device)
        return {"theme": seasons.default_theme(), "person": person, "people": face_people.on_device(device),
                **face_shop.for_guests(session, person and person["id"])}

    @router.post("/api/bottega/{code}/persona")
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

    @router.post("/api/bottega/{code}/persona/nome")
    async def rename_face_person(code: str, new: NewName, request: Request):
        face_shop_or_404(code)
        person = face_person(request)
        try:
            old = face_people.rename(person["id"], new.name)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        face_shop.rename_person(person["id"], old, face_people.clean(new.name))
        return face_person(request)

    @router.get("/api/bottega/{code}/domanda")
    async def first_face_question(code: str):
        face_shop_or_404(code)
        return face_shop.first_question()

    @router.post("/api/bottega/{code}/domande")
    async def next_face_questions(code: str, answers: FaceAnswers):
        session = face_shop_or_404(code)
        # Claude costs too, if little: closed or out of money, only the ready-made ideas.
        ask = claude_for_shop(code) if session["open"] and face_shop.portraits_left(session) else None
        return {"questions": await face_shop.next_questions(answers.role.strip()[:120], ask)}

    @router.post("/api/bottega/{code}/ritratti")
    async def ask_for_face(code: str, request: FaceRequest, http: Request):
        """Starts a portrait and answers at once: the phone then looks at the wall until it is ready.

        Drawing takes up to a minute: a request open that long would be lost whenever a
        phone goes dark, while the wall is still there when it wakes up."""
        face_shop_or_404(code)
        person = face_person(http)
        if request.source not in face_shop.SOURCES:
            raise HTTPException(422, "Partenza sconosciuta.")
        image = read_image(request.image) if request.source != "zero" else None
        if request.source != "zero" and image is None:
            raise HTTPException(422, "Manca l'immagine da cui partire.")
        name = face_people.clean(request.name) or person["name"]
        try:
            key = face_shop.start(code, name, request.source, person["id"], request.replaces)
        except portraits.PortraitError as error:
            raise HTTPException(409, str(error)) from error
        answers = {k: " ".join(v.split())[:120] for k, v in request.answers.model_dump().items()}
        background(face_shop.draw(code, key, name, request.source, answers, image,
                                           request.image.tipo if image else "", claude_for_shop(code)))
        return {"id": key}

    @router.get("/api/bottega/{code}/ritratti/{portrait}")
    async def face_image(code: str, portrait: str, request: Request):
        """A portrait, for its owner only."""
        face_shop_or_404(code)
        person = face_people.current(request.cookies.get(FACE_COOKIE))
        try:
            return face_file(face_shop.find(code, portrait, person and person["id"]), portrait)
        except LookupError as error:
            raise HTTPException(404, str(error)) from error

    @router.post("/api/bottega/{code}/ritratti/{portrait}/nome")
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

    @router.post("/api/bottega/{code}/ritratti/{portrait}/bozza")
    async def draft_face(code: str, portrait: str, where: FaceDraft, request: Request):
        """Out of the gallery and into the drafts, or back."""
        face_shop_or_404(code)
        try:
            face_shop.change(code, portrait, face_person(request)["id"], draft=where.draft)
        except LookupError as error:
            raise HTTPException(404, str(error)) from error
        return {"draft": where.draft}

    @router.post("/api/bottega/{code}/ritratti/{portrait}/mio")
    async def claim_face(code: str, portrait: str, request: Request):
        face_shop_or_404(code)
        try:
            face_shop.claim(code, portrait, face_person(request)["id"])
        except LookupError as error:
            raise HTTPException(404, str(error)) from error
        return {"claimed": portrait}

    return router
