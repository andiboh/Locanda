"""The comic of the evening: one page that tells the session, to keep and share.

During the game the room keeps a small LOG of the evening (Stanza.scene_log),
separate from the diary: one entry for each new place (cambia_scena), with the
picture shown there, the first sentence the master said about it, the lines of
the characters and a few actions of the players; and one entry for each key
moment. The diary is trimmed and cleared at the end of a session; the log is
made for this page only.

When the session is closed the log becomes a page of panels:

- without a model (human master, or no key) the code builds it by itself, for
  free: a panel per place and per key moment, at most MAX_PANELS;
- with Claude, one short call to the cheap model chooses the best panels,
  writes a title for the evening and short captions, and picks the best line
  for each panel. If the call fails, the free page is used.

The page is saved in the campaign folder, fumetti/sessione-N.json, and shown by
/fumetto/<campaign>/<session>. It reuses what already exists (the scene
pictures, the key moments, the portraits): it costs no new image.
"""

import json
import logging
import re
from datetime import date
from pathlib import Path

from app import campagne

log = logging.getLogger("locanda.fumetto")

MAX_PANELS = 10
MAX_LOG = 40
LINES_PER_PLACE = 3
CAPTION_LIMIT = 160
# A line of a character: long enough to stay whole most of the time (Nina was
# cut at "Per questo le..." with 120, 7/12); past it, cut at the end of a sentence.
LINE_LIMIT = 220

# The same convention as the comic on the TV (static/comic.js): Name: «words».
DIALOGUE = re.compile(r"^\s*\**([^:«»\n*]{1,40}?)\**\s*:\s*«([^»]{1,400})»", re.M)
SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")


def first_sentence(text: str, limit: int = CAPTION_LIMIT) -> str:
    """The first sentence of a narration that is not a line of dialogue."""
    for paragraph in text.split("\n"):
        paragraph = paragraph.strip()
        if not paragraph or DIALOGUE.match(paragraph):
            continue
        sentence = SENTENCE_END.split(paragraph, maxsplit=1)[0]
        return shorten(sentence, limit)
    return ""


