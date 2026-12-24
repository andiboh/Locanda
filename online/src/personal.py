"""The doors of the personal shops, online: the same addresses and answers as
app/personal_routes.py, so the pages are the same files.

Where the Locanda asks a folder on its disk, here every answer comes from the archive
(archive.py); what must happen in one step is a function of the database.
"""

import asyncio
import hmac
import json
import re
import unicodedata

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from app import personal_ideas as ideas
from app.face_ideas import SOURCES
from archive import Archive, ArchiveError
from work import (Picture, checked, claude, draw, give_up, missing, portrait_cost, portraits_left, setting,
                  tidy)
from workers import wait_until

router = APIRouter()
WALL = "id,name,title,line,state,error,verdict"


class ShopRequest(BaseModel):
    owner: str = ""
    keeper: str = ""
    password: str
    limit: float = ideas.DEFAULT_LIMIT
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
    verdict: str = Field(pattern="^(kept|discarded)$")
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


def slug(name: str) -> str:
    """'Maria Chiara' -> 'maria-chiara', with the same rule as the Locanda."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")[:40]


def cookie(shop: str) -> str:
    return f"bottega_{shop}"


class Shop:
    """One place, read at the beginning of a request, with what the request can do on it."""

    def __init__(self, env, row: dict):
        self.env, self.row, self.id, self.archive = env, row, row["id"], Archive(env)

    @property
    def atelier(self) -> bool:
        return self.row["kind"] == "atelier"

    async def rows(self, table: str, **filters) -> list[dict]:
        return await self.archive.rows(table, place=f"eq.{self.id}", **filters)

    async def left(self) -> int:
        return portraits_left(self.env, self.row["monthly_limit"], await self.archive.call("spent", place_id=self.id))

    async def ask(self):
        """Claude's small jobs, on the monthly bill of the shop. None: no key, or no money left."""
        async def pay(amount: float) -> None:
            await self.archive.insert("costs", {"place": self.id, "what": "claude", "amount": amount})
        question = claude(self.env, pay)
        return question if question and await self.left() else None

    async def known_tastes(self) -> list[str]:
        """The taste to use now: none while the memory is off."""
        if not self.row["learning"]:
            return []
        return [t["text"] for t in await self.rows("tastes", select="text", state="neq.refused", order="state.desc,id")]

    async def style_scores(self) -> dict[str, int]:
        if not self.row["learning"]:
            return {}
        scores: dict[str, int] = {}
        for p in await self.rows("portraits", select="style,verdict", style="neq."):
            scores[p["style"]] = scores.get(p["style"], 0) + {"kept": 1, "discarded": -1}.get(p["verdict"], 0)
        return scores


async def find(shop: str, env) -> Shop:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", shop):
        raise HTTPException(404, "Bottega non trovata.")
    found = await Archive(env).rows("places", id=f"eq.{shop}")
    if not found:
        raise HTTPException(404, "Bottega non trovata.")
    return Shop(env, found[0])


async def owner(shop: str, request: Request) -> Shop:
    """Only who has the key."""
    place = await find(shop, request.scope["env"])
    given = request.cookies.get(cookie(shop), "")
    if not hmac.compare_digest(given.encode(), place.row["token"].encode()):
        raise HTTPException(401, "Serve la parola segreta.")
    return place


def portrait_id(portrait: str) -> str:
    if not re.fullmatch(r"[0-9]{1,18}", portrait):
        raise HTTPException(404, "Ritratto non trovato.")
    return portrait


def possible(env) -> bool:
    return bool(setting(env, "DRAW_SECRET"))


# The owner ------------------------------------------------------------------------

@router.get("/di/{shop}")
async def shop_page(shop: str):
    return Response(headers={"X-Page": "/pages/personale.html", "Referrer-Policy": "no-referrer"})


@router.get("/di/{shop}/manifest.webmanifest")
async def manifest(shop: str, request: Request):
    """What a phone needs to keep the shop among its apps. Open: it says nothing private."""
    kind = (await find(shop, request.scope["env"])).row["kind"]
    return JSONResponse({"name": "Il mio atelier" if kind == "atelier" else "La mia bottega", "short_name": kind.capitalize(),
                         # For our own door: the look every place of this kind starts from,
                         # never the one its owner has chosen.
                         "first_look": ideas.KINDS[kind]["look"], "lang": "it",
                         "start_url": f"/di/{shop}", "scope": f"/di/{shop}", "display": "standalone",
                         "background_color": "#1d1712", "theme_color": "#1d1712",
                         "icons": [{"src": "/static/icone/bottega-personale.png", "sizes": "512x512", "type": "image/png"}]},
                        media_type="application/manifest+json")


