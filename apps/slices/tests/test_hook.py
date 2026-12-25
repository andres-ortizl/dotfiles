"""The program itself: what it reads, what it prints and what it loads."""

import json
import subprocess
import sys
from pathlib import Path

import atelier
import pytest

import slices
from slices.domain.assignment import Assignment, assignment_line
from slices.domain.events import Actor

CALL = "import sys; from slices.hook import main; main(); print(*sys.modules, file=sys.stderr)"


def source(package) -> Path:
    """The code under test, also when it is not the installed one."""
    return Path(package.__file__).parents[1]


@pytest.fixture
def hook(tmp_path):
    def call(payload: object, harness: str = "claude"):
        return subprocess.run(
            [sys.executable, "-c", CALL, harness],
            input=payload if isinstance(payload, str) else json.dumps(payload),
            check=False,
            capture_output=True,
            text=True,
            env={
                "PYTHONPATH": f"{source(slices)}:{source(atelier)}",
                "XDG_STATE_HOME": str(tmp_path / "state"),
                "MY_TOKEN": "plain words",
            },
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
    event = folder.load().events[-1]
    assert event.data.command == "say [redacted]"
    assert (folder.path / f"outputs/{event.id}.txt").read_text() == "[redacted]"


def test_a_background_command_is_recorded_at_the_stop(hook, folder, tmp_path):
    assignment = Assignment(str(folder.path), "S1-first", Actor.CODER, 1)
    hook(bash("slices assignment x S1", assignment_line(assignment)))
    output = tmp_path / "task.output"
    output.write_text("said plain words")
    started = bash("say plain words", "")
    started["tool_response"] |= {
        "backgroundTaskId": "t1",
        "backgroundOutputPath": str(output),
    }
    hook(started)
    state = [path for path in (tmp_path / "state").rglob("*") if path.is_file()]
    assert len(state) == 2
    assert not any("plain words" in path.read_text() for path in state)

    notice = "<task-notification><task-id>t1</task-id><summary>exit code 4</summary>"
    transcript = tmp_path / "agent.jsonl"
    attachment = {"commandMode": "task-notification", "prompt": notice}
    transcript.write_text(json.dumps({"attachment": attachment}))
    stop = {"hook_event_name": "SubagentStop", "agent_id": "agent1"}
    result = hook(stop | {"agent_transcript_path": str(transcript)})
    assert (result.returncode, result.stdout) == (0, "")
    event = folder.load().events[-1]
    assert (event.data.command, event.data.exit) == ("say [redacted]", 4)
    assert (folder.path / f"outputs/{event.id}.txt").read_text() == "said [redacted]"


@pytest.mark.parametrize(
    ("payload", "harness"), [("not json", "claude"), ({}, "another")]
)
def test_a_failure_never_blocks_the_agent(hook, payload, harness):
    """Claude gives the agent what exits 2, and shows what exits 1 only to the person."""
    result = hook(payload, harness)
    assert (result.returncode, result.stdout) == (1, "")
    assert result.stderr.startswith("slices-hook: ") and result.stderr.count("\n") == 1
