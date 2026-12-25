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

# Vague words gave the figure at rest again with a detail changed. What works says what
# touches the ground, where the torso, the head and each hand go, where the objects are,
# and how much of its standing height the figure keeps. "A terra" is the one tried first,
# with Andiboh: the others follow it.
_POSES = {
    "riposo": ("Riposo", "standing ready and relaxed, weight on both feet"),
    "attacco": ("Attacco", "In a deep lunge towards the opponent. The front foot is flat on the ground far ahead, with the "
                           "knee bent at a right angle; the back leg is stretched far behind and only the tip of its foot "
                           "touches the ground. Torso thrown forward, head low and ahead of the hips, fierce look. The hand "
                           "with the main weapon is in front, arm extended, at the end of a wide blow; the other arm is "
                           "stretched behind with what it holds. Cloak and hair stream backwards. The figure is wide and "
                           "low, three quarters as tall as when standing"),
    "magia": ("Magia", "Casting a spell. Feet planted on the ground very far apart, knees slightly bent. Chest open, back "
                       "arched, chin up. The hand with the magic object is stretched high and forward, above the head; the "
                       "other arm is stretched low and behind, away from the body, with what it holds pointing to the "
                       "ground. Cloak, clothes and hair are lifted by a wind that rises from below. The figure draws one long "
                       "diagonal from the low hand to the high one"),
    "difesa": ("Difesa", "Crouched behind its guard to take a heavy blow. Both feet flat on the ground, far apart, both knees "
                         "deeply bent, hips low, almost sitting on the back heel. Torso bent forward and closed, shoulders "
                         "up, head tucked between them. The main weapon is held across in front of the face and chest; the "
                         "other hand is raised beside it with what it holds. The cloak touches the ground. The figure is "
                         "compact, two thirds as tall as when standing"),
    "colpito": ("Colpito", "Just hit hard in the chest and falling backwards. Only the heel of one foot touches the ground; "
                           "the other leg is kicked up in front. Hips pushed forward, torso and shoulders thrown far back, "
                           "the body bent like a bow, head tilted back, eyes squeezed shut, mouth open. Both arms are flung "
                           "wide open, one up and one out to the side, each still holding its object loosely. Cloak and hair "
                           "fly forward. The whole figure leans far away from the opponent. No wounds and no blood"),
    "a-terra": ("A terra", "Kneeling on the ground, defeated: both knees rest on the ground and the figure sits on its heels. "
                           "Torso bent forward, head low, eyes closed or looking down, both hands resting on the ground in "
                           "front. The cloak is spread on the ground. What the hands were holding lies on the ground beside "
                           "the body. The figure is low and wide, half as tall as when standing. No wounds and no blood"),
    "vittoria": ("Vittoria", "Celebrating a victory. One foot is flat on the ground with the leg straight, the other foot is "
                             "in front with the knee raised high, as in a leap of joy. Chest out, head thrown back, "
                             "laughing with an open mouth. The hand with the main weapon is raised above the head, arm "
                             "almost straight, the weapon tilted; the other arm is open wide to the side with what it holds. "
                             "Cloak and hair bounce upwards"),
}
# How the words of earlier versions began: subjects made then have them in their file.
_OLD_WORDS = ("attacking: a wide", "attacking, caught", "casting a spell: ", "defending: braced", "defending from a heavy",
              "just hit: thrown", "just hit hard from", "defeated and exhausted: ", "defeated, lying", "celebrating a victory: ")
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
    "1. One single figure, alone, with nothing cut off, seen in three-quarter view, turned towards the "
    "{facing} of the picture. "
    "Never several views or poses. "
    "2. Square picture. {size} Nothing touches "
    "the edges: clear space on every side, also around weapons, wings and cloaks. If something raised does not fit, "
    "bend the arm or tilt the object: never make the figure smaller. "
    "3. The background is {key}, perfectly uniform from edge to edge: no scenery, no ground, no paper texture, no "
    "gradient, no cast shadow, no glow spreading on it. Never use that colour on the figure. "
    "4. If something gives light, the light stays on the figure and in small painted shapes with clean edges. "
    "No magic effects, sparks or trails floating in the air: the game adds them. "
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


def pose_words(subject: dict, part: str) -> str:
    """How the body is in a pose: what a person asked for, or our words."""
    pose = subject["parts"][part]
    if pose.get("gesture"):
        return pose["gesture"]
    return _POSES[part][1] if part in _POSES and pose["words"].startswith(_OLD_WORDS) else pose["words"]


# A model given a picture and asked for "the same with another pose" retouches that
# picture: same legs, one arm more. So the figure arrives as a character sheet, which
# cannot be retouched into the answer, and the words ask for a new drawing.
NEW_POSE = (
    "The first attached picture is the character sheet of \"{name}\": whole figure and close-up. It says who this is, not "
    "how to stand. {description}\n"
    "Draw \"{name}\" again from scratch, in this body position: {pose}.\n"
    "The gesture is the most important thing: strong, clear, readable from the outline alone, with the whole body taking "
    "part, from the feet to the head. Legs, torso, arms, head and clothes are all in a different position from the sheet. "
    "Face, hair, age, build, clothes, objects and colours are exactly those of the sheet; where the words and the sheet "
    "differ, the sheet is right. The body has the same number of arms, hands and legs as in the sheet. Each object of the "
    "sheet appears once and only once, with the same shape and length, in the same hand unless the pose says otherwise."
)


def prompt(subject: dict, part: str, style: str, has_base: bool, has_model: bool, note: str = "", size: int = 75) -> str:
    """The words for one picture.

    The pictures sent along are named by their order: first the subject itself
    (has_base), then the model of the style (has_model). `size` is how tall the figure stands, in hundredths of the picture.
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
            lines.append(NEW_POSE.format(name=subject["name"], description=subject["description"],
                                         pose=pose_words(subject, part).rstrip(".")))
    elif kind == PLACE:
        lines.append(f"The place, \"{subject['name']}\": {subject['description']}")
    else:
        lines.append(f"The figure, \"{subject['name']}\": {subject['description']}\nPose: {subject['parts'][part]['words']}.")
    if has_model:
        which = "second" if has_base or note else "first"
        lines.append(f"The {which} attached picture is only the model of the style: copy its technique, lines, colours and "
                     "light. Do not copy what it shows.")
    if kind != PLACE:
        # Saying how tall it stands made even a figure on the ground stand.
        size = (f"If the figure stood upright it would be about {size}% of the height of the picture: sitting, kneeling, "
                "crouching or lying it takes up much less height, at the same scale.")
        lines.append(FIGURE_RULES.format(facing=rules["facing"], key=key, size=size))
    elif part == rules["base"]:
        lines.append(PLACE_RULES)
    else:
        ending = f" The {key} is perfectly uniform and never appears on the painted things." if is_cut(kind, part) else ""
        lines.append("Fixed rules: a wide 16:9 picture. No people, no animals, no text, no frame." + ending)
    return "\n".join(lines)
