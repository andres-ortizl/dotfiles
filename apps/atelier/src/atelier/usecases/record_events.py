from collections.abc import Callable, Sequence
from datetime import datetime

from atelier.domain.events import Draft, Event
from atelier.ports import LoopStore


def record_events(
    drafts: Sequence[Draft], loops: LoopStore, clock: Callable[[], datetime]
) -> Sequence[Event]:
    return loops.extend(lambda loop: loop.admit(drafts, clock()))
