"""Shots: the picture on the TV changes at the sentence that needs it.

Before this, the picture changed only when the master moved the group to a
new place (cambia_scena). Inside one place the story moves on: in the demo the
group was already at the altar, looking at footprints in the dust, and the TV
still showed the hillside outside the chapel. Worse, that picture came from a
one-line description written on the fly ("an old chapel above the village"),
so Google, who knew nothing else, painted the outside.

Now the master can write, alone on its line, like the camera directions:

    [scena: navata-altare]
    [scena: pozzo-segreto | Un pozzo di pietra coperto di edera, in un cortile]

and the TV switches to that picture when the voice gets there (app/cues.py).
Where the picture comes from, in this order:

1. a picture of the campaign itself, campagne/<id>/scene/<name>.png (the
   Christmas event keeps its own there);
2. the SHOT STORE of the story: pictures made once for a written story and
   kept for ever. For the stories that ship with the Locanda (esempi/) it is
   in the repository, esempi/inquadrature/<story>/, so they go on Git; for
   the others it is campagne/_locanda/inquadrature/<story>/. A story is
   copied for every new game (the demo starts clean at every restart, the
   bots play on copies), so the pictures cannot live in the copy: they live
   under the id written in the story's inquadrature.json, shared by all its
   copies;
3. painted now. A shot of the story's list (inquadrature.json) has a full
   description, written by whoever wrote the list after reading the whole
   adventure: inside or outside, what is seen, the light. A shot the master
   makes up has the description in its line, and the code adds what it knows
   (the place, the paragraph around it). Either way it is saved: the same
   shot never costs twice.

THE LIST. A written story can have an inquadrature.json: its id and the
shots, each with a name, when it comes in the story and its description. The
master sees names and "when" in his instructions. The pictures are painted in
the background as soon as the evening starts with AI, one at a time, while
the innkeeper tells the story and the characters are chosen: nobody sees
them, so nothing of the story is spoiled.

A CAP. The master's own shots are limited per evening (LOCANDA_TETTO_INQUADRATURE,
ten by default): past it the TV keeps the picture of the place, with the camera.
A detail in the same place should be a camera move anyway (cues.py).
"""

import asyncio
import json
import logging
import os
import shutil
from pathlib import Path

from app import campagne, portraits, scenes
from app.cues import slug

log = logging.getLogger("locanda.inquadrature")

FILE = "inquadrature.json"
IMAGE_TYPES = scenes.IMAGE_TYPES
DEFAULT_CAP = 10
DESCRIPTION_LIMIT = 900
CONTEXT_LIMIT = 700

# Painted or being painted: (story, shot). One picture per shot, even if the text arrives many times.
_asked: set[tuple[str, str]] = set()
# The stories whose list is being prepared now.
_preparing: set[str] = set()
# The master's own shots painted, per (campaign, session): the cap of the evening.
_improvised: dict[tuple[str, int], int] = {}
_running: set = set()


def cap() -> int:
    try:
        return max(0, int(os.environ.get("LOCANDA_TETTO_INQUADRATURE", DEFAULT_CAP)))
    except ValueError:
        return DEFAULT_CAP


# The list of a story --------------------------------------------------------

def plan(id_campagna: str) -> dict:
    """The story's inquadrature.json, checked: {"id", "inquadrature": [...]}. Empty if none."""
    try:
        text = campagne.leggi_testo(id_campagna, FILE)
    except ValueError:
        return {}
    if not text.strip():
        return {}
    try:
        data = json.loads(text)
    except ValueError:
        log.warning("%s di %s non si legge: niente inquadrature pronte.", FILE, id_campagna)
        return {}
    def items(key: str) -> list[dict]:
        found = []
        for item in data.get(key, []) if isinstance(data, dict) else []:
            if not isinstance(item, dict):
                continue
            name = slug(str(item.get("nome", "")))
            if name and str(item.get("descrizione", "")).strip():
                found.append({**item, "nome": name})
        return found

    shots, key_moments = items("inquadrature"), items("momenti")
    if not (shots or key_moments):
        return {}
    return {"id": slug(str(data.get("id", ""))), "inquadrature": shots, "momenti": key_moments}


