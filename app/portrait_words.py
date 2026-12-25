"""The words and the prices of the portraits: what every server that draws them must know.

No files, no network and no libraries here: this module also travels to Cloudflare
with the online shops (online/prepare.py). The work is in app/portraits.py.
"""

# The model can be changed from .env: Google renames its image models often.
DEFAULT_MODEL = "gemini-3.1-flash-image"
# Dollars per image, only to show an estimate (Google prices, December 2026).
PRICE_PER_IMAGE = {"gemini-3.1-flash-image": 0.067, "gemini-3.1-flash-lite-image": 0.034,
                   "gemini-nano-banana-2.1": 0.034, "gemini-3-pro-image": 0.134}
# A limit is in euros and Google counts in dollars. We count one dollar as one euro
# and add a margin to each portrait, for taxes and for the words that travel with the
# picture: the real bill should stay below the limit.
MARGIN = 1.2
EXTENSIONS = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}

# The house style, in two pieces. STYLE opens the request; RULES closes it, after
# the description, because image models give most weight to what they read last:
# a description can change who the character is, never how the portrait is made.
# The frame is not asked for: the app draws it (see .ritratto in style.css), so it
# is the same for everyone to the pixel. And the background is one plain colour,
# the same as the drawn faces (PARCHMENT in comic.js): models do not reliably make
# transparent images, but they do make a flat colour.
BACKGROUND_COLOUR = "#EADBC0"

STYLE = (
    "A square comic book character portrait, bust from the chest up, facing the viewer. Style: "
    "a classic American comic, bold black ink outlines, rich flat colours with cel shading and "
    "a fine halftone dot texture, warm lantern-lit palette. The world is medieval fantasy: "
    "clothes, armour and tools belong to a storybook middle ages. Iconic character design, "
    "instantly recognisable even as a small icon: a strong simple silhouette, a confident pose "
    "and expression, and one or two signature details (a hat, a staff, a lantern, a scar) that "
    "say at a glance who this is."
)

RULES = (
    "Fixed rules, more important than anything above: "
    f"1. The background is one plain flat colour, warm parchment {BACKGROUND_COLOUR}, perfectly "
    "uniform from edge to edge: no scenery, no room, no furniture, no objects, no gradient, no "
    "cast shadow behind the character. "
    "2. No frame, no border, no rounded corners, no vignette: the artwork fills the whole square "
    "edge to edge, and the head and shoulders are centred with a little space above the head. "
    "3. The same comic style as described above, whatever the character or the reference image. "
    "4. Friendly and warm, suitable for a family game night with small children: nothing scary "
    "or violent. 5. No text, no letters, no signatures, no speech balloons. "
    "6. Never draw a frame, a border, a panel outline or a card edge, even if an attached "
    "image has one: the app adds its own frame."
)


# What to do with an image given with the request.
REFERENCE_FACE = "volto"       # a photo: the portrait must resemble that person
REFERENCE_DRAWING = "disegno"  # a drawing: redraw it in the house style, keeping it


def prompt(name: str, description: str, is_master: bool, reference: str | None,
           innkeeper: bool = False) -> str:
    who = description.strip() or name
    if innkeeper:
        who = f"{who}. They are the innkeeper of the inn, who greets the travellers and gives them their quests"
    elif is_master:
        who = f"{who}. They are the storyteller of the game, the dungeon master"
    text = f"{STYLE}\nThe character: {name}. {who}."
    if reference == REFERENCE_FACE:
        text += ("\nUse the attached photo only as a reference for the face: keep the person "
                 "recognisable, but draw them as the comic character described.")
    elif reference == REFERENCE_DRAWING:
        text += ("\nThe attached image is a drawing of this character made by a player. Redraw it "
                 "in the style above, keeping the same character: face, hair, clothes, colours, "
                 "pose and the details that make it theirs. Change the style, not the character.")
    return f"{text}\n{RULES}"
