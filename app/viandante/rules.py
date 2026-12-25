"""What the game needs from a picture, and how it is asked for.

A subject is a character, an enemy or a place. The first picture of a subject
(its BASE part) says who or what it is; once one is chosen, all the other parts
are painted from it, so Andiboh who attacks is still Andiboh, and the ground of
the wood is the ground of that wood.

The style is not here: it can change (archive.py). Here is only what stays true
in any style, because the game would break without it.
"""

CHARACTER, ENEMY, PLACE = "personaggio", "nemico", "ambiente"

# The first style, waiting for the picture that will be its model.
FIRST_STYLE = (
    "Fairy-tale picture book illustration in watercolour: light, luminous colours, soft washes that pool at the "
    "edges, thin sepia ink outlines drawn by hand, visible paper grain inside the painted shapes. Simple, strong "
    "silhouettes, few details, large readable shapes. Poetic and warm, with a touch of mystery."
)

MAGENTA, GREEN = "magenta", "green"
KEYS = {MAGENTA: "pure flat magenta #FF00FF", GREEN: "pure flat green #00FF00"}
# A figure with these colours would lose pieces on magenta.
PINKISH = ("viola", "rosa", "magenta", "fucsia", "lilla", "malva", "purple", "pink", "violet")

_POSES = {
    "riposo": ("Riposo", "standing ready and relaxed, weight on both feet"),
    "attacco": ("Attacco", "attacking: a wide, dynamic strike towards the opponent, body leaning into it"),
    "magia": ("Magia", "casting a spell: arms and body gathering power, focused"),
    "difesa": ("Difesa", "defending: braced and closed, shielding the body from a blow"),
    "colpito": ("Colpito", "just hit: thrown slightly backwards, off balance, no wounds and no blood"),
    "a-terra": ("A terra", "defeated and exhausted: down on the ground, eyes closed, peaceful, no wounds and no blood"),
    "vittoria": ("Vittoria", "celebrating a victory: proud and happy"),
}
_LAYERS = {
    "insieme": ("Tutto insieme", "the complete place"),
    "sfondo": ("Sfondo", "Keep only the sky and what is far away. Remove the walkable ground, everything standing on it "
                         "and everything near, and paint naturally what was hidden behind them, down to the bottom edge."),
    "terreno": ("Terreno", "Keep only the walkable ground and what stands on it, in exactly the same position and size. "
                           "Everything else, sky and distance included, becomes {key}."),
    "primo-piano": ("Primo piano", "Paint only a few things very close to the viewer that belong to this place, such as "
                                   "leaves, branches, grass or stones: they enter from the left edge, the right edge and "
                                   "the bottom corners, larger and darker than the rest. The whole centre is empty. "
                                   "Everything else is {key}."),
    "fogliame": ("Fogliame in alto", "Paint only what hangs from above, very close to the viewer, and belongs to this "
                                     "place, such as leaves, branches, roots or icicles: it enters from the top edge and "
                                     "covers at most the upper sixth of the picture, deeper at the two sides. "
                                     "Everything else is {key}."),
}
KINDS = {
    CHARACTER: {"parts": _POSES, "base": "riposo", "ratio": "1:1", "facing": "right"},
    ENEMY: {"parts": _POSES, "base": "riposo", "ratio": "1:1", "facing": "left"},
    PLACE: {"parts": _LAYERS, "base": "insieme", "ratio": "16:9", "facing": None},
}
# The layers that fill the whole picture: nothing to cut out.
OPAQUE = ("insieme", "sfondo")
# Where the feet go in a place, from the top (0) to the bottom (1).
GROUND_LINE = 0.82

FIGURE_RULES = (
    "Fixed rules, more important than anything above: "
    "1. One single figure, alone, whole from head to feet, three-quarter view, turned towards the {facing} of the "
    "picture. Never several views or poses. "
    "2. Square picture. Standing, the figure is about three quarters of the height of the picture. Nothing touches "
    "the edges: clear space on every side, also around weapons, wings and cloaks. "
    "3. The background is {key}, perfectly uniform from edge to edge: no scenery, no ground, no paper texture, no "
    "gradient, no cast shadow, no glow spreading on it. Never use that colour on the figure. "
    "4. If something gives light, the light stays on the figure and in small painted shapes with clean edges. "
    "5. No text, no letters, no signature, no frame."
)
PLACE_RULES = (
    "Fixed rules, more important than anything above: "
    "1. A wide 16:9 picture seen straight from the side, like the stage of a theatre: distance behind, walkable "
    "ground in front. No people, no animals, no creatures. "
    "2. The walkable ground is a level strip across the whole width, about four fifths of the way down, clear and "
    "calm enough for two figures to stand on and be seen well. "
    "3. What makes the place recognisable is in the middle: on a phone the left and right quarters are cut off. "
    "The upper quarter is calm, with nothing important: the game writes there. "
    "4. No text, no letters, no signs with writing, no frame, no border: the picture reaches every edge."
)


def parts_of(kind: str) -> dict[str, dict]:
    """The parts a new subject starts with. Each subject keeps its own copy: an
    enemy may need a pose nobody else has (archive.add_part)."""
    return {key: {"label": label, "words": words} for key, (label, words) in KINDS[kind]["parts"].items()}


def key_colour(kind: str, description: str) -> str:
    """The flat colour behind a picture to cut out: one the subject does not have."""
    # A place is full of green, so there it is always magenta.
    pinkish = any(word in description.lower() for word in PINKISH)
    return GREEN if pinkish and kind != PLACE else MAGENTA


def is_cut(kind: str, part: str) -> bool:
    return not (kind == PLACE and part in OPAQUE)


def prompt(subject: dict, part: str, style: str, has_base: bool, has_model: bool, note: str = "") -> str:
    """The words for one picture.

    The pictures sent along are named by their order: first the subject itself
    (has_base), then the model of the style (has_model).
    """
    kind, rules = subject["kind"], KINDS[subject["kind"]]
    key = KEYS[subject["key_colour"]]
    lines = [f"Style: {style}"]
    if note:
        lines.append(f"The first attached picture is \"{subject['name']}\". Paint the same picture again and change only "
                     f"this: {note}\nEverything else stays the same: design, colours, pose, position and size.")
    elif has_base:
        if kind == PLACE:
            lines.append(f"The first attached picture is the place \"{subject['name']}\". Paint one layer of that same "
                         f"picture, with the same framing. {subject['parts'][part]['words'].format(key=key)}")
        else:
            lines.append(f"The first attached picture is \"{subject['name']}\": {subject['description']}\nPaint exactly the "
                         "same figure, with the same face, body, proportions, clothes, objects and colours, at the "
                         f"same scale. Only the pose changes: {subject['parts'][part]['words']}.")
    elif kind == PLACE:
        lines.append(f"The place, \"{subject['name']}\": {subject['description']}")
    else:
        lines.append(f"The figure, \"{subject['name']}\": {subject['description']}\nPose: {subject['parts'][part]['words']}.")
    if has_model:
        which = "second" if has_base or note else "first"
        lines.append(f"The {which} attached picture is only the model of the style: copy its technique, lines, colours and "
                     "light. Do not copy what it shows.")
    if kind != PLACE:
        lines.append(FIGURE_RULES.format(facing=rules["facing"], key=key))
    elif part == rules["base"]:
        lines.append(PLACE_RULES)
    else:
        ending = f" The {key} is perfectly uniform and never appears on the painted things." if is_cut(kind, part) else ""
        lines.append("Fixed rules: a wide 16:9 picture. No people, no animals, no text, no frame." + ending)
    return "\n".join(lines)
