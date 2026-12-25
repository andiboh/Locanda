"""Asks for a picture, pays for it, cuts it out."""

import asyncio
import base64
import logging
from collections.abc import Awaitable, Callable

from app.viandante import archive, bridge, cutout, rules
from app.viandante.bridge import FactoryError

log = logging.getLogger("locanda.viandante")

MAX_AT_ONCE = 3    # pictures Google paints at the same time
MAX_WAITING = 12   # pictures asked for and not finished yet

_queue: dict[asyncio.AbstractEventLoop, asyncio.Semaphore] = {}


def _turn() -> asyncio.Semaphore:
    """The queue in front of Google, one for the running server."""
    loop = asyncio.get_running_loop()
    if loop not in _queue:
        _queue.clear()  # a new loop means a new server (it happens only in the tests)
        _queue[loop] = asyncio.Semaphore(MAX_AT_ONCE)
    return _queue[loop]


def _euros(amount: float) -> str:
    return f"{amount:.2f} €".replace(".", ",")


def ask(key: str, parts: list[str], count: int, background: Callable[[Awaitable], None],
        correct: str = "", note: str = "") -> list[str]:
    """Starts some pictures and answers at once: the page looks at the archive until they are ready.

    With `correct`, a version, the picture is that one with only `note` changed.
    The money is set aside first and given back if nothing was painted: so many
    requests together cannot pass the limit, and neither can a restart."""
    subject = archive.read(key)
    note = " ".join(note.split())[:600]
    if not bridge.can_paint():
        raise FactoryError("Manca la chiave di Google: aggiungi GEMINI_API_KEY nel file .env.")
    if correct:
        old = archive.version(subject, correct)
        if not note:
            raise FactoryError("Scrivi che cosa cambiare.")
        parts, base = [old["part"]], old["base"]
        archive.original(key, correct)  # it must exist
    else:
        base = subject["in_use"].get(archive.base_part(subject))
        if any(p not in subject["parts"] for p in parts):
            raise LookupError("Parte non trovata.")
        if not parts:
            raise FactoryError("Non c'è niente da dipingere.")
        if base is None and set(parts) != {archive.base_part(subject)}:
            raise FactoryError("Scegli prima l'immagine di partenza: tutte le altre nascono da quella.")
    wanted = [part for part in parts for _ in range(max(1, min(count, 4)))]
    waiting = sum(v["state"] == archive.WAITING for s in archive.subjects() for v in s["versions"].values())
    if waiting + len(wanted) > MAX_WAITING:
        raise FactoryError("C'è già molto in lavorazione: aspetta che finisca qualcosa.")
    total = archive.cost(subject["kind"]) * len(wanted)
    if total > archive.left() + 1e-9:
        raise FactoryError(f"Servono circa {_euros(total)} e questo mese ne restano {_euros(archive.left())}. "
                           "Il limite si cambia toccando la spesa, in alto.")
    archive.spend(total)
    month, started = archive.month(), []
    for part in wanted:
        own = part == archive.base_part(subject)
        version = archive.add_version(key, part, note=note, source="correzione" if correct else "gemini",
                                      base=base if correct or not own else None,
                                      **({"corrects": correct} if correct else {}))
        started.append(version)
        background(_paint(key, version, month))
    return started


def _attached(key: str, version: str) -> dict:
    path = archive.original(key, version)
    mime = next(m for m, extension in bridge.EXTENSIONS.items() if extension == path.suffix)
    return {"inline_data": {"mime_type": mime, "data": base64.b64encode(path.read_bytes()).decode()}}


def request(subject: dict, version: str) -> list[dict]:
    """The words and the pictures sent to Google for one version."""
    info = subject["versions"][version]
    style = archive.factory()["styles"][info["style"]]
    first = info.get("corrects") or info["base"]
    model = style["model"]
    # The picture to start from already has the style, when it is the model itself.
    if model and first and (model["subject"], model["version"]) == (subject["key"], first):
        model = None
    text = rules.prompt(subject, info["part"], style["text"], first is not None and not info["note"], model is not None,
                        info["note"])
    parts = [{"text": text}]
    if first:
        parts.append(_attached(subject["key"], first))
    if model:
        parts.append(_attached(model["subject"], model["version"]))
    return parts


async def _paint(key: str, version: str, month: str) -> None:
    """The work behind a picture. It never raises: the result is in the archive."""
    subject = archive.read(key)
    refund, asked = archive.cost(subject["kind"]), False
    try:
        async with _turn():
            parts = request(subject, version)
            asked = True
            picture, mime = await bridge.paint(parts, rules.KINDS[subject["kind"]]["ratio"],
                                               large=subject["kind"] == rules.PLACE)
        refund = 0
        await finish(key, version, picture, mime)
    except FactoryError as error:
        refund = 0 if error.billed else refund
        archive.change_version(key, version, state=archive.FAILED, error=str(error))
    except Exception:
        log.exception("Fabbrica del viandante: immagine non riuscita")
        refund = 0 if asked else refund
        archive.change_version(key, version, state=archive.FAILED, error="Qualcosa è andato storto: riprova.")
    if refund:
        archive.spend(-refund, month)


async def finish(key: str, version: str, picture: bytes, mime: str) -> None:
    """Keeps the original, whatever happens next, and prepares it for the game."""
    archive.store(key, version, picture, mime)
    subject = archive.read(key)
    part, kind, colour = subject["versions"][version]["part"], subject["kind"], subject["key_colour"]
    # Cutting takes a second or so: in a thread, or the server would stand still.
    if kind == rules.PLACE:
        cut = await asyncio.to_thread(cutout.layer, picture, colour, rules.is_cut(kind, part))
    else:
        cut = await asyncio.to_thread(cutout.figure, picture, colour)
    archive.store_ready(key, version, cut)


async def upload(key: str, part: str, picture: bytes, mime: str) -> str:
    """A picture made elsewhere enters the archive like the others, for free."""
    version = archive.add_version(key, part, source="caricata")
    try:
        await finish(key, version, picture, mime)
    except FactoryError as error:
        archive.change_version(key, version, state=archive.FAILED, error=str(error))
    return version
