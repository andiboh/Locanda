"""The master's story, live: on the TV sentence by sentence, while it is written.

Without streaming a master turn goes like this: the model thinks, writes the
whole answer, the server receives it all at once, sends it to the TV, and
only then the voice asks Google for the first sentence. At the table that is
a long silence followed by a wall of text.

With streaming the API sends the answer in small pieces (deltas) while the
model writes it. We collect them here and, every time a sentence is complete,
we send the TV what is ready so far. The TV shows it and the voice starts
reading the first sentence while the model is still writing the third.

Three rules keep the rest of the Locanda working:
- Only whole sentences go to the TV: half a word would be read aloud badly.
- The "Tocca a" line never goes to the TV: it is for the server only.
- A new piece of story waits until the TV has finished reading the one
  before (wait_reading), as the dice do: no paragraph is ever skipped.

Each piece has a number (its id). When the piece is complete, the normal
"voce" event carries the same number in "live": the TV knows it already has
that text on screen and only takes the final version and the reading_id.
"""

import re

from app import cues as stage, moments, shots
from app.stanze import Stanza

# The end of a sentence: its punctuation, an optional closing quote, then a
# space or a new line. A new line alone ends a piece too (a line of dialogue
# that closes without a full stop).
SENTENCE_END = re.compile(r"[.!?…]+[\"»”')]*(?=\s)|\n")
CLOSED = ".!?…»\"'"


def visible_with_cues(text: str) -> tuple[str, list[dict]]:
    """The part of a story being written that can already go on screen, and its directions."""
    cut = 0
    for match in SENTENCE_END.finditer(text):
        cut = match.end()
    lines = [line for line in text[:cut].split("\n")
             if not line.strip().strip("*_ ").lower().startswith("tocca a")]
    # The camera and key moment lines are directions, not story (app/cues.py).
    return stage.split("\n".join(lines).strip())


def visible_part(text: str) -> str:
    """The part of a story being written that can already go on screen."""
    return visible_with_cues(text)[0]


class LiveStory:
    """The piece of story being written in this master turn."""

    def __init__(self, stanza: Stanza, notify) -> None:
        self.stanza = stanza
        self.notify = notify
        self.raw = ""     # everything written so far in this piece
        self.sent = ""    # what the TV already has
        self.id: int | None = None

    def begin_block(self) -> None:
        """A new text block starts: it goes after the others, as testo_di joins them.

        A sentence cut in half (the ending, "...e la partita") continues on the
        same line, as join_text does with the final text.
        """
        tail = self.raw.rstrip()
        if tail:
            self.raw = tail + ("\n\n" if tail[-1] in CLOSED else " ")

    async def add(self, delta: str) -> None:
        """A few more words from the model. If a sentence is complete, the TV gets it."""
        self.raw += delta
        shown, directions = visible_with_cues(self.raw)
        if len(shown) <= len(self.sent):
            return
        if self.id is None:
            # The first sentence of a new piece: the TV first finishes reading the last one.
            await self.stanza.wait_reading()
            self.stanza.story_serial += 1
            self.id = self.stanza.story_serial
        self.sent = shown
        self.stanza.live_text = shown
        # The directions travel with the text: the camera can move while the story arrives.
        message = {"tipo": "racconto", "id": self.id, "testo": shown}
        if directions:
            message["cues"] = directions
            # A key moment without its image: Gemini starts now, while the voice reads.
            moments.paint_missing(self.stanza, shown, directions, complete=False)
            # A shot not painted yet ([scena: ...]): Gemini starts now, before the voice gets there.
            shots.on_story(self.stanza, shown, directions, complete=False)
        await self.notify(message)

    def close(self) -> int | None:
        """The piece is complete: returns its number (None if nothing was sent) and starts over."""
        number = self.id
        self.raw, self.sent, self.id = "", "", None
        return number

    async def drop(self) -> None:
        """The turn failed halfway: the TV takes the unfinished piece away."""
        number = self.close()
        if number is not None:
            await self.notify({"tipo": "racconto", "id": number, "annullato": True})
