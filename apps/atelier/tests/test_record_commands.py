"""What the hook does with each command, with a loop in a temporary folder and agents in another."""

from dataclasses import replace

import pytest

from atelier.domain.assignment import Assignment, assignment_line, find_assignment
from atelier.domain.command import CommandRun
from atelier.domain.errors import AtelierError
from atelier.domain.events import Actor, CommandFinished, Event
from atelier.domain.redaction import Redactor
from atelier.infrastructure.agent_folder import AgentFolder
from atelier.usecases.queries import search_commands
from atelier.usecases.record_commands import record_background_commands, record_command

ASK = "atelier assignment loop S1"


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
        self.command(CommandRun(agent, ASK, "/r", 0, 0.1, f"{text}\n\n# Goal\n"))

    def events(self) -> list[Event]:
        """The commands, without the ones that asked for an assignment."""
        events = search_commands(self.folder.load())
        return [event for event in events if command_of(event).command != ASK]

    def output(self, event: Event) -> str:
        return (self.folder.path / f"outputs/{event.id}.txt").read_text()


def command_of(event: Event) -> CommandFinished:
    assert isinstance(event.data, CommandFinished)
    return event.data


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
    assert (event.id, event.by, event.slice) == ("C2", Actor.REVIEWER, "S1-first")
    assert (event.agent, event.round) == ("a1", 2)
    assert hook.output(event) == "one\ntwo\n"


def test_a_command_without_output_has_no_file(hook):
    hook.assign("a1")
    left_by_a_crash = hook.folder.path / "outputs/C2.txt"
    left_by_a_crash.write_text("of another command")
    hook.command(run(output=""))
    (event,) = hook.events()
    assert command_of(event).output_lines == 0
    assert not left_by_a_crash.exists()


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
        {"command": "rg 'atelier assignment' docs"},
        {"command": "atelier assignment --help", "output": "Usage: atelier assignment"},
    ],
)
def test_only_an_assignment_that_was_given_counts(hook, facts):
    line = assignment_line(Assignment("/repo/loops/x", "S1-first", Actor.CODER, 1))
    hook.command(run(**{"output": line, **facts}))
    assert hook.agents.assignment_of("a1") is None


@pytest.mark.parametrize(
    "command",
    [
        "atelier assignment x S1 && make test",
        "cd /repo && ~/.local/bin/atelier assignment x S1; make test",
        "export A=1\natelier assignment x S1 | head -40",
        "uv run atelier  assignment x S1",
        "FOO=1 atelier assignment x S1",
        'text=$(atelier assignment x S1); echo "$text"',
        "if true; then atelier assignment x S1; fi",
    ],
)
def test_an_assignment_counts_whatever_comes_with_it(hook, command):
    """The exit code is of the whole line, so a test that fails there says nothing about it."""
    line = assignment_line(Assignment(str(hook.folder.path), "S1", Actor.CODER, 1))
    hook.command(run(command=command, exit=2, output=f"{line}\nfailed"))
    hook.command(run())
    assert [command_of(e).command for e in hook.events()] == [command, "make test"]


def test_background_commands_are_kept_when_their_agent_stops(hook):
    hook.assign("a1")
    secret = run(task="t1", running=True, exit=None, command="x --token abcdefgh")
    hook.command(secret)
    hook.command(run(task="t2", running=True, exit=None))
    assert hook.events() == []
    assert "abcdefgh" not in str(hook.agents.running("a1"))

    hook.stop("a2", ended_with(4))
    assert hook.events() == []
    hook.stop("a1", ended_with(4))
    hook.stop("a1", ended_with(4))
    events = hook.events()
    assert [(command_of(e).exit, command_of(e).task) for e in events] == [
        (4, "t1"),
        (4, "t2"),
    ]
    assert [hook.output(event) for event in events] == ["x", "x"]


def ended_with(code: int | None):
    return lambda running: [
        replace(run, running=False, exit=code, output="x") for run in running
    ]


def test_two_stops_at_once_keep_a_background_command_once(hook):
    hook.assign("a1")
    hook.command(run(task="t1", running=True, exit=None))

    def finish(running):
        hook.stop("a1", ended_with(4))
        return ended_with(4)(running)

    hook.stop("a1", finish)
    assert len(hook.events()) == 1
    assert len(hook.folder.load().events) == 2
    assert len(list((hook.folder.path / "outputs").iterdir())) == 2


def test_two_agents_can_use_the_same_name_for_a_task(hook):
    for agent in ("a1", "a2"):
        hook.assign(agent)
        hook.command(run(agent, task="t1", running=True, exit=None))
        hook.stop(agent, ended_with(0))
    assert [event.agent for event in hook.events()] == ["a1", "a2"]