@router.post("/api/di/{shop}/entra")
async def enter(shop: str, request: Password, http: Request):
    answer = await Archive(http.scope["env"]).call("enter_place", place_id=shop, password=request.password)
    match answer.get("refused"):
        case "place":
            raise HTTPException(404, "Bottega non trovata.")
        case "attempts":
            raise HTTPException(429, "Troppi tentativi: riprova tra dieci minuti.")
        case "password":
            raise HTTPException(401, "Non è questa la parola segreta.")
    response = JSONResponse({"ok": True})
    response.set_cookie(cookie(shop), answer["token"], max_age=365 * 24 * 3600, httponly=True, samesite="lax",
                        secure=http.url.scheme == "https")
    return response


@router.post("/api/di/{shop}/esci")
async def leave(shop: Shop = Depends(owner)):
    answer = JSONResponse({"ok": True})
    answer.delete_cookie(cookie(shop.id))
    return answer


@router.get("/api/di/{shop}")
async def status(shop: Shop = Depends(owner)):
    wall, left = await asyncio.gather(shop.rows("portraits", select=WALL, order="id.desc"), shop.left())
    await give_up(shop.archive, "portraits", wall, place=f"eq.{shop.id}")
    return {**{key: shop.row[key] for key in ("owner", "kind", "keeper", "look", "welcomed", "learning")},
            "left": left, "possible": possible(shop.env), "online": True, "look_choices": ideas.LOOK_CHOICES,
            # As text: the numbers are too long to be trusted to every reader of JSON.
            "portraits": [{**p, "id": str(p["id"])} for p in wall]}


@router.get("/api/di/{shop}/aspetto.css")
async def custom_css(shop: Shop = Depends(owner)):
    return Response(shop.row["custom_css"], media_type="text/css")


async def set_place(shop: Shop, **changes) -> None:
    shop.row = (await shop.archive.change("places", changes, id=f"eq.{shop.id}"))[0]


@router.post("/api/di/{shop}/benvenuto")
async def welcome(request: Switch, shop: Shop = Depends(owner)):
    await set_place(shop, welcomed=True, learning=request.on)
    return {"ok": True}


@router.post("/api/di/{shop}/aspetto")
async def change_look(request: Look, shop: Shop = Depends(owner)):
    look = ideas.redecorated(shop.row["look"], request.model_dump(exclude_none=True))
    await set_place(shop, look=look)
    if shop.row["learning"]:  # colours and shapes say something about taste too
        await shop.archive.insert("look_changes", {"place": shop.id, "look": look})
    return look


@router.get("/api/di/{shop}/domanda")
async def first_question(shop: Shop = Depends(owner)):
    return ideas.first_question(shop.row["ideas"] if shop.row["learning"] else [])


@router.post("/api/di/{shop}/domande")
async def next_questions(request: Words, shop: Shop = Depends(owner)):
    known, ask = await asyncio.gather(shop.known_tastes(), shop.ask())
    return {"questions": await ideas.next_questions(tidy(request.text), known, shop.atelier, ask)}


@router.get("/api/di/{shop}/stili")
async def styles(shop: Shop = Depends(owner)):
    return ideas.style_question(await shop.style_scores())


