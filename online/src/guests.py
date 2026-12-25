"""The doors of the Bottega dei Volti, online: the same addresses and answers as
app/face_routes.py, so the pages are the same files.

/bottega and /api/botteghe are for the host, behind Cloudflare Access (worker.py);
/bottega/CODE and /api/bottega/CODE are for the guests, who only need the code.
"""

import asyncio
import io
import re
import secrets
from datetime import datetime

import segno
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from app import face_ideas as ideas
from app import seasons
from app.portrait_words import REFERENCE_DRAWING, REFERENCE_FACE, prompt
from archive import Archive
from work import Picture, checked, claude, draw, give_up, portrait_cost, portraits_left, setting, tidy
from workers import wait_until

router = APIRouter()
COOKIE = "bottega_dispositivo"
MAX_NAME = 40
MAX_PEOPLE = 60   # on one device: a tablet at a big party


class NewSession(BaseModel):
    name: str = ""
    limit: float = ideas.DEFAULT_LIMIT


class SessionState(BaseModel):
    open: bool


class Answers(BaseModel):
    role: str = ""
    mood: str = ""
    detail: str = ""


class PortraitOrder(BaseModel):
    name: str = ""
    source: str = "zero"
    image: Picture | None = None
    answers: Answers = Answers()
    replaces: str = ""  # the portrait being made again: it goes to the drafts


class Draft(BaseModel):
    draft: bool


class Person(BaseModel):
    """Who uses the device now: a name to say, or the id of somebody already known there."""
    name: str = ""
    id: str = ""


class NewName(BaseModel):
    name: str


class Session:
    """One evening, read at the beginning of a request."""

    def __init__(self, env, row: dict):
        self.env, self.row, self.code, self.archive = env, row, row["code"], Archive(env)

    @property
    def left(self) -> int:
        return portraits_left(self.env, self.row["spending_limit"], self.row["spent"])

    @property
    def possible(self) -> bool:
        return bool(setting(self.env, "DRAW_SECRET"))

    def ask(self):
        """Claude's small jobs, on the bill of the evening."""
        async def pay(amount: float) -> None:
            await self.archive.call("add_session_cost", session_code=self.code, amount=amount)
        return claude(self.env, pay)

    def for_host(self, ready: int) -> dict:
        return {"code": self.code, "name": self.row["name"], "open": self.row["open"],
                "created": int(datetime.fromisoformat(self.row["created"]).timestamp()),
                "limit": self.row["spending_limit"], "spent": self.row["spent"], "ready": ready, "left": self.left}


async def evening(code: str, request: Request) -> Session:
    env = request.scope["env"]
    found = await Archive(env).rows("sessions", code=f"eq.{code}") if re.fullmatch(r"[0-9a-f]{16}", code) else []
    if not found:
        raise HTTPException(404, "Bottega non trovata.")
    return Session(env, found[0])


def digits(portrait: str) -> str:
    if not re.fullmatch(r"[0-9]{1,18}", portrait):
        raise HTTPException(404, "Ritratto non trovato.")
    return portrait


def wall(portraits: list[dict]) -> list[dict]:
    return [{**{key: p[key] for key in ("name", "title", "line", "state", "error", "draft")}, "id": str(p["id"])}
            for p in portraits]


# The host ----------------------------------------------------------------------------

@router.get("/bottega")
async def host_page():
    return Response(headers={"X-Page": "/pages/bottega.html"})


async def hosted(session: Session) -> dict:
    ready = await session.archive.rows("guest_portraits", select="id", session=f"eq.{session.code}", state="eq.ready", order="id")
    return session.for_host(len(ready))


@router.get("/api/botteghe")
async def sessions(request: Request):
    env = request.scope["env"]
    archive = Archive(env)
    found, ready = await asyncio.gather(archive.rows("sessions", order="created.desc"),
                                        archive.rows("guest_portraits", select="session", state="eq.ready", order="session,id"))
    return {"theme": seasons.default_theme(), "possible": bool(setting(env, "DRAW_SECRET")),
            "claude": bool(setting(env, "ANTHROPIC_API_KEY")),
            "default_limit": ideas.DEFAULT_LIMIT, "max_limit": ideas.MAX_LIMIT,
            "sessions": [Session(env, s).for_host(sum(r["session"] == s["code"] for r in ready)) for s in found]}


@router.post("/api/botteghe")
async def new_session(new: NewSession, request: Request):
    # The code is the only key of a session on the internet: long and random.
    row = await Archive(request.scope["env"]).insert("sessions", {
        "code": secrets.token_hex(8), "name": new.name.strip()[:60] or "La Bottega dei Volti",
        "spending_limit": max(0.5, min(new.limit, ideas.MAX_LIMIT))})
    return Session(request.scope["env"], row).for_host(0)