def listed(id_campagna: str, name: str) -> dict | None:
    return next((s for s in plan(id_campagna).get("inquadrature", []) if s["nome"] == name), None)


def listed_moment(id_campagna: str, name: str) -> dict | None:
    return next((m for m in plan(id_campagna).get("momenti", []) if m["nome"] == name), None)


def story_id(id_campagna: str) -> str:
    """Where the story's pictures live: the id in its list, else the campaign itself."""
    return plan(id_campagna).get("id") or id_campagna


# The pictures of the stories that ship with the Locanda (the demo, the ready
# settings) live in the repository, so whoever downloads the Locanda has them
# already and never pays for them (Andrea, 7/12). The others (a private event,
# a campaign of yours) stay in campagne/, outside Git.
REPOSITORY_STORE = campagne.RADICE / "esempi" / "inquadrature"


def shipped_ids() -> set[str]:
    """The ids of the stories in esempi/ that have a list of shots."""
    found = set()
    for folder in [campagne.CARTELLA_DEMO, *sorted(campagne.CARTELLA_AMBIENTAZIONI.glob("*"))]:
        try:
            data = json.loads((folder / FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and slug(str(data.get("id", ""))):
            found.add(slug(str(data["id"])))
    return found


def local_store(id_campagna: str) -> Path:
    return scenes.library_folder().parent / "inquadrature" / story_id(id_campagna)


def store(id_campagna: str) -> Path:
    """Where a new picture of this story is saved."""
    story = story_id(id_campagna)
    return REPOSITORY_STORE / story if story in shipped_ids() else local_store(id_campagna)


def bring_into_repository(id_campagna: str) -> list[str]:
    """Pictures of a shipped story painted before 7/12 sit in campagne/: copy them
    into the repository once, so they can be committed. Returns the names copied."""
    target = store(id_campagna)
    source = local_store(id_campagna)
    if target == source:
        return []
    copied = []
    for name, path in _images(source).items():
        if name not in _images(target):
            target.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target / path.name)
            copied.append(name)
    if copied:
        log.info("Inquadrature copiate nel repository, da salvare con Git: %s", ", ".join(copied))
    return copied


def _images(folder: Path) -> dict[str, Path]:
    if not folder.is_dir():
        return {}
    return {f.stem: f for f in sorted(folder.iterdir())
            if f.is_file() and f.suffix.lower() in IMAGE_TYPES and slug(f.stem) == f.stem}


def moment_paths(id_campagna: str) -> dict[str, Path]:
    """Name -> picture, for the prepared key moments of the story (its momenti/ in the store)."""
    try:
        return {**_images(local_store(id_campagna) / "momenti"), **_images(store(id_campagna) / "momenti")}
    except ValueError:
        return {}


def paths(id_campagna: str) -> dict[str, Path]:
    """Name -> picture, for every shot ready for this campaign. The campaign's own win."""
    try:
        own = _images(scenes.campaign_folder(id_campagna))
        return {**_images(local_store(id_campagna)), **_images(store(id_campagna)), **own}
    except ValueError:
        return {}


def versions(id_campagna: str) -> dict[str, int]:
    """For the screens: the ready shots, with the time of the last change (a redone one shows at once)."""
    return {name: int(path.stat().st_mtime) for name, path in paths(id_campagna).items()}


def for_master(id_campagna: str) -> str:
    """The story's list for the master's instructions: names and when they come."""
    story = plan(id_campagna)
    shots, key_moments = story.get("inquadrature", []), story.get("momenti", [])
    parts = []
    if shots:
        lines = [f"- {s['nome']}: {str(s.get('quando') or '').strip() or 'quando serve'}" for s in shots]
        parts.append("Questa storia ha delle inquadrature preparate apposta, con l'immagine gia' dipinta o in "
                     "preparazione. Quando il racconto arriva in uno di questi punti, scrivi su una riga a se' "
                     "[scena: nome] subito prima della frase che ne parla, con il nome esatto. Se nello "
                     "stesso turno cambi anche luogo con cambia_scena, l'inquadratura vale per il luogo "
                     "nuovo.\n" + "\n".join(lines))
    if key_moments:
        lines = [f"- {m['nome']}: {str(m.get('quando') or '').strip() or 'quando serve'}" for m in key_moments]
        parts.append("Questa storia ha anche dei momenti chiave preparati, con la loro pagina a tutto "
                     "schermo. Quando il racconto arriva li', non dimenticarli: scrivi su una riga a se' "
                     "[momento: nome] subito prima del paragrafo che lo racconta, con il nome esatto.\n"
                     + "\n".join(lines))
    return "\n\n".join(parts)


# Painting -------------------------------------------------------------------

def prompt_listed(shot: dict) -> str:
    """A shot of the list: its description was written knowing the whole story."""
    when = {"giorno": "in daylight", "tramonto": "at sunset", "notte": "at night"}.get(
        str(shot.get("momento") or ""), "")
    return (f"{scenes.STYLE}\nThe place: {str(shot['descrizione'])[:DESCRIPTION_LIMIT]}\n"
            f"When: {when or 'as the description says'}.\n{scenes.RULES}")


def prompt_improvised(stanza, description: str, paragraph: str) -> str:
    """A shot made up by the master: his line, and the context the code knows."""
    place = stanza.scene_description or stanza.scena or ""
    when = {"giorno": "in daylight", "tramonto": "at sunset", "notte": "at night"}.get(stanza.momento, "")
    weather = {"pioggia": "while it rains", "neve": "while it snows", "nebbia": "in the fog"}.get(stanza.weather, "")
    inside = "inside" if stanza.ambiente in scenes.INTERIORS else "outside"
    return (f"{scenes.STYLE}\n"
            f"The story is in this place: {stanza.scena}. {place[:CONTEXT_LIMIT]}\n"
            f"The picture shows exactly this, {inside}: {description[:DESCRIPTION_LIMIT]}\n"
            f"The moment of the story it belongs to (for the mood only, do not draw the people): "
            f"{paragraph[:CONTEXT_LIMIT]}\n"
            f"When: {', '.join(x for x in (when, weather) if x) or 'any time'}.\n{scenes.RULES}")


def _start(stanza, name: str, text: str) -> None:
    task = asyncio.create_task(_paint(stanza, name, text))
    _running.add(task)
    task.add_done_callback(_running.discard)


def prompt_moment(item: dict) -> str:
    """A key moment of the list: a full page, with the description written for the story."""
    from app import moments  # here, not at the top: moments imports this module
    return f"{moments.STYLE}\nThe moment: {str(item['descrizione'])[:DESCRIPTION_LIMIT]}\n{moments.RULES}"


def start_moment(stanza, name: str) -> bool | None:
    """A key moment of the story's list not ready yet: it jumps the queue.

    None if the moment is not in the list; else whether its painting started now.
    """
    item = listed_moment(stanza.campagna, name)
    if item is None:
        return None
    key = (story_id(stanza.campagna), f"momenti/{name}")
    if key in _asked or not _can_run():
        return False
    _asked.add(key)
    task = asyncio.create_task(_paint(stanza, name, prompt_moment(item), sub="momenti"))
    _running.add(task)
    task.add_done_callback(_running.discard)
    return True


async def _paint(stanza, name: str, text: str, sub: str = "") -> bool:
    key = (story_id(stanza.campagna), f"{sub}/{name}" if sub else name)
    try:
        image, mime = await scenes.paint_picture(text)
    except scenes.SceneError as error:
        log.warning("Inquadratura %s non dipinta: %s", name, error)
        _asked.discard(key)  # a failure costs nothing: next time it tries again
        return False
    folder = store(stanza.campagna) / sub if sub else store(stanza.campagna)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}{portraits.EXTENSIONS.get(mime, '.png')}").write_bytes(image)
    scenes.count_cost(stanza)
    log.info("Inquadratura dipinta: %s/%s, circa %.3f dollari.", key[0], name, scenes.price())
    stanza.salva()
    # The state carries the ready shots: the TV swaps the picture if that shot is on screen.
    await stanza.trasmetti({"tipo": "stato", "stato": stanza.stato()})
    return True