@router.post("/api/di/{shop}/ritratti")
async def order(request: PortraitOrder, shop: Shop = Depends(owner)):
    """Starts a portrait and answers at once: the page then looks at the wall until it is ready."""
    if request.source not in SOURCES:
        raise HTTPException(422, "Partenza sconosciuta.")
    if request.style and request.style not in ideas.STYLES:
        raise HTTPException(422, "Stile sconosciuto.")
    if not possible(shop.env):
        raise HTTPException(409, "Il pittore non è ancora arrivato: manca la sua chiave sul server.")
    image = checked(request.image, request.source)
    name = tidy(request.name, 40) or "Senza nome"
    style = request.style or ideas.choose_style(await shop.style_scores())
    trail = [{"question": c.question, "offered": [tidy(o) for o in c.offered], "chosen": tidy(c.chosen), "how": c.how}
             for c in request.trail]
    # Taken before the cost of this portrait is set aside: the last one of the month
    # deserves its description too.
    known, ask = await asyncio.gather(shop.known_tastes(), shop.ask())
    started = await shop.archive.call("start_portrait", place_id=shop.id, name=name, source=request.source, style=style,
                                      trail=trail, cost=portrait_cost(shop.env), longest_queue=ideas.MAX_WAITING)
    match started.get("refused"):
        case "money":
            raise HTTPException(409, "I colori di questo mese sono finiti: tornano il primo del mese prossimo.")
        case "queue":
            raise HTTPException(409, "Il pittore ha già le mani piene: aspetta che finisca un ritratto e riprova.")

    async def card_and_prompt() -> tuple[dict, str]:
        if request.source == "disegno":
            # The drawing already says who the character is: no questions, no Claude.
            card = {"title": "Dal tuo disegno", "line": "", "description": ""}
        else:
            card = await ideas.describe({c["question"]: c["chosen"] for c in trail}, request.source, style, known, ask,
                                        shop.atelier)
        return card, ideas.prompt(name, card["description"], request.source, style)

    ending = {"place_id": shop.id, "portrait_id": int(started["id"]), "memory": started["memory"],
              "title": "", "line": "", "description": ""}
    wait_until(asyncio.ensure_future(draw(shop.env, shop.archive, "finish_portrait", ending,
                                          f"places/{shop.id}/{started['id']}", card_and_prompt(), image)))
    return {"id": started["id"]}


@router.get("/api/di/{shop}/ritratti/{portrait}")
async def image(portrait: str, shop: Shop = Depends(owner)):
    found = await shop.rows("portraits", select="file", id=f"eq.{portrait_id(portrait)}", state="eq.ready")
    if not found:
        raise HTTPException(404, "Ritratto non trovato.")
    return Response(headers={"X-Image": found[0]["file"]})


@router.post("/api/di/{shop}/ritratti/{portrait}")
async def judge(portrait: str, request: Verdict, shop: Shop = Depends(owner)):
    lesson = await shop.archive.call("judge_portrait", place_id=shop.id, portrait_id=int(portrait_id(portrait)),
                                     verdict=request.verdict, reason=request.reason.strip()[:120],
                                     lesson_every=ideas.LESSON_EVERY)
    if lesson is None:
        raise HTTPException(404, "Ritratto non trovato.")
    if lesson:
        wait_until(asyncio.ensure_future(learn(shop)))
    return {"ok": True}


async def learn(shop: Shop) -> None:
    """Claude reads the judged portraits and writes the taste again from the start.

    ask_claude never raises, and a lesson lost for another reason will come again."""
    ask, judged, tastes = await asyncio.gather(
        shop.ask(),
        shop.rows("portraits", select="verdict,reason,style,description,choices(question,offered,chosen,how)",
                  verdict="neq.", style="neq.", order="id.desc", limit=ideas.LESSON_PORTRAITS, **{"choices.order": "id"}),
        shop.rows("tastes", select="text,state"))
    if not judged:
        return
    answer = await ideas.ask_claude(ask, ideas.LESSON_INSTRUCTIONS, ideas.lesson_request(judged, tastes), ideas.LESSON_SCHEMA)
    if answer is not None:
        learned, new_ideas = ideas.lesson_learned(answer)
        await shop.archive.call("save_lesson", place_id=shop.id, seen_memory=shop.row["memory"], new_tastes=learned,
                                new_ideas=new_ideas)


@router.delete("/api/di/{shop}/ritratti/{portrait}")
async def remove(portrait: str, shop: Shop = Depends(owner)):
    gone = await shop.archive.delete("portraits", place=f"eq.{shop.id}", id=f"eq.{portrait_id(portrait)}")
    if not gone:
        raise HTTPException(404, "Ritratto non trovato.")
    await shop.archive.delete_images([gone[0]["file"]])
    return {"ok": True}


async def memory_of(shop: Shop) -> dict:
    """What the owner reads on the page of the memory."""
    tastes, judged, choices = await asyncio.gather(
        shop.rows("tastes", select="id,text,state", state="neq.refused", order="state.desc,id"),
        shop.rows("portraits", select="style,verdict", style="neq.", verdict="neq.", order="id"),
        shop.rows("choices", select="id", order="id"))
    count = {style: {"kept": 0, "discarded": 0} for style in dict.fromkeys(p["style"] for p in judged)}
    for p in judged:
        count[p["style"]][p["verdict"]] += 1
    order = sorted((s for s in count if s in ideas.STYLES), key=lambda s: (-count[s]["kept"], count[s]["discarded"]))
    return {"learning": shop.row["learning"], "tastes": tastes, "choices": len(choices), "judged": len(judged),
            "styles": [{"text": ideas.STYLES[style][1], **count[style]} for style in order]}


