"""Stage directions inside the master's story: the camera and the key moments.

The master writes the story as plain text. Two kinds of short lines, alone on
their line, are not part of the story but directions for the TV:

    [inquadra: sinistra]          the camera slides to that part of the scene
    [momento: stella-spezzata]    a key moment, full screen, like a comic splash page
    [momento: stella-spezzata | CRAC!]   ...with a sound word in big letters
    [scena: navata-altare]        the picture changes to that shot (app/shots.py)
    [scena: pozzo | Un pozzo di pietra coperto di edera]   ...a shot made up, with what to paint

Why lines in the text and not tools? A tool runs after the model has finished
writing the whole message, so the camera would move when the voice has already
gone past the sentence. A line in the text sits exactly where it belongs: the
server takes it out and remembers *where* it was (a position in characters in
the clean text). The TV moves the camera, or opens the key moment, when the
voice (or the dialogue box, without voice) reaches that position. No extra
call to the model, no extra cost, and nobody ever hears "inquadra sinistra".

The same function cleans the live story (app/story_stream.py) and the final
text, so the final text always starts with what the TV already has.
"""

import re

# A direction alone on its line. Bold or italic stars around it are tolerated:
# models like to decorate.
# A scene line can carry a description, so the value can be long.
CUE_LINE = re.compile(r"^[ \t*_]*\[\s*(inquadra|momento|scena)\s*:\s*([^\]\n]{1,400}?)\s*\][ \t*_]*$",
                      re.IGNORECASE)

# Where the camera can look. The TV knows the same names (app/static/camera.js).
CAMERA_SHOTS = ("tutto", "sinistra", "destra", "centro", "alto", "basso", "vicino")

SLUG = re.compile(r"[^a-z0-9]+")


def slug(name: str) -> str:
    """"Stella spezzata" -> "stella-spezzata", the same rule as the portraits."""
    import unicodedata
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return SLUG.sub("-", plain).strip("-")[:40]


def _cue(kind: str, value: str) -> dict | None:
    if kind.lower() == "inquadra":
        shot = value.strip().lower()
        return {"kind": "camera", "shot": shot} if shot in CAMERA_SHOTS else None
    name, _, word = value.partition("|")
    key = slug(name)
    if not key:
        return None
    if kind.lower() == "scena":
        cue = {"kind": "scene", "name": key}
        if word.strip():
            cue["description"] = " ".join(word.split())[:400]
        return cue
    cue = {"kind": "moment", "name": key}
    if word.strip():
        cue["word"] = word.strip()[:20]
    return cue


def split(text: str) -> tuple[str, list[dict]]:
    """The clean story, and the directions with their position in it.

    A key moment also gets "end": the end of the paragraph that follows it,
    the one the TV shows as the big caption of the page.
    """
    out: list[str] = []
    cues: list[dict] = []
    for line in text.split("\n"):
        match = CUE_LINE.match(line)
        if match:
            cue = _cue(match.group(1), match.group(2))
            if cue is not None:
                # It points at the start of whatever comes next.
                cue["at"] = len("\n".join(out)) + (1 if out else 0)
                cues.append(cue)
            continue
        if not line.strip():
            # No blank lines at the start, and never two in a row: removing a
            # direction between two paragraphs must not leave a hole.
            if not out or not out[-1].strip():
                continue
        out.append(line)
    while out and not out[-1].strip():
        out.pop()
    clean = "\n".join(out)
    for cue in cues:
        cue["at"] = min(cue["at"], len(clean))
        if cue["kind"] == "moment":
            # Skip the line breaks, then go to the end of the paragraph.
            start = cue["at"]
            while start < len(clean) and clean[start] == "\n":
                start += 1
            cue["at"] = start
            end = clean.find("\n\n", start)
            cue["end"] = len(clean) if end < 0 else end
    return clean, cues


def master_voice(text: str) -> dict:
    """The diary entry of a master's story: clean text, and the directions if any."""
    clean, cues = split(text)
    voice = {"tipo": "master", "autore": "Master", "testo": clean}
    if cues:
        voice["cues"] = cues
    return voice