def test_a_background_command_belongs_to_the_work_that_started_it(hook):
    hook.assign("a1", round=1)
    hook.command(run(task="t1", running=True, exit=None))
    hook.assign("a1", round=2)
    hook.command(run(task="t2", running=True, exit=None))
    hook.stop("a1", ended_with(0))
    assert [(command_of(e).task, e.round) for e in hook.events()] == [
        ("t1", 1),
        ("t2", 2),
    ]


def test_a_later_stop_gives_the_exit_code_that_was_missing(hook):
    """Another hook can refuse the stop, and then the agent and its commands go on."""
    hook.assign("a1")
    hook.command(run(task="t1", running=True, exit=None))
    for code in (None, None, 0):
        hook.stop("a1", ended_with(code))
    assert [command_of(event).exit for event in hook.events()] == [0]
    assert len(hook.folder.load().events) == 3


def test_background_commands_wait_when_the_loop_cannot_take_them(hook):
    hook.assign("a1")
    hook.command(run(task="t1", running=True))
    hook.folder.log.write_text("damaged\n")
    with pytest.raises(AtelierError):
        hook.stop("a1", ended_with(0))
    assert len(hook.agents.running("a1")) == 1
    assert len(list((hook.folder.path / "outputs").iterdir())) == 1


def test_a_loop_that_is_gone_does_not_stop_the_others(hook):
    gone = assignment_line(Assignment("/gone/loops/x", "S1", Actor.CODER, 1))
    folder = hook.folder

    def open_loop(path):
        if path.startswith("/gone"):
            raise AtelierError("no loop at /gone")
        return folder

    hook.open_loop = open_loop
    hook.agents.assign("a1", find_assignment(gone))
    hook.command(run(task="t1", running=True, exit=None))
    hook.assign("a1")
    hook.command(run(task="t2", running=True, exit=None))
    with pytest.raises(AtelierError, match="no loop"):
        hook.stop("a1", ended_with(0))
    assert [command_of(event).task for event in hook.events()] == ["t2"]


def test_an_unusable_outputs_folder_says_why(hook):
    (hook.folder.path / "outputs").write_text("a file")
    with pytest.raises(AtelierError, match="cannot use .*outputs: File exists"):
        hook.folder.stage_output("x")


def test_commands_and_the_rest_count_on_their_own(hook, note):
    note("one")
    hook.assign("a1")
    hook.command(run())
    note("two")
    assert [e.id for e in hook.folder.load().events] == ["L1", "C1", "C2", "L2"]


def test_the_name_of_an_agent_cannot_leave_the_folder(hook, tmp_path):
    for name in ("../a1", "..", "coder@team"):
        hook.assign(name)
        assert hook.agents.assignment_of(name) is not None
    assert len(list((tmp_path / "agents").iterdir())) == 3


def test_the_line_of_an_assignment_can_be_read_back():
    assignment = Assignment("/a folder/loops/x", "S1-first", Actor.EXPLORER, 3)
    line = assignment_line(assignment)
    assert line == "Assignment: S1-first, explorer, round 3, loop /a folder/loops/x"
    assert find_assignment(f"Built atelier\n{line}\n\ntext") == assignment
    assert find_assignment(f"> {line}") is None


SUBMIT = "atelier submit loop S1 r.json 2>&1 | tail -5"
TAKEN = "- L4 2026-12-26 S1-first report.submitted (coder round 1): did it"


@pytest.mark.parametrize(
    ("command", "output", "kept"),
    [
        (SUBMIT, TAKEN, 1),
        (SUBMIT, "atelier: the report is refused:", 2),
        ("atelier submit --help", "Usage: atelier submit", 2),
        ("atelier log loop", TAKEN, 2),
    ],
)
def test_after_its_report_an_agent_has_no_assignment(hook, command, output, kept):
    hook.assign("a")
    hook.command(CommandRun("a", command, "/r", 0, 1, output))
    hook.command(CommandRun("a", "make other", "/r", 0, 1, "x"))
    assert len(hook.events()) == kept


def test_a_late_submit_does_not_end_the_next_assignment(hook):
    hook.assign("a")
    late = CommandRun("a", SUBMIT, "/r", task="t", running=True)
    hook.command(late)
    hook.assign("a", Actor.REVIEWER)
    ended = replace(late, running=False, exit=0, output=TAKEN)
    hook.stop("a", lambda running: [ended] if running else [])
    hook.command(CommandRun("a", "make other", "/r", 0, 1, "x"))
    assert [event.by for event in hook.events()] == [Actor.CODER, Actor.REVIEWER]