def _can_run() -> bool:
    try:
        asyncio.get_running_loop()
        return True
    except RuntimeError:
        return False  # no event loop (a test, a script): nothing can run in the background


def prepare(stanza) -> bool:
    """Paints the missing shots of the story's list, one at a time, in the background.

    Called when the evening starts with AI (the story told, the characters
    chosen): by the time the group gets there, the pictures are ready.
    Returns True if a preparation started.
    """
    if stanza.master == "umano" or not (scenes.allowed(stanza) and _can_run()):
        return False  # a human master does not write shots: nothing to prepare
    story = story_id(stanza.campagna)
    if story in _preparing:
        return False
    bring_into_repository(stanza.campagna)
    story_plan = plan(stanza.campagna)
    # The shots first, in the order of the story; then the key moments, which come later.
    wanted = [("", s, prompt_listed(s), paths) for s in story_plan.get("inquadrature", [])]
    wanted += [("momenti", m, prompt_moment(m), moment_paths) for m in story_plan.get("momenti", [])]

    def key(sub: str, name: str) -> tuple[str, str]:
        return (story, f"{sub}/{name}" if sub else name)

    missing = [w for w in wanted if w[1]["nome"] not in w[3](stanza.campagna) and key(w[0], w[1]["nome"]) not in _asked]
    if not missing:
        return False
    _preparing.add(story)

    async def one_by_one():
        try:
            for sub, item, text, ready in missing:
                if key(sub, item["nome"]) in _asked or item["nome"] in ready(stanza.campagna):
                    continue  # the story got there first and asked for it already
                _asked.add(key(sub, item["nome"]))
                if not await _paint(stanza, item["nome"], text, sub=sub):
                    break  # Google is not answering: no point in asking for the others now
        finally:
            _preparing.discard(story)

    task = asyncio.create_task(one_by_one())
    _running.add(task)
    task.add_done_callback(_running.discard)
    return True


