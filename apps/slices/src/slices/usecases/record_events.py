from collections.abc import Callable, Sequence
from datetime import datetime

from slices.domain.events import Draft, Event
from slices.ports import LoopStore


def record_events(
    drafts: Sequence[Draft], loops: LoopStore, clock: Callable[[], datetime]
) -> Sequence[Event]:
    return loops.extend(lambda loop: loop.admit(drafts, clock()))