@router.post("/api/botteghe/{code}")
async def open_or_close(state: SessionState, session: Session = Depends(evening)):
    session.row = (await session.archive.change("sessions", {"open": state.open}, code=f"eq.{session.code}"))[0]
    return await hosted(session)


@router.get("/api/botteghe/{code}/qr")
async def qr(request: Request, session: Session = Depends(evening)):
    picture = io.BytesIO()
    address = f"{request.url.scheme}://{request.url.netloc}/bottega/{session.code}"
    segno.make(address, error="m").save(picture, kind="svg", scale=10, border=2, dark="#000", light="#fff",
                                        omitsize=True, xmldecl=False)
    return Response(picture.getvalue(), media_type="image/svg+xml")


@router.get("/api/botteghe/{code}/ritratti")
async def whole_wall(session: Session = Depends(evening)):
    portraits = await session.archive.rows("guest_portraits", session=f"eq.{session.code}", order="id.desc")
    await give_up(session.archive, "guest_portraits", portraits, session=f"eq.{session.code}")
    return {"portraits": wall(portraits)}


@router.get("/api/botteghe/{code}/ritratti/{portrait}")
async def image_for_host(portrait: str, session: Session = Depends(evening)):
    return await image_of(session, id=f"eq.{digits(portrait)}", session=f"eq.{session.code}")


@router.delete("/api/botteghe/{code}/{portrait}")
async def remove(portrait: str, session: Session = Depends(evening)):
    gone = await session.archive.delete("guest_portraits", session=f"eq.{session.code}", id=f"eq.{digits(portrait)}")
    if not gone:
        raise HTTPException(404, "Ritratto non trovato.")
    await session.archive.delete_images([gone[0]["file"]])
    return {"removed": portrait}


async def image_of(shop: Session, **which) -> Response:
    found = await shop.archive.rows("guest_portraits", select="file", state="eq.ready", **which)
    if not found:
        raise HTTPException(404, "Ritratto non trovato.")
    return Response(headers={"X-Image": found[0]["file"]})


# The guests -----------------------------------------------------------------------------

async def people_on(session: Session, request: Request) -> tuple[dict | None, list[dict]]:
    """The person using this device now, and everybody who said their name on it."""
    device = request.cookies.get(COOKIE)
    if not device:
        return None, []
    found = await session.archive.rows("devices", code=f"eq.{device}", **{
        "select": "current,device_people(people(id,name))", "device_people.order": "added"})
    if not found:
        return None, []
    people = [known["people"] for known in found[0]["device_people"]]
    return next((p for p in people if p["id"] == found[0]["current"]), None), people


async def person_on(session: Session, request: Request) -> dict:
    """Without a name there is no wall to put a portrait on."""
    person, _ = await people_on(session, request)
    if person is None:
        raise HTTPException(409, "Prima diteci come vi chiamate.")
    return person


@router.get("/bottega/{code}")
async def guest_page(code: str):
    return Response(headers={"X-Page": "/pages/bottega-ritratto.html", "Referrer-Policy": "no-referrer"})


@router.get("/api/bottega/{code}")
async def status(request: Request, session: Session = Depends(evening)):
    person, people = await people_on(session, request)
    mine = []
    if person:
        # The wall of a person is the same at every evening.
        mine = await session.archive.rows("guest_portraits", person=f"eq.{person['id']}", order="id.desc")
        await give_up(session.archive, "guest_portraits", mine, person=f"eq.{person['id']}")
    return {"theme": seasons.default_theme(), "person": person, "people": people, "name": session.row["name"],
            "open": session.row["open"], "left": session.left, "possible": session.possible, "portraits": wall(mine),
            "unclaimed": []}   # only the Locanda has portraits from before people had a wall


@router.post("/api/bottega/{code}/persona")
async def who_is_here(person: Person, request: Request, response: Response, session: Session = Depends(evening)):
    """Somebody says their name, or takes the device back. The device is known by its cookie."""
    device = request.cookies.get(COOKIE) or ""
    if person.id:
        _, people = await people_on(session, request)
        now = next((p for p in people if p["id"] == person.id), None)
        if now is None:
            raise HTTPException(404, "Persona non trovata su questo dispositivo.")
        await session.archive.change("devices", {"current": person.id}, code=f"eq.{device}")
    else:
        if not (name := tidy(person.name, MAX_NAME)):
            raise HTTPException(422, "Scrivete un nome.")
        entered = await session.archive.call("enter_person", device_code=device, new_device=secrets.token_hex(16),
                                             new_person=secrets.token_hex(8), said=name, most_people=MAX_PEOPLE)
        if "refused" in entered:
            raise HTTPException(422, "Su questo dispositivo ci sono già troppi nomi.")
        device, now = entered["device"], {"id": entered["id"], "name": entered["name"]}
    # Set by the server and not by the page: Safari forgets after a week what a page
    # writes by itself. Renewed at every choice; 400 days is the most a browser allows.
    response.set_cookie(COOKIE, device, max_age=400 * 24 * 3600, path="/api/bottega/", httponly=True,
                        samesite="lax", secure=request.url.scheme == "https")
    return now