def on_story(stanza, text: str, cues: list[dict], complete: bool) -> list[str]:
    """The scene directions of a story, live or complete. Returns the shots whose painting started.

    Remembers that this turn has a shot (cambia_scena then does not paint the
    place: the shot is the picture), and, once the story is complete, which
    shot is on screen now (for the phones and a TV that reconnects).
    """
    found = [c for c in cues if c.get("kind") == "scene"]
    if not found:
        return []
    stanza.shot_this_turn = True
    if complete:
        stanza.scene_shot = found[-1]["name"]
        stanza.scene_shot_place = stanza.scena
    if not (scenes.allowed(stanza) and _can_run()):
        return []
    ready = paths(stanza.campagna)
    story = story_id(stanza.campagna)
    started = []
    for cue in found:
        name = cue["name"]
        if name in ready or (story, name) in _asked:
            continue
        shot = listed(stanza.campagna, name)
        if shot is not None:
            # The list's own shot, not ready yet: it jumps the queue.
            _asked.add((story, name))
            _start(stanza, name, prompt_listed(shot))
            started.append(name)
            continue
        description = str(cue.get("description") or "").strip()
        if not description:
            continue  # a name the master made up with nothing to paint: the place stays
        evening = (stanza.campagna, stanza.sessione)
        if _improvised.get(evening, 0) >= cap():
            log.info("Tetto delle inquadrature della serata raggiunto: %s resta senza immagine.", name)
            continue
        _improvised[evening] = _improvised.get(evening, 0) + 1
        _asked.add((story, name))
        end = text.find("\n\n", cue["at"])
        paragraph = text[cue["at"]: len(text) if end < 0 else end].strip()
        _start(stanza, name, prompt_improvised(stanza, description, paragraph))
        started.append(name)
    return started
