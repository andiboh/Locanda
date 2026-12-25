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

# Vague words gave the figure at rest again with a detail changed: a pose has to say
# where the whole body goes, limb by limb.
_POSES = {
    "riposo": ("Riposo", "standing ready and relaxed, weight on both feet"),
    "attacco": ("Attacco", "attacking, caught at the peak of a long lunge towards the opponent: front knee deeply bent, back "
                           "leg stretched far behind, torso thrown forward and low, the main weapon at the end of a wide "
                           "swing with the arm fully extended in front, the other arm thrown back for balance, clothes and "
                           "hair streaming behind, a fierce look"),
    "magia": ("Magia", "casting a spell: the hand with the magic object thrust high and forward, the other arm stretched back "
                       "and low, feet wide apart, back arched, chest open, chin up, clothes and hair lifted by a wind that "
                       "rises from the ground"),
    "difesa": ("Difesa", "defending from a heavy blow: crouched low on bent knees, weight on the back leg, shoulders hunched, "
                         "head tucked in, the main weapon raised across in front of the face and chest as a shield, the "
                         "other hand raised to hold the guard"),
    "colpito": ("Colpito", "just hit hard from the front and losing balance: the whole body bent backwards like a bow, chest "
                           "pushed back, one foot off the ground, both arms flung wide, head turned away, eyes squeezed "
                           "shut; no wounds and no blood"),
    "a-terra": ("A terra", "defeated, fallen backwards and lying flat on the back on the ground, seen from the side: head at "
                           "the left end of the picture, feet at the right end, back and shoulders resting on the ground, "
                           "one knee loosely bent, face turned up to the sky, eyes closed, peaceful; what the hands were "
                           "holding lies on the ground beside the body; no wounds and no blood"),
    "vittoria": ("Vittoria", "celebrating a victory: the main weapon raised high in a diagonal, the other arm open wide, chest "
                             "out, weight on one leg and the other foot stepping forward, laughing with joy"),
}
# Words of earlier versions: subjects made then have them written in their file.
_OLD_WORDS = {
    "defeated, lying on the ground on one side: the whole body is horizontal, much wider than tall, legs loosely bent, "
    "head resting on one arm, eyes closed, peaceful; what the hands were holding lies on the ground beside them; nothing "
    "is upright; no wounds and no blood",
    "attacking: a wide, dynamic strike towards the opponent, body leaning into it",
    "casting a spell: arms and body gathering power, focused",
    "defending: braced and closed, shielding the body from a blow",
    "just hit: thrown slightly backwards, off balance, no wounds and no blood",
    "defeated and exhausted: down on the ground, eyes closed, peaceful, no wounds and no blood",
    "celebrating a victory: proud and happy",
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
    "1. One single figure, alone, with nothing cut off, seen in three-quarter view, {facing}. "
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
    return _POSES[part][1] if pose["words"] in _OLD_WORDS and part in _POSES else pose["words"]


# Gestures in a person's own words for which there is a mannequin all the same.
_GESTURE_GUIDES = (("in ginocchio", "in-ginocchio"), ("inginocchi", "in-ginocchio"), ("sedut", "seduto"),
                   ("sdraiat", "a-terra"), ("disteso", "a-terra"), ("distesa", "a-terra"), ("supin", "a-terra"))


def guide_of(subject: dict, part: str) -> str | None:
    """The mannequin that shows the pose (mannequin.py), if there is one: only for people."""
    if subject["kind"] != CHARACTER or part == KINDS[CHARACTER]["base"]:
        return None
    gesture = subject["parts"][part].get("gesture", "").lower()
    if gesture:
        return next((guide for word, guide in _GESTURE_GUIDES if word in gesture), None)
    return part if part in _POSES and pose_words(subject, part) == _POSES[part][1] else None


# A model given a picture and asked for "the same with another pose" retouches that
# picture: same legs, one arm more. So the figure arrives as a character sheet, which
# cannot be retouched into the answer, and the words ask for a new drawing.
NEW_POSE = (
    "The first attached picture is the character sheet of \"{name}\": whole figure and close-up. It says who this is, not "
    "how to stand. {description}\n"
    "Draw \"{name}\" again from scratch, in a new body position: {pose}.\n"
    "The gesture is the most important thing: strong, clear, readable from the outline alone, with the whole body taking "
    "part, from the feet to the head. Legs, torso, arms, head and clothes are all in a different position from the sheet. "
    "Face, hair, age, build, clothes, objects and colours are exactly those of the sheet; where the words and the sheet "
    "differ, the sheet is right. The body has the same number of arms, hands and legs as in the sheet. Each object of the "
    "sheet appears once and only once, with the same shape and length, in the same hand unless the pose says otherwise."
)
# With a mannequin the habit of retouching the first picture works for us: the first
# picture is the mannequin, already in the right position, and the figure is painted on it.
FROM_GUIDE = (
    "The first attached picture is a grey mannequin on a flat background. Turn that mannequin into \"{name}\": paint the "
    "character over it, keeping exactly the position and the size it has in the picture. Head, torso, hips, elbows, hands, "
    "knees and feet stay where the mannequin has them; the darker arm and leg are the ones nearer to us. Nothing grey "
    "remains. The gesture: {pose}.\n"
    "The second attached picture is the character sheet of \"{name}\": whole figure and close-up. {description}\n"
    "Take from the sheet only who this is: face, hair, age, build, clothes, objects and colours, all exactly the same. "
    "Never take from it how the body is placed. Where the words and the sheet differ, the sheet is right. If \"{name}\" "
    "has a different build from the mannequin, translate the gesture to that body. The body has the same number of arms, "
    "hands and legs as in the sheet. Each object of the sheet appears once and only once, with the same shape and length; "
    "clothes and hair fall as gravity wants in this position."
)


def prompt(subject: dict, part: str, style: str, has_base: bool, has_model: bool, note: str = "", size: int = 75) -> str:
    """The words for one picture.

    The pictures sent along are named by their order: first the subject itself
    (has_base; the mannequin of the pose, if any, before it), then the model of the style
    (has_model). `size` is how tall the figure stands, in hundredths of the picture.
    """
    kind, rules = subject["kind"], KINDS[subject["kind"]]
    guided = has_base and not note and guide_of(subject, part) is not None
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
            words = FROM_GUIDE if guided else NEW_POSE
            lines.append(words.format(name=subject["name"], description=subject["description"],
                                      pose=pose_words(subject, part).rstrip(".")))
    elif kind == PLACE:
        lines.append(f"The place, \"{subject['name']}\": {subject['description']}")
    else:
        lines.append(f"The figure, \"{subject['name']}\": {subject['description']}\nPose: {subject['parts'][part]['words']}.")
    if has_model:
        which = "third" if guided else "second" if has_base or note else "first"
        lines.append(f"The {which} attached picture is only the model of the style: copy its technique, lines, colours and "
                     "light. Do not copy what it shows.")
    if kind != PLACE:
        # Saying how tall it stands made even a figure on the ground stand.
        size = ("The figure is as large as the mannequin." if guided else
                f"If the figure stood upright it would be about {size}% of the height of the picture: sitting, kneeling, "
                "crouching or lying it takes up much less height, at the same scale.")
        facing = "placed and turned like the mannequin" if guided else f"turned towards the {rules['facing']} of the picture"
        lines.append(FIGURE_RULES.format(facing=facing, key=key, size=size))
    elif part == rules["base"]:
        lines.append(PLACE_RULES)
    else:
        ending = f" The {key} is perfectly uniform and never appears on the painted things." if is_cut(kind, part) else ""
        lines.append("Fixed rules: a wide 16:9 picture. No people, no animals, no text, no frame." + ending)
    return "\n".join(lines)