@router.post("/api/bottega/{code}/persona/nome")
async def rename_person(new: NewName, request: Request, session: Session = Depends(evening)):
    person = await person_on(session, request)
    if not (name := tidy(new.name, MAX_NAME)):
        raise HTTPException(422, "Scrivete un nome.")
    await session.archive.call("rename_person", person_id=person["id"], new_name=name)
    return {"id": person["id"], "name": name}


@router.get("/api/bottega/{code}/domanda")
async def first_question(session: Session = Depends(evening)):
    return ideas.first_question()


@router.post("/api/bottega/{code}/domande")
async def next_questions(answers: Answers, session: Session = Depends(evening)):
    # Claude costs too, if little: closed or out of money, only the ready-made ideas.
    ask = session.ask() if session.row["open"] and session.left else None
    return {"questions": await ideas.next_questions(answers.role.strip()[:120], ask)}


@router.post("/api/bottega/{code}/ritratti")
async def order(new: PortraitOrder, request: Request, session: Session = Depends(evening)):
    """Starts a portrait and answers at once: the phone then looks at the wall until it is ready."""
    person = await person_on(session, request)
    if new.source not in ideas.SOURCES:
        raise HTTPException(422, "Partenza sconosciuta.")
    if not session.possible:
        raise HTTPException(409, "Il pittore non è ancora arrivato: manca la sua chiave sul server.")
    image = checked(new.image, new.source)
    name = tidy(new.name, MAX_NAME) or person["name"]
    started = await session.archive.call(
        "start_guest_portrait", session_code=session.code, person_id=person["id"], name=name, source=new.source,
        replaces=int(digits(new.replaces)) if new.replaces else None, cost=portrait_cost(session.env),
        longest_queue=ideas.MAX_WAITING)
    match started.get("refused"):
        case "closed":
            raise HTTPException(409, "La bottega è chiusa per stasera.")
        case "money":
            raise HTTPException(409, "I colori sono finiti: la bottega ha raggiunto il suo limite di spesa.")
        case "queue":
            raise HTTPException(409, "C'è la fila: aspettate che finisca qualche ritratto e riprovate.")

    async def card_and_prompt() -> tuple[dict, str]:
        if new.source == "disegno":
            # The drawing already says who the character is: no questions, no Claude.
            card = {"title": "Dal disegno alla Locanda", "line": "", "description": ""}
        else:
            card = await ideas.describe({key: tidy(text) for key, text in new.answers.model_dump().items()},
                                        new.source, session.ask())
        reference = {"foto": REFERENCE_FACE, "disegno": REFERENCE_DRAWING}.get(new.source)
        return {"title": card["title"], "line": card["line"]}, prompt(name, card["description"], False, reference)

    ending = {"session_code": session.code, "portrait_id": int(started["id"]), "title": "", "line": ""}
    wait_until(asyncio.ensure_future(draw(session.env, session.archive, "finish_guest_portrait", ending,
                                          f"sessions/{session.code}/{started['id']}", card_and_prompt(), image)))
    return {"id": started["id"]}


@router.get("/api/bottega/{code}/ritratti/{portrait}")
async def image(portrait: str, request: Request, session: Session = Depends(evening)):
    """A portrait, for its owner only."""
    person = await person_on(session, request)
    return await image_of(session, id=f"eq.{digits(portrait)}", person=f"eq.{person['id']}")


async def change(session: Session, request: Request, portrait: str, **changes) -> None:
    """A new name, or in and out of the drafts: only for the owner, whatever the evening of the portrait."""
    person = await person_on(session, request)
    if not await session.archive.change("guest_portraits", changes, id=f"eq.{digits(portrait)}",
                                        person=f"eq.{person['id']}"):
        raise HTTPException(404, "Ritratto non trovato.")


@router.post("/api/bottega/{code}/ritratti/{portrait}/nome")
async def rename(portrait: str, new: NewName, request: Request, session: Session = Depends(evening)):
    if not (name := tidy(new.name, MAX_NAME)):
        raise HTTPException(422, "Scrivete un nome.")
    await change(session, request, portrait, name=name)
    return {"name": name}


@router.post("/api/bottega/{code}/ritratti/{portrait}/bozza")
async def draft(portrait: str, where: Draft, request: Request, session: Session = Depends(evening)):
    """Out of the gallery and into the drafts, or back."""
    await change(session, request, portrait, draft=where.draft)
    return {"draft": where.draft}
