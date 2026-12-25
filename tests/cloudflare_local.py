"""Cloudflare on this computer, for the tests of the online shops.

The module "workers" exists only inside Cloudflare. Here is a small one that does the
same with the tools of a PC: `fetch` goes to the local Supabase (supabase_local.py), and
to a pretended Claude, Google and Access. `site` is the whole Worker as a browser sees
it: static files first, then the program, then the files it only names.

It does not measure the computing time, and Python here is not the one of Cloudflare:
those two things are seen only with a real publication.
"""

import asyncio
import base64
import json
import mimetypes
import subprocess
import sys
import threading
import time
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
from starlette.responses import Response

from tests import supabase_local

ONLINE = Path(__file__).resolve().parent.parent / "online"
TEAM, AUDIENCE = "team.cloudflareaccess.com", "the-shops"
CARD = {"title": "Volpe di Brina", "line": "Ride piano.", "description": "a silver fox coat"}

claude: list = []       # the next answers of Claude: a dict, or a number for an error
asked: list[dict] = []  # what was asked to Claude
certificates: dict = {"keys": []}
pending: set[asyncio.Future] = set()


class Answer:
    """Of an answer of `fetch`, what the shops use."""

    def __init__(self, answer: httpx.Response):
        self.ok, self.status, self.headers, self.content = answer.is_success, answer.status_code, answer.headers, answer.content

    async def text(self) -> str:
        return self.content.decode()


async def fetch(url: str, method: str = "GET", headers: dict | None = None, body: str | None = None) -> Answer:
    if url.startswith("https://api.anthropic.com/"):
        asked.append(json.loads(body))
        said = claude.pop(0) if claude else 500
        return Answer(httpx.Response(said, json={"error": "no"}) if isinstance(said, int) else httpx.Response(200, json={
            "stop_reason": "end_turn", "usage": {"input_tokens": 1000, "output_tokens": 200},
            "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": json.dumps(said)}]}))
    if url == f"https://{TEAM}/cdn-cgi/access/certs":
        return Answer(httpx.Response(200, json=certificates))
    address = supabase_local.address(url)
    assert address.startswith("http://127.0.0.1:"), f"A test wanted to go out: {url}"
    async with httpx.AsyncClient(timeout=20) as client:
        return Answer(await client.request(method, address, headers=headers, content=body))


def wait_until(task: asyncio.Future) -> None:
    pending.add(task)
    task.add_done_callback(pending.discard)


workers = types.ModuleType("workers")
workers.fetch, workers.wait_until, workers.asgi = fetch, wait_until, types.SimpleNamespace()
workers.WorkerEntrypoint = type("WorkerEntrypoint", (), {})
sys.modules["workers"] = workers
sys.path.insert(0, str(ONLINE / "src"))
import worker  # noqa: E402

subprocess.run([sys.executable, str(ONLINE / "prepare.py")], check=True)


class Assets:
    async def fetch(self, url: str) -> Answer:
        file = ONLINE / "public" / url.removeprefix("https://assets/")
        if not file.is_file():
            return Answer(httpx.Response(404))
        return Answer(httpx.Response(200, content=file.read_bytes(),
                                     headers={"Content-Type": mimetypes.guess_type(file.name)[0] or "text/plain"}))


env = types.SimpleNamespace(
    SUPABASE_URL="https://project.test", SUPABASE_PUBLISHABLE_KEY="publishable", ASSETS=Assets(),
    BOTTEGHE_KEY=supabase_local.token("botteghe_app"), DRAW_SECRET=supabase_local.DRAW_SECRET,
    ANTHROPIC_API_KEY="claude", ACCESS_TEAM=TEAM, ACCESS_AUD=AUDIENCE)


async def site(scope, receive, send):
    """The Worker as a browser sees it (what class Default of worker.py does at Cloudflare)."""
    if scope["type"] != "http":
        return await worker.app(scope, receive, send)
    if (static := await env.ASSETS.fetch(f"https://assets{scope['path']}")).ok:
        return await Response(static.content, headers=dict(static.headers))(scope, receive, send)
    start, body = {}, b""

    async def keep(message):
        nonlocal start, body
        if message["type"] == "http.response.start":
            start = message
        else:
            body += message.get("body", b"")
    await worker.app({**scope, "env": env}, receive, keep)
    answer = Response(body, start["status"])
    answer.raw_headers = list(start["headers"])
    if found := await worker.delivered(env, answer):
        file, extra = found
        answer = Response(file.content if file.ok else b"", 200 if file.ok else 404,
                          {"Content-Type": file.headers.get("Content-Type", ""), **extra})
    await answer(scope, receive, send)


# Google --------------------------------------------------------------------------------

class Google(BaseHTTPRequestHandler):
    """Draws at once. `answers` can hold the next outcomes: a number is an error, "slow" waits."""
    answers: list = []
    requests: list[dict] = []
    picture = b"\x89PNG drawn"

    def do_POST(self):
        Google.requests.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
        outcome = Google.answers.pop(0) if Google.answers else 200
        if outcome == "slow":
            time.sleep(1.5)
            outcome = 200
        body = {"error": "no"} if outcome != 200 else {"candidates": [{"content": {"parts": [
            {"thought": True, "inlineData": {"mimeType": "image/png", "data": base64.b64encode(b"draft").decode()}},
            {"inlineData": {"mimeType": "image/png", "data": base64.b64encode(Google.picture).decode()}}]}}]}
        self.send_response(outcome)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def log_message(self, *_):
        pass


def open_google() -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", supabase_local.GOOGLE_PORT), Google)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


# Cloudflare Access -----------------------------------------------------------------------
# A key made for the tests and used nowhere else: RSA is a power with a remainder.
P = 2**1279 - 1   # two famous prime numbers: anybody can guess them, which here is fine
Q = 2**2203 - 1
N, E = P * Q, 65537
D = pow(E, -1, (P - 1) * (Q - 1))


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def pass_of(audience: str = AUDIENCE, team: str = TEAM, seconds: int = 600, algorithm: str = "RS256") -> str:
    """The token Access gives to whoever it lets in."""
    import hashlib
    import access
    length = (N.bit_length() + 7) // 8
    certificates["keys"] = [{"kid": "k", "kty": "RSA", "n": _b64(N.to_bytes(length)), "e": _b64(E.to_bytes(3))}]
    text = ".".join(_b64(json.dumps(part).encode()) for part in (
        {"alg": algorithm, "kid": "k"}, {"aud": [audience], "iss": f"https://{team}", "exp": time.time() + seconds}))
    digest = access.SHA256_PREFIX + hashlib.sha256(text.encode()).digest()
    block = b"\x00\x01" + b"\xff" * (length - len(digest) - 3) + b"\x00" + digest
    return f"{text}.{_b64(pow(int.from_bytes(block), D, N).to_bytes(length))}"