@router.get("/api/di/{shop}/gusti")
async def tastes(shop: Shop = Depends(owner)):
    return await memory_of(shop)


@router.post("/api/di/{shop}/gusti")
async def add_taste(request: Words, shop: Shop = Depends(owner)):
    if not (text := tidy(request.text, 160)):
        raise HTTPException(422, "Scrivi prima un tuo gusto.")
    if len(await shop.rows("tastes", select="id", state="eq.mine")) >= ideas.MAX_TASTES:
        raise HTTPException(422, "Sono già tanti: cancellane uno prima di aggiungerne un altro.")
    await shop.archive.insert("tastes", {"place": shop.id, "text": text, "state": "mine"})
    return await memory_of(shop)


@router.delete("/api/di/{shop}/gusti/{taste}")
async def remove_taste(taste: int, shop: Shop = Depends(owner)):
    """A sentence of the owner goes away. One learned by Claude is remembered as
    wrong, or the next lesson would learn it again from the same portraits."""
    which = {"place": f"eq.{shop.id}", "id": f"eq.{taste}"}
    await shop.archive.delete("tastes", state="eq.mine", **which)
    await shop.archive.change("tastes", {"state": "refused"}, state="eq.learned", **which)
    await set_place(shop, ideas=[])  # they were written with that taste in mind
    return await memory_of(shop)


@router.post("/api/di/{shop}/memoria")
async def memory(request: Switch, shop: Shop = Depends(owner)):
    await set_place(shop, learning=request.on)
    return await memory_of(shop)


@router.delete("/api/di/{shop}/memoria")
async def forget(shop: Shop = Depends(owner)):
    await shop.archive.call("forget", place_id=shop.id)
    return await memory_of(shop)


