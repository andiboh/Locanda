"""The portrait shops on Cloudflare: Bottega dei Volti and personal shops, without a PC.

The program of the shops here, the data and the images on Supabase (archive.py), the
portraits drawn by a small function next to them (functions/draw). The Locanda at the
table has nothing to do with this: it keeps running from home (app/main.py).

What is shared with the Locanda (questions, styles, prompts, pages) is copied here
from app/ by prepare.py just before publishing, so it is written only once.
"""

import json
import logging
import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

import access
import guests
import personal
from archive import Archive, ArchiveError
from work import setting
from workers import WorkerEntrypoint, asgi, fetch

log = logging.getLogger("botteghe")
app = FastAPI(title="Le botteghe della Locanda", docs_url=None, redoc_url=None, openapi_url=None)

# Everything here is for who runs the shops, never for guests or owners. It must be
# the same list of paths written in the Cloudflare Access application.
MANAGEMENT = ("/gestione", "/personali", "/bottega", "/api/gestione", "/api/personali", "/api/botteghe")


def is_management(path: str) -> bool:
    if path.startswith("/bottega/"):
        return path == "/bottega/"   # /bottega/CODE is the page of the guests
    return any(path == door or path.startswith(f"{door}/") for door in MANAGEMENT)


_keys: dict = {"read": 0.0, "keys": {}}   # the public keys of Access, read again every hour


async def access_problem(request: Request) -> str:
    env = request.scope["env"]
    team, audience = setting(env, "ACCESS_TEAM"), setting(env, "ACCESS_AUD")
    if not team or not audience:
        return "Access is not configured"
    if time.time() - _keys["read"] > 3600:
        answer = await fetch(f"https://{team}/cdn-cgi/access/certs")
        if answer.ok:
            _keys.update(read=time.time(), keys=access.public_keys(json.loads(await answer.text())))
    return access.problem(request.headers.get(access.HEADER, ""), _keys["keys"], audience, team, time.time())


@app.middleware("http")
async def management_door(request: Request, call_next):
    if is_management(request.url.path) and (problem := await access_problem(request)):
        log.warning("Management closed: %s", problem)
        return JSONResponse({"detail": "Questa pagina è solo per chi gestisce la bottega."}, status_code=403)
    answer = await call_next(request)
    answer.headers.setdefault("Cache-Control", "no-cache")
    return answer


@app.exception_handler(ArchiveError)
async def archive_down(request: Request, error: ArchiveError):
    log.error("Archive: %s", error)
    return JSONResponse({"detail": "L'archivio non risponde: riprova tra poco."}, status_code=502)


@app.get("/")
async def front_door(request: Request):
    """The address of a place opens that place; any other one goes to the management."""
    found = await Archive(request.scope["env"]).rows("places", select="id", address=f"eq.{request.url.hostname}")
    return RedirectResponse(f"/di/{found[0]['id']}" if found else "/gestione", status_code=302)


app.include_router(personal.router)
app.include_router(guests.router)


# What passes by without being read --------------------------------------------------

async def delivered(env, answer: Response) -> tuple[object, dict] | None:
    """The page or the image that an answer only names, with the headers to add.

    The routes decide who may see a file and write its name in a header; the file goes
    from its home to the browser as a stream. Reading a portrait of 2 MB here would use
    most of the 10 milliseconds of a request."""
    if page := answer.headers.get("X-Page"):
        return await env.ASSETS.fetch(f"https://assets{page}"), {"Cache-Control": "no-cache"}
    if image := answer.headers.get("X-Image"):
        # A portrait never changes: the browser can keep it.
        return await Archive(env).image(image), {"Cache-Control": "private, max-age=86400"}
    return None


class Default(WorkerEntrypoint):
    """What Cloudflare calls for every request that is not a static file."""

    async def fetch(self, request):
        from js import Headers, Response as JsResponse

        answer = await asgi.fetch(app, request, self.env, self.ctx)
        found = await delivered(self.env, answer)
        if found is None:
            return answer
        file, extra = found
        file = getattr(file, "js_object", file)
        headers = Headers.new()
        if file.ok:
            headers.set("Content-Type", file.headers.get("Content-Type") or "application/octet-stream")
            for name, value in extra.items():
                headers.set(name, value)
        for name in ("Referrer-Policy", "Set-Cookie"):
            if value := answer.headers.get(name):
                headers.set(name, value)
        return JsResponse.new(file.body if file.ok else None, status=200 if file.ok else 404, headers=headers)

    async def scheduled(self, *_):
        """Four times a day (see "triggers" in wrangler.jsonc): Supabase puts to sleep a free
        project that nearly nobody uses for a week: a few small questions a day are enough."""
        await Archive(self.env).rows("places", select="id", limit="1")
