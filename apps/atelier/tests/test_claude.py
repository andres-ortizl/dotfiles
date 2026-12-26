import json
from pathlib import Path

import pytest

from atelier.domain.command import CommandRun
from atelier.infrastructure.harnesses import HOOK_READERS
from atelier.infrastructure.harnesses.output import LONGEST_OUTPUT, read_output

# Payloads of Claude Code 2.1.358, with the paths and the ids changed.
PAYLOADS = json.loads((Path(__file__).parent / "claude_payloads.json").read_text())
claude = HOOK_READERS["claude"]


def notice(task: str, summary: str) -> str:
    return (
        f"<task-notification>\n<task-id>{task}</task-id>\n"
        f"<summary>{summary}</summary>\n</task-notification>"
    )


def notification(task: str, summary: str) -> str:
    text = notice(task, summary)
    return json.dumps(
        {"attachment": {"commandMode": "task-notification", "prompt": text}}
    )


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("success", ("echo ok; echo err >&2", 0, 0.08, "ok\nerr")),
        (
            "failure",
            (
                "bash -c 'echo before; echo problem >&2; exit 3'",
                3,
                0.023,
                "before\nproblem",
            ),
        ),
        ("no_match", ("grep zzz /etc/hosts", 1, 0.024, "")),
    ],
)
def test_a_command_that_ended(name, expected):
    run = claude.read_command(PAYLOADS[name])
    assert run == CommandRun("agent1", expected[0], "/home/dev/repo", *expected[1:])


@pytest.mark.parametrize("name", ["before_the_command", "agent_stop", "other_tool"])
def test_a_payload_that_is_not_the_end_of_an_agents_command(name):
    assert claude.read_command(PAYLOADS[name]) is None


def test_a_long_output_comes_whole_from_its_file(tmp_path):
    (tmp_path / "whole.txt").write_text("1\n2\n3\n")
    payload = PAYLOADS["long_output"]
    response = payload["tool_response"] | {
        "persistedOutputPath": f"{tmp_path}/whole.txt"
    }
    run = claude.read_command(payload | {"tool_response": response})
    assert run is not None
    assert run.output == "1\n2\n3\n"


def test_an_interrupted_command_has_no_exit_code():
    success, failure = PAYLOADS["success"], PAYLOADS["failure"]
    response = success["tool_response"] | {"interrupted": True}
    stopped = claude.read_command(success | {"tool_response": response})
    refused = claude.read_command(failure | {"error": "The user stopped it"})
    assert stopped is not None
    assert stopped.exit is None
    assert refused is not None
    assert (refused.exit, refused.output) == (None, "The user stopped it")


def test_half_a_character_does_not_stop_the_reading():
    payload = PAYLOADS["success"] | {"tool_input": {"command": "echo \ud83d"}}
    run = claude.read_command(payload)
    assert run is not None
    assert run.command == "echo ?"


def test_only_the_end_of_an_agent_names_it():
    assert claude.stopped_agent(PAYLOADS["agent_stop"]) == "agent1"
    assert claude.stopped_agent(PAYLOADS["success"]) is None


def test_background_commands_end_with_their_agent(tmp_path):
    """The exit code comes from Claude's own notice, not from an agent that repeats one."""
    transcript = tmp_path / "agent.jsonl"
    repeated = {"message": {"content": notification("killed", "exit code 9)")}}
    failed = 'Background command "x" failed with exit code 4'
    completed = 'Background command "exit code 7" completed (exit code 0)'
    lines = [
        json.dumps(repeated),
        notification("bfiw7o4iy", failed),
        json.dumps(
            {
                "type": "user",
                "origin": {"kind": "task-notification", "producer": "session-task"},
                "message": {"role": "user", "content": notice("b766f723y", completed)},
            }
        ),
    ]
    transcript.write_text("\n".join(lines))
    printed = tmp_path / "task.output"
    printed.write_text("bgdone\n")

    running = []
    for name in ("background", "timed_out_to_background"):
        payload = PAYLOADS[name]
        response = payload["tool_response"] | {"backgroundOutputPath": str(printed)}
        run = claude.read_command(payload | {"tool_response": response})
        assert run is not None
        assert (run.running, run.exit, run.seconds) == (True, None, None)
        running.append(run)
    killed = CommandRun(
        "agent1", "sleep 60", "/", task="killed", output_file=f"{tmp_path}/gone"
    )
    stop = PAYLOADS["agent_stop"] | {"agent_transcript_path": str(transcript)}

    ended = claude.finish(stop, [*running, killed])

    assert [run.exit for run in ended] == [4, 0, None]
    assert [run.running for run in ended] == [False] * 3
    assert ended[0].output == "bgdone\n"
    assert ended[2].output == "[the output is lost: No such file or directory]\n"


def test_the_main_agent_is_its_session():
    run = claude.read_command(PAYLOADS["of_the_main_agent"])
    assert run is not None and run.agent == "session-1"
    stop = {"hook_event_name": "Stop", "session_id": "session-1"}
    assert claude.stopped_agent(stop) == "session-1"


def test_a_very_long_output_keeps_its_end(tmp_path):
    path = tmp_path / "big"
    path.write_bytes(b"first line\n" + b"x" * 99 + b"\n" + b"y" * LONGEST_OUTPUT)
    text = read_output(path)
    assert text.startswith("[the first ")
    assert text.endswith("y")
    assert "first line" not in text


@pytest.mark.parametrize("transcript", [None, "cut"])
def test_background_commands_survive_a_bad_transcript(tmp_path, transcript):
    path = tmp_path / "agent.jsonl"
    if transcript:
        whole = notification("t1", "failed with exit code 4")
        cut = notification("t2", "failed with exit code 5")[:90]
        path.write_text(f"{whole}\n{cut}")
    running = [CommandRun("agent1", "x", "/", task=task) for task in ("t1", "t2")]
    stop = PAYLOADS["agent_stop"] | {"agent_transcript_path": str(path)}
    exits = [run.exit for run in claude.finish(stop, running)]
    assert exits == ([4, None] if transcript else [None, None])


def test_a_payload_without_a_duration_is_read():
    payload = {k: v for k, v in PAYLOADS["success"].items() if k != "duration_ms"}
    run = claude.read_command(payload)
    assert run is not None
    assert run.seconds is None
