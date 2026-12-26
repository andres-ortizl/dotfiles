from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

from atelier.domain.assignment import (
    Assignment,
    asks_for_assignment,
    find_assignment,
    hands_in,
)
from atelier.domain.command import CommandRun
from atelier.domain.errors import AtelierError
from atelier.domain.events import CommandFinished, Draft, Event
from atelier.domain.loop import Loop
from atelier.ports import AgentStore, LoopStore

OpenLoop = Callable[[str], LoopStore]
Clock = Callable[[], datetime]


def record_command(
    run: CommandRun, agents: AgentStore, open_loop: OpenLoop, clock: Clock
) -> None:
    """Keep a command of an agent that has an assignment, from the one that asks for it."""
    given = find_assignment(run.output) if asks_for_assignment(run.command) else None
    if given:
        agents.assign(run.agent, given)
    assignment = given or agents.assignment_of(run.agent)
    if assignment is None:
        return
    if run.running:
        agents.keep_running(run, assignment)
    else:
        save([run], assignment, open_loop, clock)
        release_when_done([run], assignment, agents)


def record_background_commands(
    agent: str,
    finish: Callable[[Sequence[CommandRun]], Sequence[CommandRun]],
    agents: AgentStore,
    open_loop: OpenLoop,
    clock: Clock,
) -> None:
    """Keep the commands that an agent left in the background, now that it has stopped.

    A hook can make a stopped agent go on, and the same stop can come twice. So a command without
    an exit code is asked for again at the next stop. Each one belongs to the assignment that the
    agent had when it started.
    """
    running = agents.running(agent)
    failures = []
    for assignment in {given: None for _, given in running}:
        ended = finish([run for run, given in running if given == assignment])
        try:
            save(ended, assignment, open_loop, clock)
        except AtelierError as error:
            failures.append(error)
            continue
        agents.forget_running([run for run in ended if run.exit is not None])
        release_when_done(ended, assignment, agents)
    if failures:
        raise failures[0]


def release_when_done(
    runs: Sequence[CommandRun], assignment: Assignment, agents: AgentStore
) -> None:
    """An agent can live longer than its assignment: the main one goes on with other things.

    It can also have the next one already when a `submit` in the background ends.
    """
    for run in runs:
        if (
            hands_in(assignment, run.command, run.output)
            and agents.assignment_of(run.agent) == assignment
        ):
            agents.release(run.agent)


def save(
    runs: Sequence[CommandRun],
    assignment: Assignment,
    open_loop: OpenLoop,
    clock: Clock,
) -> None:
    loops = open_loop(assignment.loop)
    # Before the lock of `extend`: a long output takes a second to clean.
    outputs: list[Path | None] = []

    def change(loop: Loop) -> list[Event]:
        new = [
            (draft(run, assignment), output)
            for run, output in zip(runs, outputs, strict=True)
            if run.task is None or loop.is_news(run.agent, run.task, run.exit)
        ]
        events = loop.admit([draft for draft, _ in new], clock())
        for event, (_, output) in zip(events, new, strict=True):
            loops.keep_output(event.id, output)
        return events

    try:
        for run in runs:
            outputs.append(loops.stage_output(run.output) if run.output else None)
        loops.extend(change)
    finally:
        for output in filter(None, outputs):
            loops.drop_output(output)


def draft(run: CommandRun, assignment: Assignment) -> Draft:
    data = CommandFinished(
        command=run.command,
        cwd=run.cwd,
        output_lines=len(run.output.splitlines()),
        exit=run.exit,
        seconds=run.seconds,
        task=run.task,
    )
    return Draft(
        data, assignment.role, assignment.slice, run.agent, round=assignment.round
    )