@router.get("/api/di/{shop}/dati")
async def export(shop: Shop = Depends(owner)):
    """Everything the shop knows, for its owner to download."""
    names = ("portraits", "choices", "tastes", "look_changes", "wishes", "costs")
    tables = dict(zip(names, await asyncio.gather(*(shop.rows(name, order="id") for name in names))))
    everything = {key: shop.row[key] for key in ("owner", "look", "ideas")} | tables
    return Response(json.dumps(everything, ensure_ascii=False, indent=2), media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="i-miei-ricordi.json"'})


async def wishes_of(shop: Shop) -> list[dict]:
    return await shop.rows("wishes", select="id,created,text,done,reply", order="id.desc")


@router.get("/api/di/{shop}/desideri")
async def wishes(shop: Shop = Depends(owner)):
    return await wishes_of(shop)


@router.post("/api/di/{shop}/desideri")
async def add_wish(request: Words, shop: Shop = Depends(owner)):
    if not (text := request.text.strip()[:1000]):
        raise HTTPException(422, "Scrivi prima che cosa vorresti.")
    await shop.archive.insert("wishes", {"place": shop.id, "text": text})
    return await wishes_of(shop)


# The keeper ---------------------------------------------------------------------------
# These addresses are behind Cloudflare Access (see worker.py).

async def places(env) -> list[dict]:
    """The practical side only: the portraits and the taste are the owner's business."""
    archive = Archive(env)
    found, ready = await asyncio.gather(
        archive.rows("places", select="id,owner,kind,look,address,monthly_limit,wishes(id,text,done,reply)", order="id",
                     **{"wishes.order": "id.desc"}),
        archive.rows("portraits", select="place", state="eq.ready", order="place,id"))
    spent = await asyncio.gather(*(archive.call("spent", place_id=p["id"]) for p in found))
    return [{"shop": p["id"], "owner": p["owner"], "kind": p["kind"], "title": p["look"]["name"],
             "address": p["address"] or "", "limit": p["monthly_limit"], "spent": round(paid, 4),
             "ready": sum(r["place"] == p["id"] for r in ready), "wishes": p["wishes"]} for p, paid in zip(found, spent)]


async def everything(env) -> dict:
    return {"possible": possible(env), "claude": bool(setting(env, "ANTHROPIC_API_KEY")),
            "default_limit": ideas.DEFAULT_LIMIT, "max_limit": ideas.MAX_LIMIT,
            "kinds": {kind: k["label"] for kind, k in ideas.KINDS.items()}, "shops": await places(env)}


@router.get("/gestione")
async def management_page():
    return Response(headers={"X-Page": "/pages/gestione.html"})


@router.get("/api/gestione")
async def management(request: Request):
    env = request.scope["env"]
    shops, evenings = await asyncio.gather(places(env), Archive(env).rows("sessions", select="code", open="is.true"))
    return {"locanda": False, "open_sessions": len(evenings), "missing": missing(env),
            "places": [{"shop": p["shop"], "title": p["title"], "address": p["address"],
                        "wishes": sum(not w["done"] for w in p["wishes"])} for p in shops]}


@router.get("/personali")
async def keeper_page():
    return Response(headers={"X-Page": "/pages/personali.html"})


@router.get("/api/personali")
async def all_shops(request: Request):
    return await everything(request.scope["env"])


def settled(check, value):
    """The rules of app/personal_ideas.py, said in the language of HTTP."""
    try:
        return check(value)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


def limit_of(limit: float) -> float:
    return max(0.5, min(limit, ideas.MAX_LIMIT))


def taken(error: ArchiveError) -> HTTPException | ArchiveError:
    """Two places with the same name or address: the database refuses the second."""
    if error.code != "23505":
        return error
    return HTTPException(422, "Questo indirizzo è già di un'altra bottega." if "address" in str(error)
                         else "C'è già un posto con questo nome.")


@router.post("/api/personali")
async def create(request: ShopRequest, http: Request):
    env = http.scope["env"]
    owner_name = tidy(request.owner, 40)
    if not (shop := slug(owner_name)):
        raise HTTPException(422, "Serve il nome di chi avrà la bottega.")
    settled(ideas.check_password, request.password)
    settled(ideas.check_kind, request.kind)
    try:
        await Archive(env).call(
            "create_place", place_id=shop, owner=owner_name, keeper=tidy(request.keeper, 40) or "chi l'ha costruita",
            kind=request.kind, look=ideas.first_look(request.kind, owner_name), password=request.password,
            monthly_limit=limit_of(request.limit), address=settled(ideas.clean_address, request.address) or None)
    except ArchiveError as error:
        raise taken(error) from error
    return await everything(env)


@router.post("/api/personali/{shop}")
async def change(shop: str, request: ShopChange, http: Request):
    place = await find(shop, http.scope["env"])
    changes = {}
    if request.password:
        settled(ideas.check_password, request.password)
    if request.kind is not None:
        settled(ideas.check_kind, request.kind)
        old, new = (ideas.first_look(kind, place.row["owner"]) for kind in (place.row["kind"], request.kind))
        # Only what is still as it was at the start: the owner's own choices stay.
        changes |= {"kind": request.kind, "look": {
            key: new[key] if value == old[key] else value for key, value in place.row["look"].items()}}
    if request.limit is not None:
        changes["monthly_limit"] = limit_of(request.limit)
    if request.address is not None:
        changes["address"] = settled(ideas.clean_address, request.address) or None
    try:
        if changes:
            await set_place(place, **changes)
    except ArchiveError as error:
        raise taken(error) from error
    if request.password:
        await place.archive.call("set_password", place_id=shop, password=request.password)
    return await everything(place.env)


@router.delete("/api/personali/{shop}")
async def delete(shop: str, request: ShopDeletion, http: Request):
    """The whole place, for good: portraits, memory, wishes, costs.

    The name must be written by hand: here a wrong touch cannot be undone."""
    place = await find(shop, http.scope["env"])
    if tidy(request.owner).casefold() != place.row["owner"].casefold():
        raise HTTPException(422, f"Per eliminarlo scrivi il nome giusto: {place.row['owner']}.")
    # The images first: if they do not go away the place is still there, and one can try again.
    await place.archive.delete_images([p["file"] for p in await place.rows("portraits", select="file")])
    await place.archive.delete("places", id=f"eq.{shop}")
    return await everything(place.env)


@router.post("/api/personali/{shop}/desideri/{wish}")
async def answer_wish(shop: str, wish: int, request: WishAnswer, http: Request):
    place = await find(shop, http.scope["env"])
    if not await place.archive.change("wishes", {"done": request.done, "reply": request.reply.strip()[:500]},
                                      place=f"eq.{shop}", id=f"eq.{wish}"):
        raise HTTPException(404, "Richiesta non trovata.")
    return await everything(place.env)
