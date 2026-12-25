"""The page of the factory, /viandante, and its API.

All of it is behind the password of the server that includes it. The routes are
"async def" on purpose: they run one at a time in the event loop, so they never
write a file together (see archive.py).
"""

import logging
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.viandante import archive, bridge, painter, questions, rules
from app.viandante.bridge import FactoryError

STATIC = Path(__file__).resolve().parent / "static"
log = logging.getLogger("locanda.viandante")


class Picture(BaseModel):
    tipo: str
    dati: str


class Subject(BaseModel):
    name: str
    description: str
    kind: str = ""
    tags: list[str] = []


class Starter(BaseModel):
    name: str


class Part(BaseModel):
    label: str
    words: str


class Paint(BaseModel):
    parts: list[str] = Field(default=[], max_length=12)
    count: int = 1
    correct: str = ""
    note: str = ""
    gesture: bool = False  # the note says how the body must be, not what to retouch


class Upload(BaseModel):
    part: str
    image: Picture


class Aside(BaseModel):
    aside: bool


class Mark(BaseModel):
    name: str
    x: float = 0
    y: float = 0
    r: float = 0
    remove: bool = False


class Style(BaseModel):
    text: str
    subject: str = ""  # the picture that is the model of the style, if any
    version: str = ""


class Limit(BaseModel):
    limit: float


class Answer(BaseModel):
    topic: str
    question: str
    answer: str


class Question(BaseModel):
    topic: str
    question: str


class Inventing(BaseModel):
    kind: str
    answers: list[Answer] = Field(default=[], max_length=questions.MAX_ANSWERS)
    seen: list[str] = Field(default=[], max_length=300)
    again: Question | None = None  # only new ideas for this question


async def _answer_errors():
    """What goes wrong on purpose in the factory, as an answer the page can show."""
    try:
        yield
    except FactoryError as error:
        raise HTTPException(409, str(error)) from error
    except LookupError as error:
        raise HTTPException(404, str(error)) from error


def build(background: Callable[[Awaitable], None], read_image: Callable[[Picture | None], bytes | None],
          claude: Callable[[], object | None], empty_bill: Callable[[], dict], economic_model: str) -> APIRouter:
    router = APIRouter()
    api = APIRouter(prefix="/api/viandante", dependencies=[Depends(_answer_errors)])

    # The browser asks each time if the page changed: after an update a phone sees the new one.
    fresh = {"Cache-Control": "no-cache"}

    @router.get("/viandante")
    def factory_page():
        return FileResponse(STATIC / "factory.html", headers=fresh)

    @router.get("/viandante/static/{name}")
    def factory_static(name: str):
        found = STATIC / name
        # A name with no path in it, and a file that is there: nothing else leaves the folder.
        if found.parent != STATIC or not found.is_file():
            raise HTTPException(404, "File non trovato")
        return FileResponse(found, headers=fresh)

    def words() -> questions.Ask | None:
        """Claude for the small jobs of writing, if there is one, on the bill of the factory."""
        return bridge.writer(claude(), empty_bill, economic_model, lambda dollars: archive.spend(dollars * archive.MARGIN))

    def state() -> dict:
        data = archive.factory()
        return {"possible": bridge.can_paint(), "limit": data["limit"], "left": archive.left(),
                "style": data["style"], "styles": data["styles"], "starters": archive.starters(),
                "costs": {kind: archive.cost(kind) for kind in rules.KINDS}, "ground_line": rules.GROUND_LINE,
                "subjects": [archive.with_flags(s) for s in archive.subjects()]}

    @api.get("")
    async def factory_state():
        return state()

    @api.get("/catalogo")
    async def factory_catalogue():
        """The pictures in use, for a program: see "about" inside."""
        return archive.catalogue()

    @api.get("/pacchetto")
    async def factory_package():
        return Response(archive.package(), media_type="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="viandante.zip"'})

    @api.put("/stile")
    async def change_style(style: Style):
        archive.set_style(style.text, {"subject": style.subject, "version": style.version} if style.version else None)
        return state()

    @api.put("/limite")
    async def change_limit(limit: Limit):
        archive.set_limit(limit.limit)
        return state()

    @api.post("/domande")
    async def more_questions(wanted: Inventing):
        """Questions that fit the answers so far. Empty without Claude: the page has its own."""
        data = wanted.model_dump()
        return {"questions": await questions.more(data["kind"], data["answers"], data["seen"], data["again"], words())}

    @api.post("/descrizione")
    async def describe(wanted: Inventing):
        return await questions.describe(wanted.kind, wanted.model_dump()["answers"], words())

    @api.post("/soggetti")
    async def new_subject(subject: Subject):
        return {"key": archive.create(subject.name, subject.kind, subject.description, subject.tags)["key"]}

    @api.post("/pronti")
    async def use_starter(starter: Starter):
        return {"key": archive.start_with(starter.name)["key"]}

    @api.put("/soggetti/{key}")
    async def edit_subject(key: str, subject: Subject):
        archive.edit(key, subject.name, subject.description, subject.tags)
        return state()

    @api.delete("/soggetti/{key}")
    async def remove_subject(key: str):
        archive.remove(key)
        return state()

    @api.post("/soggetti/{key}/pose")
    async def new_part(key: str, part: Part):
        archive.add_part(key, part.label, part.words)
        return state()

    @api.post("/soggetti/{key}/dipingi")
    async def paint(key: str, wanted: Paint):
        painter.ask(key, wanted.parts, wanted.count, background, wanted.correct, wanted.note, wanted.gesture)
        return state()

    @api.post("/soggetti/{key}/carica")
    async def upload(key: str, wanted: Upload):
        image = read_image(wanted.image)
        await painter.upload(key, wanted.part, image, wanted.image.tipo)
        return state()

    @api.post("/soggetti/{key}/{version}/usa")
    async def use(key: str, version: str):
        archive.use(key, version)
        return state()

    @api.post("/soggetti/{key}/{version}/da-parte")
    async def set_aside(key: str, version: str, wanted: Aside):
        archive.set_aside(key, version, wanted.aside)
        return state()

    @api.post("/soggetti/{key}/{version}/punto")
    async def mark(key: str, version: str, point: Mark):
        archive.mark(key, version, point.name, None if point.remove else point.model_dump())
        return state()

    # A version never changes: the browser can keep it.
    forever = {"Cache-Control": "private, max-age=31536000, immutable"}

    @api.get("/immagini/{key}/{version}.webp")
    async def ready_image(key: str, version: str):
        return FileResponse(archive.ready(key, version), headers=forever)

    @api.get("/immagini/{key}/{version}/originale")
    async def original_image(key: str, version: str):
        return FileResponse(archive.original(key, version), headers=forever)

    router.include_router(api)
    try:
        archive.recover()
    except Exception:
        # A damaged file of the factory must never stop the rest from starting.
        log.exception("Fabbrica del viandante: l'archivio non si legge")
    return router
