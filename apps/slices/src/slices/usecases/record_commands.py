from collections.abc import Callable, Sequence
from datetime import datetime

from atelier.harness import CommandRun

from slices.domain.assignment import Assignment, find_assignment
from slices.domain.events import CommandFinished, Draft, Event
from slices.domain.loop import Loop
from slices.ports import AgentStore, LoopStore

OpenLoop = Callable[[str], LoopStore]
Clock = Callable[[], datetime]


def record_command(
    run: CommandRun, agents: AgentStore, open_loop: OpenLoop, clock: Clock
) -> None:
    """Keep a command of an agent that has an assignment; the assignment is a command too."""
    asked = "slices assignment" in run.command and run.exit == 0
    if asked and (assignment := find_assignment(run.output)):
        agents.assign(run.agent, assignment)
        return
    assignment = agents.assignment_of(run.agent)
    if assignment is None:
        return
    if run.running:
        agents.keep_running(run)
    else:
        save([run], assignment, open_loop, clock)


def record_background_commands(
    agent: str,
    finish: Callable[[Sequence[CommandRun]], Sequence[CommandRun]],
    agents: AgentStore,
    open_loop: OpenLoop,
    clock: Clock,
) -> None:
    """Keep the commands that an agent left in the background, now that it has stopped."""
    assignment = agents.assignment_of(agent)
    running = agents.running(agent)
    if assignment is None or not running:
        return
    save(finish(running), assignment, open_loop, clock)
    agents.forget_running(running)


def save(
    runs: Sequence[CommandRun],
    assignment: Assignment,
    open_loop: OpenLoop,
    clock: Clock,
) -> None:
    loops = open_loop(assignment.loop)

    def change(loop: Loop) -> list[Event]:
        events = loop.admit([draft(run, assignment) for run in runs], clock())
        for event, run in zip(events, runs, strict=True):
            if run.output:
                loops.save_output(event.id, run.output)
        return events

    loops.extend(change)


def draft(run: CommandRun, assignment: Assignment) -> Draft:
    data = CommandFinished(
        command=run.command,
        cwd=run.cwd,
        output_lines=len(run.output.splitlines()),
        exit=run.exit,
        seconds=run.seconds,
        background=run.task is not None,
    )
    return Draft(
        data, assignment.role, assignment.slice, run.agent, round=assignment.round
    )
