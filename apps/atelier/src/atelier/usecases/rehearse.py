from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from atelier.domain.checks import could_not_run, problems_of
from atelier.domain.errors import Problems
from atelier.domain.events import Actor, Draft, Event, RehearsalFinished
from atelier.domain.plan import Plan
from atelier.ports import LoopStore, Shell


@dataclass(frozen=True)
class Rehearsal:
    """`passes_already` when no check that ran can tell the work from its absence."""

    event: Event
    passes_already: bool


def rehearse(
    slice_name: str,
    folder: Path,
    *,
    loops: LoopStore,
    shell: Shell,
    clock: Callable[[], datetime],
    immutable: Sequence[str] = (),
) -> Rehearsal:
    """Run the checks of a slice before the work, so a command that cannot run is found now.

    A check may fail here, because nothing is done yet. It may not fail to start.
    """
    plan = loops.load().plan
    slice = plan.slice(slice_name)
    if problems := problems_of(slice, immutable):
        raise Problems(f"the plan of {slice.id} needs changes", problems)
    new_files = plan.new_files(slice.id)
    exits, met, broken = {}, [], []
    for check in slice.checks:
        if not check.runs_alone:
            continue
        outcome = shell.run(check.text, folder)
        evidence = loops.keep_evidence("rehearsal", slice.id, check, outcome)
        if reason := could_not_run(outcome, new_files):
            broken.append(f"{check.id} could not run: {reason}; see {evidence}")
        elif outcome.exit is not None:
            exits[check.id] = outcome.exit
            met.append(check.is_met(outcome.exit, outcome.output))
    if broken:
        raise Problems(f"{slice.id} is not rehearsed", broken)
    data = RehearsalFinished(slice.fingerprint, exits)
    draft = Draft(data, Actor.MAIN, slice.id)
    (event,) = loops.extend(lambda loop: loop.admit([draft], clock()))
    return Rehearsal(event, bool(met) and all(met))


def slices_to_rehearse(plan: Plan, names: Sequence[str]) -> list[str]:
    return [plan.slice_id(name) for name in names] or list(plan.slices)
