"""Seasonal themes: a theme that becomes the default only for a while.

In December the Locanda dresses up for Christmas by itself: the home page and
every room that never chose a theme of its own use the Christmas theme. On
the first of January everything goes back to the usual Locanda, with nobody
touching anything. A room whose theme was chosen on the TV keeps its choice
all year round: a season is only a default, never an order.

A season is a period of the year (from a day to a day, both included) with a
theme and a look for the home page: the drawn background, the weather over it
and a line of welcome. To add a new season (Halloween, carnival) it is enough
to add a line to SEASONS and, if it needs new colours, a theme in style.css.

LOCANDA_OGGI=2026-12-25 in the .env pretends that today is another day: it
serves to see a season before it comes, or again after it has gone.
"""

import os
from dataclasses import asdict, dataclass
from datetime import date

BASE_THEME = "locanda"


@dataclass(frozen=True)
class Season:
    id: str
    name: str
    theme: str
    start: tuple[int, int]   # (month, day), included
    end: tuple[int, int]     # (month, day), included; may be in the next year
    # The home page: background drawn by sfondi.js, weather drawn by atmosphere.js.
    place: str = "locanda"
    moment: str = "notte"
    weather: str = "sereno"
    greeting: str = ""

    def contains(self, day: date) -> bool:
        today = (day.month, day.day)
        if self.start <= self.end:
            return self.start <= today <= self.end
        # A season across New Year (for example from the 20th of December to
        # the 6th of January): it is either after the start or before the end.
        return today >= self.start or today <= self.end


SEASONS = [
    Season(id="natale", name="Natale", theme="natale", start=(12, 1), end=(12, 31),
           place="villaggio", moment="notte", weather="neve",
           greeting="Buone feste dalla Locanda: fuori nevica, dentro il fuoco è acceso."),
]


def today() -> date:
    """Today, or the day written in LOCANDA_OGGI (to try a season out of time)."""
    pretend = os.environ.get("LOCANDA_OGGI", "").strip()
    if pretend:
        try:
            return date.fromisoformat(pretend)
        except ValueError:
            pass  # a wrong date in the .env must not stop the Locanda
    return date.today()


def current(day: date | None = None) -> Season | None:
    """The season of that day (today if not said), or None out of every season."""
    day = day or today()
    return next((s for s in SEASONS if s.contains(day)), None)


def default_theme(day: date | None = None) -> str:
    """The theme a room uses when nobody chose one: the season's, or the usual one."""
    season = current(day)
    return season.theme if season else BASE_THEME


def for_home(day: date | None = None) -> dict | None:
    """What the home page needs to dress up, or None out of every season."""
    season = current(day)
    return asdict(season) if season else None