def shorten(text: str, limit: int) -> str:
    """At most limit characters. If it must be cut, at the end of a sentence when
    one ends in the second half; else at a word, with the ellipsis."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    head = text[:limit]
    ends = [m.end() for m in re.finditer(r"[.!?…]+[»\"”')]*(?=\s|$)", head)]
    if ends and ends[-1] >= limit // 2:
        return head[:ends[-1]].strip()
    cut = text[: limit - 1].rsplit(" ", 1)[0]
    return cut.rstrip(",;:") + "…"


# The log, written during the game ----------------------------------------

def new_place(stanza) -> None:
    """A new place: a new entry in the log (called by cambia_scena)."""
    shot = (stanza.scene_shot if getattr(stanza, "shot_this_turn", False) and stanza.scene_shot
            and stanza.scene_shot_place == stanza.scena else None)
    if shot:
        # The shot written in this turn belongs to the new place (master.py): its
        # panel is the place's panel, with the shot's picture. Before 7/12 the
        # place got a panel of its own with the picture of the place before
        # (the stairs behind the ghost of the demo).
        last = stanza.scene_log[-1] if stanza.scene_log else None
        if last is not None and last.get("inquadratura") == shot:
            last.update(titolo=stanza.scena, ambiente=stanza.ambiente, momento=stanza.momento)
            return
        stanza.scene_log.append({
            "kind": "scena", "inquadratura": shot, "titolo": stanza.scena,
            "immagine": {"source": "inquadratura", "file": shot},
            "ambiente": stanza.ambiente, "momento": stanza.momento,
            "didascalia": "", "battute": [], "azioni": [],
        })
        del stanza.scene_log[:-MAX_LOG]
        return
    stanza.scene_log.append({
        "kind": "scena", "titolo": stanza.scena, "immagine": stanza.scene_image,
        "ambiente": stanza.ambiente, "momento": stanza.momento,
        "didascalia": "", "battute": [], "azioni": [],
    })
    del stanza.scene_log[:-MAX_LOG]


def picture_arrived(stanza) -> None:
    """The painted picture of the current place arrived after the entry was written."""
    for entry in reversed(stanza.scene_log):
        if entry.get("kind") == "scena" and not entry.get("inquadratura"):
            if entry.get("titolo") == stanza.scena:
                entry["immagine"] = stanza.scene_image
            return


def note(stanza, voce: dict) -> None:
    """Every line of the diary passes here: the log keeps what the page needs."""
    kind = voce.get("tipo")
    if kind not in ("master", "azione") or not voce.get("testo"):
        return
    if not stanza.scene_log:
        # The evening started without cambia_scena: the place on the TV is the first.
        new_place(stanza)
    place = next((e for e in reversed(stanza.scene_log) if e.get("kind") == "scena"), None)
    text = str(voce["testo"])
    if kind == "azione":
        if place is not None and len(place["azioni"]) < LINES_PER_PLACE:
            place["azioni"].append({"chi": str(voce.get("autore", "")), "testo": shorten(text, LINE_LIMIT)})
        return
    # A shot ([scena: nome], app/shots.py) is a panel of its own, with its own
    # picture: the story before it belongs to the panel before, the story after
    # it to the shot. Before 7/12 the comic had a panel per place only, three
    # for the whole demo, and the shots never made it to the page.
    cues = voce.get("cues") or []
    cuts = sorted((c for c in cues if c.get("kind") == "scene"), key=lambda c: c.get("at", 0))
    starts = [0] + [c.get("at", 0) for c in cuts]
    for i, start in enumerate(starts):
        piece = text[start: starts[i + 1] if i + 1 < len(starts) else len(text)]
        if i > 0:
            shot = cuts[i - 1]["name"]
            place = {"kind": "scena", "inquadratura": shot, "titolo": stanza.scena,
                     "immagine": {"source": "inquadratura", "file": shot},
                     "ambiente": stanza.ambiente, "momento": stanza.momento,
                     "didascalia": "", "battute": [], "azioni": []}
            stanza.scene_log.append(place)
        if place is None:
            continue
        if not place["didascalia"]:
            place["didascalia"] = first_sentence(piece)
        for who, words in DIALOGUE.findall(piece):
            if len(place["battute"]) < LINES_PER_PLACE:
                place["battute"].append({"chi": who.strip(), "testo": shorten(words, LINE_LIMIT)})
    for cue in cues:
        if cue.get("kind") == "moment":
            caption = text[cue.get("at", 0):cue.get("end", len(text))]
            stanza.scene_log.append({
                "kind": "momento", "nome": cue.get("name", ""), "scritta": cue.get("word", ""),
                "titolo": stanza.scena, "immagine": stanza.scene_image,
                "ambiente": stanza.ambiente, "momento": stanza.momento,
                "didascalia": first_sentence(caption, 220) or shorten(caption, 220),
                "battute": [], "azioni": [],
            })
    del stanza.scene_log[:-MAX_LOG]


# The page ----------------------------------------------------------------

def panel_of(entry: dict, caption: str | None = None, who: str | None = None, line: str | None = None) -> dict:
    if line is None:
        best = (entry.get("battute") or entry.get("azioni") or [None])[0]
        who, line = (best["chi"], best["testo"]) if best else ("", "")
    return {
        "kind": entry.get("kind", "scena"),
        "titolo": entry.get("titolo", ""),
        "immagine": entry.get("immagine"),
        "nome": entry.get("nome", ""),
        "scritta": entry.get("scritta", ""),
        "ambiente": entry.get("ambiente", "locanda"),
        "momento": entry.get("momento", "notte"),
        "didascalia": shorten(caption if caption is not None else entry.get("didascalia", ""), 220),
        "chi": shorten(who or "", 40),
        "battuta": shorten(line or "", LINE_LIMIT),
        "ritratto": campagne.da_nome_a_id(who or ""),
    }


def choose_free(log_entries: list[dict]) -> list[dict]:
    """At most MAX_PANELS: every key moment, and places spread over the evening."""
    entries = [e for e in log_entries if e.get("didascalia") or e.get("kind") == "momento"]
    if len(entries) <= MAX_PANELS:
        return entries
    moments = [i for i, e in enumerate(entries) if e.get("kind") == "momento"][:MAX_PANELS]
    places = [i for i, e in enumerate(entries) if e.get("kind") != "momento"]
    room = MAX_PANELS - len(moments)
    # The first and the last place always, the others evenly in between.
    chosen = set(moments)
    if room > 0 and places:
        step = (len(places) - 1) / max(room - 1, 1)
        chosen |= {places[round(k * step)] for k in range(min(room, len(places)))}
    return [entries[i] for i in sorted(chosen)]


def free_page(stanza) -> dict:
    return {"titolo": stanza.fine_in_arrivo or "", "pannelli": [panel_of(e) for e in choose_free(stanza.scene_log)]}


INSTRUCTIONS = (
    "Sei il redattore del fumetto di una serata di gioco di ruolo alla Locanda dei Viandanti. "
    "Ricevi le vignette possibili, in ordine, ognuna con il luogo, la prima frase del racconto, "
    "le battute dei personaggi e le azioni dei giocatori. Scegli da 4 a 10 vignette che raccontano "
    "bene la serata, nell'ordine in cui sono avvenute: tieni sempre i momenti chiave, il primo luogo "
    "e l'ultimo. Per ognuna scrivi una didascalia breve (massimo 120 caratteri, al passato, come nei "
    "fumetti: \"Intanto, alla bottega...\") e scegli la battuta piu' bella tra quelle date, con chi la "
    "dice, senza inventarne di nuove; se non ce n'e' una buona lasciala vuota. Dai alla serata un "
    "titolo breve e divertente. Scrivi in italiano. Il pubblico e' una famiglia, anche con bambini."
)

SCHEMA = {
    "type": "object",
    "properties": {
        "titolo": {"type": "string"},
        "pannelli": {"type": "array", "items": {
            "type": "object",
            "properties": {"indice": {"type": "integer"}, "didascalia": {"type": "string"},
                           "chi": {"type": "string"}, "battuta": {"type": "string"}},
            "required": ["indice", "didascalia", "chi", "battuta"],
            "additionalProperties": False,
        }},
    },
    "required": ["titolo", "pannelli"],
    "additionalProperties": False,
}


def candidates_text(entries: list[dict]) -> str:
    rows = []
    for i, e in enumerate(entries):
        lines = [f"{b['chi']}: «{b['testo']}»" for b in e.get("battute", [])]
        lines += [f"(azione di {a['chi']}) {a['testo']}" for a in e.get("azioni", [])]
        head = (f"{i}. MOMENTO CHIAVE «{e.get('scritta') or e.get('nome')}»" if e.get("kind") == "momento"
                else f"{i}. Luogo: {e.get('titolo', '')}"
                + (f", inquadratura {e['inquadratura']}" if e.get("inquadratura") else ""))
        rows.append("\n".join([head, f"   Racconto: {e.get('didascalia', '')}", *(f"   {x}" for x in lines)]))
    return "\n".join(rows)


def edited_page(entries: list[dict], answer: dict) -> dict:
    """The model's choice, checked: only panels that exist, each once, in order,
    and only lines that were really said."""
    panels, seen = [], set()
    for chosen in answer.get("pannelli", []):
        i = chosen.get("indice")
        if not isinstance(i, int) or not 0 <= i < len(entries) or i in seen:
            continue
        seen.add(i)
        entry = entries[i]
        said = {b["testo"]: b["chi"] for b in [*entry.get("battute", []), *entry.get("azioni", [])]}
        line = str(chosen.get("battuta", "")).strip().strip("«»\"")
        who = said.get(line)
        if who is None:
            line, who = "", ""
        panels.append((i, panel_of(entry, str(chosen.get("didascalia", "")) or entry.get("didascalia", ""), who, line)))
    panels.sort(key=lambda p: p[0])
    return {"titolo": shorten(str(answer.get("titolo", "")), 80), "pannelli": [p for _, p in panels][:MAX_PANELS]}


async def build(stanza, claude=None, model: str | None = None) -> dict:
    """The page of the evening: edited by the model if there is one, else free."""
    page = free_page(stanza)
    entries = [e for e in stanza.scene_log if e.get("didascalia") or e.get("kind") == "momento"]
    if claude is not None and model and len(entries) > 1:
        try:
            answer = await claude.risposta_json(stanza, model, INSTRUCTIONS, candidates_text(entries),
                                                SCHEMA, max_tokens=3000)
            edited = edited_page(entries, answer)
            if edited["pannelli"]:
                page = edited
        except Exception:
            log.exception("Il fumetto della serata si fa senza il redattore")
    return {
        "campagna": stanza.campagna,
        "nome_campagna": stanza.nome_campagna,
        "sessione": stanza.sessione,
        "data": date.today().strftime("%d/%m/%Y"),
        "titolo": page["titolo"] or stanza.nome_campagna,
        "pannelli": page["pannelli"],
    }


# Saved pages -------------------------------------------------------------

def folder(id_campagna: str) -> Path:
    return campagne.cartella(id_campagna) / "fumetti"


def save(page: dict) -> str:
    """Saves the page and returns its address."""
    where = folder(page["campagna"])
    where.mkdir(parents=True, exist_ok=True)
    (where / f"sessione-{page['sessione']}.json").write_text(
        json.dumps(page, ensure_ascii=False, indent=1), encoding="utf-8")
    return f"/fumetto/{page['campagna']}/{page['sessione']}"


def load(id_campagna: str, session: int) -> dict | None:
    try:
        path = folder(id_campagna) / f"sessione-{int(session)}.json"
    except ValueError:
        return None
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def sessions(id_campagna: str) -> list[int]:
    try:
        where = folder(id_campagna)
    except ValueError:
        return []
    if not where.is_dir():
        return []
    found = [f.stem.removeprefix("sessione-") for f in where.glob("sessione-*.json")]
    return sorted(int(n) for n in found if n.isdigit())
