"""What an agent can show a person. The data chooses the form of each piece, and nobody else does."""

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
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
# Names and readings that stay side by side in a column narrower than 620 px.
MEASURE_WORD = 8
STATE_WORD = 9
# States turn by 90 degrees only when this many fit across 320 px.
TURNED_ITEMS = range(2, 4)
TURNED_SERIES = 6
# The bar area of the narrowest band chart and the height of the columns, in px.
BAND_LENGTH = 168
STACK_HEIGHT = 144
STROKE = 2
BAND_SERIES = 8
STACK_SERIES = 10
STACK_DIGITS = 6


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


class TotalForm(StrEnum):
    TABLE = ""
    BANDS = "at-bands"
    STACKS = "at-bands at-stacks"


@dataclass(frozen=True)
class Comparison(Strict):
    """Bars from zero for some named things; `series` names each value of an item, such as before and after.

    `total` names the whole, and says that the items are its parts: none overlaps, and none is left out.
    """

    title: str
    caption: str
    series: tuple[str, ...]
    items: tuple[Item, ...]
    total: str | None = None

    def __post_init__(self) -> None:
        super().__post_init__()
        check_series(self.series, [item.values for item in self.items])
        if any(value < 0 for item in self.items for value in item.values):
            raise AtelierError("bars start at zero, so no value can be negative")
        if self.total is not None:
            check_names(self.series)

    @property
    def totals(self) -> tuple[float, ...]:
        columns = zip(*(item.values for item in self.items), strict=True)
        return tuple(float(sum(map(exact, column))) for column in columns)

    def share(self, value: float, series: int) -> str | None:
        """Of the total of its series, which has no shares when it is zero."""
        total = self.totals[series]
        if not total:
            return None
        percent = 100 * exact(value) / exact(total)
        if 0 < percent < Decimal("0.5"):
            return "<1%"
        return f"{percent.quantize(Decimal(1), ROUND_HALF_UP)}%"

    @property
    def total_form(self) -> TotalForm:
        totals = self.totals
        parts = [value for item in self.items for value in item.values if value]
        if not 2 <= len(self.items) <= 3 or not parts:
            return TotalForm.TABLE
        smallest = min(parts) / max(totals)
        if smallest * BAND_LENGTH < STROKE:
            return TotalForm.TABLE
        written = [*totals, *(value for item in self.items for value in item.values)]
        stacks = (
            len(self.series) == 2
            and all(totals)
            and smallest * STACK_HEIGHT >= STROKE
            and all(len(name) <= STACK_SERIES for name in self.series)
            and all(len(number(value)) <= STACK_DIGITS for value in written)
        )
        return TotalForm.STACKS if stacks else TotalForm.BANDS

    @property
    def has_long_series(self) -> bool:
        return any(len(name) > BAND_SERIES for name in self.series)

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


class Goal(StrEnum):
    HIGHER = "higher"
    LOWER = "lower"


class Evidence(StrEnum):
    """What the repeats let a person say about a change."""

    NO_DATA = "no data"
    SAME = "same"
    NO_REPEATS = "no repeats"
    WITHIN = "within spread"
    BEYOND = "beyond spread"


@dataclass(frozen=True)
class Measure(Strict):
    """One thing observed twice; null is no observation.

    `of` is the base of a count. `repeats` are more readings of the first observation's conditions.
    """

    name: str
    values: tuple[float | None, ...]
    better: Goal
    unit: str | None = None
    of: int | None = None
    repeats: tuple[float, ...] | None = None

    def __post_init__(self) -> None:
        super().__post_init__()
        if len(self.values) != 2:
            raise AtelierError(f"{self.name} needs two values")
        if self.unit is not None and self.of is not None:
            raise AtelierError(f"{self.name} has unit or of, not both")
        if self.repeats is not None and not self.repeats:
            raise AtelierError("repeats has one reading or more")
        readings = [v for v in (*self.values, *(self.repeats or ())) if v is not None]
        check_finite(readings)
        if self.of is None:
            return
        if self.of <= 0:
            raise AtelierError("of is a positive whole number")
        if any(not (0 <= v <= self.of and v == int(v)) for v in readings):
            raise AtelierError(f"each reading is a whole number from 0 to {self.of}")

    @property
    def difference(self) -> float | None:
        first, last = self.values
        return None if first is None or last is None else minus(last, first)

    @property
    def spread(self) -> float | None:
        """Of the reference and its repeats, which are readings of the same conditions."""
        reference = self.values[0]
        if reference is None or self.repeats is None:
            return None
        readings = (reference, *self.repeats)
        return minus(max(readings), min(readings))

    @property
    def evidence(self) -> Evidence:
        difference, spread = self.difference, self.spread
        if difference is None:
            return Evidence.NO_DATA
        if not difference:
            return Evidence.SAME
        if spread is None:
            return Evidence.NO_REPEATS
        return Evidence.BEYOND if abs(difference) > spread else Evidence.WITHIN

    @property
    def is_better(self) -> bool | None:
        """Null when nothing lets a person say better or worse."""
        difference = self.difference
        if difference is None or self.evidence is not Evidence.BEYOND:
            return None
        return (difference > 0) == (self.better is Goal.HIGHER)

    def with_unit(self, text: str) -> str:
        return f"{text} {self.unit}" if self.unit else text

    def reading(self, value: float) -> str:
        if self.of is not None:
            return f"{number(value)} / {number(self.of)}"
        return self.with_unit(number(value))


class MeasuresForm(StrEnum):
    TABLE = ""
    LONG = "at-long"


