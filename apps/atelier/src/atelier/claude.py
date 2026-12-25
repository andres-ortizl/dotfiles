"""Claude Code: https://code.claude.com/docs/en/hooks"""

import json
import re
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from atelier.harness import CommandRun, Payload

FAILURE = re.compile(r"Exit code (\d+)(?:\n|$)")
TASK_ID = re.compile(r"<task-id>([^<]+)</task-id>")
TASK_EXIT = re.compile(r"exit code (\d+)\)?</summary>")
LONGEST_OUTPUT = 2_000_000
LONGEST_LINE = 10_000


class Claude:
    def read_command(self, payload: Payload) -> CommandRun | None:
        """Claude reports a failed command as an error text, and any other as a response."""
        event = payload.get("hook_event_name")
        if (
            event not in ("PostToolUse", "PostToolUseFailure")
            or payload.get("tool_name") != "Bash"
            or not payload.get("agent_id")
        ):
            return None
        milliseconds = payload.get("duration_ms")
        run = CommandRun(
            agent=payload["agent_id"],
            command=clean(payload["tool_input"]["command"]),
            cwd=clean(payload["cwd"]),
            seconds=milliseconds / 1000 if milliseconds is not None else None,
        )
        if event == "PostToolUse":
            return with_response(run, payload["tool_response"])
        return with_error(run, payload["error"])

    def stopped_agent(self, payload: Payload) -> str | None:
        if payload.get("hook_event_name") != "SubagentStop":
            return None
        return payload.get("agent_id")

    def finish(
        self, payload: Payload, running: Sequence[CommandRun]
    ) -> list[CommandRun]:
        """Only the agent's transcript says how a background command ended; nothing else is read."""
        exits = task_exits(Path(payload["agent_transcript_path"])) if running else {}
        return [
            replace(
                run,
                running=False,
                exit=exits.get(run.task),
                output=read_output(Path(run.output_file)) if run.output_file else "",
            )
            for run in running
        ]


def with_response(run: CommandRun, response: Payload) -> CommandRun:
    if task := response.get("backgroundTaskId"):
        return replace(
            run,
            seconds=None,
            task=task,
            output_file=response.get("backgroundOutputPath"),
            running=True,
        )
    if whole := response.get("persistedOutputPath"):
        output = read_output(Path(whole))
    else:
        parts = (response.get("stdout"), response.get("stderr"))
        output = clean("\n".join(part for part in parts if part))
    return replace(run, exit=response_exit(response), output=output)


def response_exit(response: Payload) -> int | None:
    """For `grep`, `diff` and the like, Claude takes exit code 1 as an answer and says which."""
    if response.get("interrupted"):
        return None
    return 1 if response.get("exitMeaning") else 0


def with_error(run: CommandRun, error: str) -> CommandRun:
    """An error without an exit code is a command that was stopped or never started."""
    if failure := FAILURE.match(error):
        code = int(failure[1])
        return replace(run, exit=code, output=clean(error[failure.end() :]))
    return replace(run, output=clean(error))


def task_exits(transcript: Path) -> dict[str | None, int]:
    """What the transcript says; without it the commands are still worth keeping."""
    exits: dict[str | None, int] = {}
    try:
        lines = transcript.read_text(encoding="utf-8", errors="replace").split("\n")
    except OSError:
        return exits
    for line in lines:
        if "<task-notification>" not in line:
            continue
        try:
            attachment = json.loads(line).get("attachment") or {}
        except json.JSONDecodeError:
            continue
        if attachment.get("commandMode") != "task-notification":
            continue
        text = attachment["prompt"]
        task, code = TASK_ID.search(text), TASK_EXIT.search(text)
        if task and code:
            exits[task[1]] = int(code[1])
    return exits


def read_output(path: Path) -> str:
    """The end of a very long output, from the start of a line; the end says why a command failed."""
    try:
        with path.open("rb") as file:
            size = file.seek(0, 2)
            left_out = max(0, size - LONGEST_OUTPUT)
            file.seek(left_out)
            if left_out:
                left_out += len(file.readline(LONGEST_LINE))
            content = file.read()
    except OSError as error:
        return f"[the output is lost: {error.strerror}]\n"
    text = content.decode(errors="replace")
    return f"[the first {left_out} bytes are left out]\n{text}" if left_out else text


def clean(text: str) -> str:
    """JSON can carry halves of characters that no file can hold."""
    return text.encode(errors="replace").decode()
