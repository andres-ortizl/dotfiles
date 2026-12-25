"""What the hook does with each command, with a loop in a temporary folder and agents in another."""

from dataclasses import replace

import pytest
from atelier.harness import CommandRun

from slices.domain.assignment import Assignment, assignment_line, find_assignment
from slices.domain.errors import SlicesError
from slices.domain.events import Actor, CommandFinished, NoteAdded
from slices.domain.redaction import Redactor
from slices.infrastructure.agent_folder import AgentFolder
from slices.usecases.record_commands import record_background_commands, record_command


class Hook:
    """The use cases with their stores, as the hook program joins them."""

    def __init__(self, folder, agents, now) -> None:
        self.folder = folder
        self.agents = agents
        self.now = now
        self.opened: list[str] = []

    def open_loop(self, path: str):
        self.opened.append(path)
        return self.folder

    def command(self, run: CommandRun) -> None:
        record_command(run, self.agents, self.open_loop, lambda: self.now)

    def stop(self, agent: str, finish) -> None:
        record_background_commands(
            agent, finish, self.agents, self.open_loop, lambda: self.now
        )

    def assign(self, agent: str, role: Actor = Actor.CODER, round: int = 1) -> None:
        text = assignment_line(
            Assignment(str(self.folder.path), "S1-first", role, round)
        )
        command = "slices assignment loop S1"
        self.command(CommandRun(agent, command, "/r", 0, 0.1, f"{text}\n\n# Goal\n"))

    def events(self):
        return self.folder.load().events


@pytest.fixture
def hook(folder, tmp_path, now) -> Hook:
    return Hook(folder, AgentFolder(tmp_path / "agents", Redactor()), now)


def run(agent: str = "a1", **facts) -> CommandRun:
    return replace(
        CommandRun(agent, "make test", "/repo", 0, 1.5, "one\ntwo\n"), **facts
    )


def test_an_agent_without_an_assignment_leaves_nothing(hook, tmp_path):
    hook.command(run())
    hook.stop("a1", lambda running: running)
    assert hook.opened == []
    assert not (tmp_path / "agents").exists()


def test_a_command_is_kept_with_its_agent_and_its_output(hook):
    hook.assign("a1", Actor.REVIEWER, round=2)
    hook.command(run(exit=1))
    (event,) = hook.events()
    assert event.data == CommandFinished("make test", "/repo", 2, 1, 1.5)
    assert (event.id, event.by, event.slice) == ("C1", Actor.REVIEWER, "S1-first")
    assert (event.agent, event.round) == ("a1", 2)
    assert (hook.folder.path / "outputs/C1.txt").read_text() == "one\ntwo\n"


def test_a_command_without_output_has_no_file(hook):
    hook.assign("a1")
    hook.command(run(output=""))
    (event,) = hook.events()
    assert isinstance(event.data, CommandFinished)
    assert event.data.output_lines == 0
    assert not (hook.folder.path / "outputs").exists()


def test_each_agent_has_its_own_assignment_and_the_last_one_counts(hook):
    hook.assign("a1", round=1)
    hook.assign("a2", Actor.REVIEWER)
    hook.command(run("a1"))
    hook.command(run("a2"))
    hook.assign("a1", round=2)
    hook.command(run("a1"))
    assert [(e.agent, e.by, e.round) for e in hook.events()] == [
        ("a1", Actor.CODER, 1),
        ("a2", Actor.REVIEWER, 1),
        ("a1", Actor.CODER, 2),
    ]


@pytest.mark.parametrize(
    "facts",
    [
        {"command": "cat notes.md"},
        {"command": "slices assignment loop S1", "exit": 1},
        {"command": "slices assignment --help", "output": "Usage: slices assignment"},
    ],
)
def test_only_an_assignment_that_was_given_counts(hook, facts):
    line = assignment_line(Assignment("/repo/loops/x", "S1-first", Actor.CODER, 1))
    hook.command(run(**{"output": line, **facts}))
    assert hook.agents.assignment_of("a1") is None


def test_background_commands_are_kept_when_their_agent_stops(hook):
    hook.assign("a1")
    hook.command(
        run(task="t1", running=True, exit=None, command="server --token abcdefgh")
    )
    hook.command(run(task="t2", running=True, exit=None))
    assert hook.events() == ()
    assert "abcdefgh" not in str(hook.agents.running("a1"))

    def finish(running):
        return [replace(r, running=False, exit=4, output="x") for r in running]

    hook.stop("a2", finish)
    assert hook.events() == ()
    hook.stop("a1", finish)
    hook.stop("a1", finish)
    data = [
        event.data for event in hook.events() if isinstance(event.data, CommandFinished)
    ]
    assert [(d.exit, d.background) for d in data] == [(4, True), (4, True)]
    assert (hook.folder.path / "outputs/C2.txt").read_text() == "x"


def test_background_commands_wait_when_the_loop_cannot_take_them(hook):
    hook.assign("a1")
    hook.command(run(task="t1", running=True))
    hook.folder.log.write_text("damaged\n")
    with pytest.raises(SlicesError):
        hook.stop("a1", lambda running: running)
    assert len(hook.agents.running("a1")) == 1


def test_commands_and_the_rest_count_on_their_own(hook, note):
    hook.assign("a1")
    note("one")
    hook.command(run())
    hook.command(run())
    note("two")
    ids = [event.id for event in hook.events()]
    assert ids == ["L1", "C1", "C2", "L2"]
    assert isinstance(hook.events()[-1].data, NoteAdded)


def test_an_agent_cannot_leave_its_folder(hook):
    with pytest.raises(SlicesError, match="not a safe file name"):
        hook.command(run("../a1"))


def test_the_line_of_an_assignment_can_be_read_back():
    assignment = Assignment("/a folder/loops/x", "S1-first", Actor.EXPLORER, 3)
    line = assignment_line(assignment)
    assert line == "Assignment: S1-first, explorer, round 3, loop /a folder/loops/x"
    assert find_assignment(f"Built atelier\n{line}\n\ntext") == assignment
    assert find_assignment(f"> {line}") is None