@dataclass(frozen=True)
class Measures(Strict):
    """The same two observations of things that do not share a scale."""

    title: str
    caption: str
    series: tuple[str, ...]
    items: tuple[Measure, ...]

    def __post_init__(self) -> None:
        super().__post_init__()
        if len(self.series) != 2:
            raise AtelierError("series has two names")
        check_names(self.series)
        if not self.items:
            raise AtelierError("there is nothing to draw")

    @property
    def form(self) -> MeasuresForm:
        written = [
            *self.series,
            *(
                item.reading(value)
                for item in self.items
                for value in item.values
                if value is not None
            ),
        ]
        is_long = any(len(text) > MEASURE_WORD for text in written)
        return MeasuresForm.LONG if is_long else MeasuresForm.TABLE


class Net(StrEnum):
    """The last observation against the first one."""

    WORSE = "worse"
    BETTER = "better"
    TIED = "tied"
    UNRANKED = "unranked"
    MISSING = "missing"
    SAME = "same"


@dataclass(frozen=True)
class Observed(Strict):
    """The state of one thing in each observation; null is no observation."""

    name: str
    values: tuple[str | None, ...]

    def __post_init__(self) -> None:
        super().__post_init__()
        if any(value is not None and not value.strip() for value in self.values):
            raise AtelierError(f"{self.name} has an empty state")

    @property
    def is_steady(self) -> bool:
        return None not in self.values and len(set(self.values)) == 1


class StatesForm(StrEnum):
    PAIR = "at-pair"
    LONG_PAIR = "at-pair at-long"
    ROWS = "at-rows"
    TURNED = "at-rows at-turned"


@dataclass(frozen=True)
class States(Strict):
    """`order` has groups of states from the worst to the best; a state outside it has no rank."""

    title: str
    caption: str
    series: tuple[str, ...]
    items: tuple[Observed, ...]
    order: tuple[tuple[str, ...], ...] | None = None

    def __post_init__(self) -> None:
        super().__post_init__()
        if not 2 <= len(self.series) <= 4:
            raise AtelierError("series has 2 to 4 names")
        check_names(self.series)
        if not self.items:
            raise AtelierError("there is nothing to draw")
        if any(len(item.values) != len(self.series) for item in self.items):
            raise AtelierError(f"each one needs {len(self.series)} values")
        if len({item.name for item in self.items}) < len(self.items):
            raise AtelierError("the names of the items differ")
        ranked = [state for group in self.order or () for state in group]
        if any(not group for group in self.order or ()):
            raise AtelierError("order has an empty group")
        if len(set(ranked)) < len(ranked):
            raise AtelierError("a state is only once in order")

    def net(self, item: Observed) -> Net:
        first, last = item.values[0], item.values[-1]
        if first is None or last is None:
            return Net.MISSING
        if first == last:
            return Net.SAME
        ranks = {
            state: rank
            for rank, group in enumerate(self.order or ())
            for state in group
        }
        if first not in ranks or last not in ranks:
            return Net.UNRANKED
        if ranks[first] == ranks[last]:
            return Net.TIED
        return Net.BETTER if ranks[last] > ranks[first] else Net.WORSE

    @property
    def groups(self) -> tuple[tuple[Observed, ...], tuple[Observed, ...]]:
        """The rows with a change or a gap, and the others."""
        return (
            tuple(item for item in self.items if not item.is_steady),
            tuple(item for item in self.items if item.is_steady),
        )

    @property
    def counts(self) -> tuple[tuple[Net, int], ...]:
        nets = [self.net(item) for item in self.items]
        return tuple((net, nets.count(net)) for net in Net if net in nets)

    @property
    def form(self) -> StatesForm:
        states = [value for item in self.items for value in item.values if value]
        short_states = all(len(state) <= STATE_WORD for state in states)
        if len(self.series) == 2:
            fits = short_states and all(len(one) <= STATE_WORD for one in self.series)
            return StatesForm.PAIR if fits else StatesForm.LONG_PAIR
        turns = (
            len(self.items) in TURNED_ITEMS
            and len(self.series) > len(self.items)
            and all(len(name) <= TURNED_SERIES for name in self.series)
            and all(len(item.name) <= STATE_WORD for item in self.items)
            and short_states
            and not all(self.groups)
        )
        return StatesForm.TURNED if turns else StatesForm.ROWS


Component = Decision | Comparison | Measures | States | Trend | History | Closing


def check_names(series: tuple[str, ...]) -> None:
    if any(not name.strip() for name in series):
        raise AtelierError("series has an empty name")
    if len(set(series)) < len(series):
        raise AtelierError("the names of the series differ")


def check_finite(values: list[float] | tuple[float, ...]) -> None:
    if not all(abs(value) < float("inf") for value in values):
        raise AtelierError("a value is not a number")


def exact(value: float) -> Decimal:
    """As the data writes it, so that a sum or a difference has no binary noise."""
    return Decimal(repr(value))


def minus(a: float, b: float) -> float:
    return float(exact(a) - exact(b))


def check_series(series: tuple[str, ...], rows: list[tuple[float, ...]]) -> None:
    if not 1 <= len(series) <= SERIES:
        raise AtelierError(f"series has 1 or {SERIES} names")
    if not rows:
        raise AtelierError("there is nothing to draw")
    for values in rows:
        if len(values) != len(series):
            raise AtelierError(f"each one needs {len(series)} values, as series has")
        check_finite(values)


def number(value: float) -> str:
    """With a thin space between the thousands, which reads the same in every language."""
    text = f"{int(value):,}" if value == int(value) else f"{value:,}"
    return text.replace(",", "\N{NARROW NO-BREAK SPACE}")


def in_order(components: list[Component]) -> list[Component]:
    """A decision comes first, because it is what waits for the reader."""
    return sorted(components, key=lambda one: not isinstance(one, Decision))
