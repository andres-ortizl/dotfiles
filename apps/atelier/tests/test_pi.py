from typing import Any

from atelier.domain.command import CommandRun
from atelier.infrastructure.harnesses import HOOK_READERS

pi = HOOK_READERS["pi"]
RESULT: dict[str, Any] = {
    "session": "s1",
    "cwd": "/repo",
    "toolName": "bash",
    "input": {"command": "make"},
    "text": "failed\n\nCommand exited with code 2",
    "structuredContent": {
        "exit_code": 2,
        "wall_time_seconds": 1.5,
        "output": "failed",
    },
}


def test_a_command_with_its_result():
    expected = CommandRun("s1", "make", "/repo", 2, 1.5, "failed")
    assert pi.read_command(RESULT) == expected


def test_a_long_output_comes_from_its_file(tmp_path):
    whole = tmp_path / "whole"
    whole.write_text("all of it")
    result = RESULT["structuredContent"] | {"full_output_path": str(whole)}
    run = pi.read_command(RESULT | {"structuredContent": result})
    assert run is not None and run.output == "all of it"


def test_a_command_that_was_stopped_has_no_exit_code():
    run = pi.read_command(RESULT | {"structuredContent": None, "text": "Aborted"})
    assert run is not None and (run.exit, run.output) == (None, "Aborted")


def test_another_tool_is_not_a_command():
    assert pi.read_command(RESULT | {"toolName": "read"}) is None
