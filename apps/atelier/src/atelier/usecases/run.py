"""Start the agents of a slice one after another, each in the harness that its role has."""

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from atelier.domain.agents import Agents, choose_agent
from atelier.domain.errors import AtelierError
from atelier.domain.events import Actor, AssignmentIssued
from atelier.domain.loop import Loop
from atelier.domain.progress import WORK_PASSED, Progress, State
from atelier.ports import AgentRunner, LoopStore, Repository
from atelier.usecases.assign import Work, assign
from atelier.usecases.track import next_step


@dataclass(frozen=True)
class Run:
    folder: Path
    loops: LoopStore
    repository: Repository
    runner: AgentRunner
    clock: Callable[[], datetime]
    report: Callable[[str], None]
    agents: Agents
    """The ones of the repository; the plan can name others."""
    base: str | None = None


def run_slices(names: Sequence[str], run: Run) -> list[str]:
    """Take each slice as far as it goes without the user, all at once; gives what went wrong."""
    loop = run.loops.load()
    chosen = [loop.plan.slice_id(name) for name in names] or ready(loop)
    if not chosen:
        raise AtelierError(
            "no slice can start now; `atelier status` says what each waits for."
            " Name a slice to start its agent again"
        )
    for role in (Actor.CODER, Actor.REVIEWER):
        run.runner.check(role, choose_agent(role, loop.plan.agents, run.agents))

    def one(slice_id: str) -> str | None:
        try:
            with run.loops.one_run(slice_id):
                end = run_slice(slice_id, run, apart=len(chosen) > 1)
            run.report(f"{slice_id}: {end}")
        except AtelierError as error:
            return f"{slice_id}: {error}"
        return None

    with ThreadPoolExecutor(len(chosen)) as pool:
        try:
            return [problem for problem in pool.map(one, chosen) if problem]
        except BaseException:
            run.runner.stop()
            raise


def ready(loop: Loop) -> list[str]:
    """Not one with an agent that can still be at work."""
    found = []
    for slice_id in loop.plan.slices:
        progress = loop.progress(slice_id)
        if progress.open_assignment:
            continue
        role = next_role(progress)
        if role is Actor.CODER:
            try:
                loop.coding_round(progress)
            except AtelierError:
                continue
        if role:
            found.append(slice_id)
    return found


def next_role(progress: Progress) -> Actor | None:
    """Nobody, when the slice passed or waits for the user."""
    if progress.state in (State.TO_REVIEW, State.REVIEWING):
        return Actor.REVIEWER
    if progress.state in (*WORK_PASSED, State.BLOCKED) or not progress.is_answered:
        return None
    return Actor.CODER


def run_slice(slice_id: str, run: Run, *, apart: bool) -> str:
    """The rounds have a limit, and an agent that hands nothing in ends the run."""
    while True:
        loop = run.loops.load()
        progress = loop.progress(slice_id)
        role = next_role(progress)
        if not role:
            return next_step(loop, progress, [])
        base = None if progress.last(AssignmentIssued) else run.base
        work = assign(
            slice_id,
            role,
            run.folder,
            loops=run.loops,
            repository=run.repository,
            clock=run.clock,
            base=base,
            apart=apart,
        )
        start_agent(work, loop.plan.agents, run)


def start_agent(work: Work, agents: Agents, run: Run) -> None:
    given = work.assignment
    choice = choose_agent(given.role, agents, run.agents)
    before = run.loops.load().progress(given.slice).open_assignment
    who = f"the {given.role} of round {given.round}"
    run.report(f"{given.slice}: {who} starts, with {choice}")
    outcome = run.runner.run(choice, given, Path(work.issued.worktree))
    log = run.loops.keep_log(
        given.slice, f"{given.role}-r{given.round}.log", outcome.output
    )
    after = run.loops.load().progress(given.slice).open_assignment
    if after and before and after.id == before.id:
        raise AtelierError(
            f"{who} ended without a report (exit {outcome.exit}); see {log}"
        )
