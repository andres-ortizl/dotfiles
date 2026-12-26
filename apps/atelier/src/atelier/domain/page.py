"""What an agent can show a person. The data chooses the form of each piece, and nobody else does."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from itertools import pairwise
from string import ascii_uppercase

from atelier.domain.errors import AtelierError
from atelier.domain.report import Strict

# What fits side by side in a page of 728 px, and in the bars of a phone.
COLUMNS = 3
COLUMN_TITLE = 20
COLUMN_COST = 84
BARS = 6
BAR_WORD = 7
BAR_NAME = 21
BAR_DIGITS = 6
SERIES = 2


@dataclass(frozen=True)
class Option(Strict):
    """A choice and its cost; `image` is the path of a picture, and `alt` says what it shows."""

    title: str
    cost: str
    image: str | None = None
    alt: str | None = None


class DecisionForm(StrEnum):
    COLUMNS = "at-columns"
    ROWS = ""
    IMAGES = "at-visual"


@dataclass(frozen=True)
class Decision(Strict):
    """`recommend` is the letter of an option: A is the first one."""

    question: str
    problem: str
    options: tuple[Option, ...]
    recommend: str
    why: str
    no_reply: str

    def __post_init__(self) -> None:
        super().__post_init__()
        if not 2 <= len(self.options) <= len(ascii_uppercase):
            raise AtelierError("a decision has 2 to 26 options")
        if self.recommend not in self.letters:
            raise AtelierError(f"recommend is one of {', '.join(self.letters)}")
        if any(bool(option.image) != bool(option.alt) for option in self.options):
            raise AtelierError("an image needs its alt, and alt needs an image")
        if len({bool(option.image) for option in self.options}) > 1:
            raise AtelierError("every option has an image, or none has")

    @property
    def letters(self) -> tuple[str, ...]:
        return tuple(ascii_uppercase[: len(self.options)])

    @property
    def form(self) -> DecisionForm:
        if self.options[0].image:
            return DecisionForm.IMAGES
        fits = len(self.options) <= COLUMNS and all(
            len(option.title) <= COLUMN_TITLE
            and len(option.cost) <= COLUMN_COST
            and "\n" not in option.title + option.cost
            for option in self.options
        )
        return DecisionForm.COLUMNS if fits else DecisionForm.ROWS


@dataclass(frozen=True)
class Item(Strict):
    name: str
    values: tuple[float, ...]


class BarForm(StrEnum):
    VERTICAL = "at-vertical"
    HORIZONTAL = "at-horizontal"


@dataclass(frozen=True)
class Comparison(Strict):
    """Bars from zero for some named things; `series` names each value of an item, such as before and after."""

    title: str
    caption: str
    series: tuple[str, ...]
    items: tuple[Item, ...]

    def __post_init__(self) -> None:
        super().__post_init__()
        check_series(self.series, [item.values for item in self.items])
        if any(value < 0 for item in self.items for value in item.values):
            raise AtelierError("bars start at zero, so no value can be negative")

    @property
    def largest(self) -> float:
        return max(value for item in self.items for value in item.values) or 1

    @property
    def form(self) -> BarForm:
        digits = BAR_DIGITS // len(self.series)
        fits = len(self.items) <= BARS and all(
            len(item.name) <= BAR_NAME
            and all(len(word) <= BAR_WORD for word in item.name.split())
            and all(len(number(value)) <= digits for value in item.values)
            for item in self.items
        )
        return BarForm.VERTICAL if fits else BarForm.HORIZONTAL


@dataclass(frozen=True)
class Point(Strict):
    at: datetime
    values: tuple[float, ...]


@dataclass(frozen=True)
class Trend(Strict):
    """How one or two things change with time; each point has a value for each of the `series`."""

    title: str
    caption: str
    unit: str
    series: tuple[str, ...]
    points: tuple[Point, ...]

    def __post_init__(self) -> None:
        super().__post_init__()
        check_series(self.series, [point.values for point in self.points])
        times = [point.at for point in self.points]
        if len({time.tzinfo is None for time in times}) > 1:
            raise AtelierError("every time has its zone, or none has")
        if len(times) < 2 or any(a >= b for a, b in pairwise(times)):
            raise AtelierError("a trend needs two points or more, from old to new")

    @property
    def range(self) -> tuple[float, float]:
        """It always has the zero, so a small change does not look like a big one."""
        values = [value for point in self.points for value in point.values]
        low, high = min(0, *values), max(0, *values)
        return low, high if high > low else low + 1

    @property
    def is_one_day(self) -> bool:
        return self.points[0].at.date() == self.points[-1].at.date()


@dataclass(frozen=True)
class Moment(Strict):
    """`verdict` is one word that must stand out, such as `fix`."""

    at: str
    what: str
    text: str
    verdict: str | None = None


@dataclass(frozen=True)
class History(Strict):
    title: str
    moments: tuple[Moment, ...] = ()


@dataclass(frozen=True)
class Closing(Strict):
    changed: str
    checked: str
    not_checked: str


Component = Decision | Comparison | Trend | History | Closing


def check_series(series: tuple[str, ...], rows: list[tuple[float, ...]]) -> None:
    if not 1 <= len(series) <= SERIES:
        raise AtelierError(f"series has 1 or {SERIES} names")
    if not rows:
        raise AtelierError("there is nothing to draw")
    for values in rows:
        if len(values) != len(series):
            raise AtelierError(f"each one needs {len(series)} values, as series has")
        if not all(abs(value) < float("inf") for value in values):
            raise AtelierError("a value is not a number")


def number(value: float) -> str:
    """With a thin space between the thousands, which reads the same in every language."""
    text = f"{int(value):,}" if value == int(value) else f"{value:,}"
    return text.replace(",", "\N{NARROW NO-BREAK SPACE}")


def in_order(components: list[Component]) -> list[Component]:
    """A decision comes first, because it is what waits for the reader."""
    return sorted(components, key=lambda one: not isinstance(one, Decision))
