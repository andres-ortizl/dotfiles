"""The program itself: what it reads, what it prints and what it loads."""

import json
import subprocess
import sys

import pytest

from slices.domain.assignment import Assignment, assignment_line
from slices.domain.events import Actor

CALL = "import sys; from slices.hook import main; main(); print(*sys.modules, file=sys.stderr)"


@pytest.fixture
def hook(tmp_path):
    def call(payload: object, harness: str = "claude"):
        return subprocess.run(
            [sys.executable, "-c", CALL, harness],
            input=payload if isinstance(payload, str) else json.dumps(payload),
            check=False,
            capture_output=True,
            text=True,
            env={"XDG_STATE_HOME": str(tmp_path / "state"), "MY_TOKEN": "plain words"},
        )

    return call


def bash(command: str, output: str) -> dict:
    return {
        "hook_event_name": "PostToolUse",
        "tool_name": "Bash",
        "agent_id": "agent1",
        "cwd": "/repo",
        "duration_ms": 10,
        "tool_input": {"command": command},
        "tool_response": {"stdout": output, "stderr": "", "interrupted": False},
    }


def test_the_hook_records_and_stays_light(hook, folder):
    before = hook(bash("ls", "a"))
    assert (before.returncode, before.stdout) == (0, "")
    assert not {"pydantic", "typer", "rich"} & set(before.stderr.split())

    assignment = Assignment(str(folder.path), "S1-first", Actor.CODER, 1)
    hook(bash("slices assignment x S1", assignment_line(assignment)))
    after = hook(bash("say plain words", "plain words"))
    assert (after.returncode, after.stdout) == (0, "")
    assert not {"typer", "rich"} & set(after.stderr.split())
    (event,) = folder.load().events
    assert event.data.command == "say [redacted]"
    assert (folder.path / "outputs/C1.txt").read_text() == "[redacted]"


@pytest.mark.parametrize(
    ("payload", "harness"), [("not json", "claude"), ({}, "another")]
)
def test_a_failure_never_blocks_the_agent(hook, payload, harness):
    """Claude gives the agent what exits 2, and shows what exits 1 only to the person."""
    result = hook(payload, harness)
    assert (result.returncode, result.stdout) == (1, "")
    assert result.stderr.startswith("slices-hook: ") and result.stderr.count("\n") == 1
