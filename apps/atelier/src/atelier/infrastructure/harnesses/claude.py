"""Claude Code: https://code.claude.com/docs/en/sub-agents and https://code.claude.com/docs/en/hooks"""

import json
import re
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import TypedDict

from atelier.domain.command import CommandRun
from atelier.domain.role import Role
from atelier.infrastructure.harnesses.output import clean, read_output
from atelier.infrastructure.harnesses.role_text import document, option

FAILURE = re.compile(r"Exit code (\d+)(?:\n|$)")
TASK_ID = re.compile(r"<task-id>([^<]+)</task-id>")
TASK_EXIT = re.compile(r"exit code (\d+)\)?</summary>")


class BashInput(TypedDict):
    command: str


class BashResponse(TypedDict, total=False):
    stdout: str
    stderr: str
    interrupted: bool
    exitMeaning: str
    persistedOutputPath: str
    backgroundTaskId: str
    backgroundOutputPath: str


class HookPayload(TypedDict, total=False):
    """The fields that we read; each event brings some of them."""

    hook_event_name: str
    session_id: str
    agent_id: str
    cwd: str
    transcript_path: str
    agent_transcript_path: str
    tool_name: str
    tool_input: BashInput
    tool_response: BashResponse
    duration_ms: float
    error: str


class Attachment(TypedDict, total=False):
    commandMode: str
    prompt: str


class Origin(TypedDict, total=False):
    kind: str


class Message(TypedDict):
    content: str | list[object]


class TranscriptRecord(TypedDict, total=False):
    attachment: Attachment | None
    origin: Origin | None
    message: Message


class Claude:
    home = Path(".claude")
    roles = Path(".claude/agents")

    def role_file(self, role: Role, model: str | None) -> str:
        header = [f"name: {role.name}", f"description: {json.dumps(role.description)}"]
        if model:
            header.append(f"model: {model}")
        if role.read_only:
            header.append("tools: Read, Grep, Glob, Bash")
        return document(header, role)

    def command(self, role: str, model: str | None, prompt: str) -> list[str]:
        options = ["--agent", role, *option("--model", model)]
        return ["claude", "-p", prompt, *options, "--dangerously-skip-permissions"]

    def read_command(self, payload: HookPayload) -> CommandRun | None:
        """Claude reports a failed command as an error text, and any other as a response."""
        event = payload.get("hook_event_name")
        if (
            event not in ("PostToolUse", "PostToolUseFailure")
            or payload.get("tool_name") != "Bash"
        ):
            return None
        milliseconds = payload.get("duration_ms")
        run = CommandRun(
            agent=agent_of(payload),
            command=clean(payload["tool_input"]["command"]),
            cwd=clean(payload["cwd"]),
            seconds=milliseconds / 1000 if milliseconds is not None else None,
        )
        if event == "PostToolUse":
            return with_response(run, payload["tool_response"])
        return with_error(run, payload["error"])

    def stopped_agent(self, payload: HookPayload) -> str | None:
        ends = ("SubagentStop", "Stop")
        return agent_of(payload) if payload.get("hook_event_name") in ends else None

    def finish(
        self, payload: HookPayload, running: Sequence[CommandRun]
    ) -> list[CommandRun]:
        """Only the agent's transcript says how a background command ended; nothing else is read."""
        transcript = payload.get("agent_transcript_path") or payload["transcript_path"]
        exits = task_exits(Path(transcript)) if running else {}
        return [
            replace(
                run,
                running=False,
                exit=exits.get(run.task),
                output=read_output(Path(run.output_file)) if run.output_file else "",
            )
            for run in running
        ]


def agent_of(payload: HookPayload) -> str:
    """The main agent has no id of its own, so it is its session."""
    return payload.get("agent_id") or payload["session_id"]


def with_response(run: CommandRun, response: BashResponse) -> CommandRun:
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


def response_exit(response: BashResponse) -> int | None:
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
            text = notice(json.loads(line))
        except json.JSONDecodeError:
            continue
        if not text:
            continue
        task, code = TASK_ID.search(text), TASK_EXIT.search(text)
        if task and code:
            exits[task[1]] = int(code[1])
    return exits


def notice(record: TranscriptRecord) -> str | None:
    """Claude's own notice, never a text that repeats one: an attachment while the agent works, a message when it waits."""
    attachment: Attachment = record.get("attachment") or {}
    if attachment.get("commandMode") == "task-notification":
        return attachment["prompt"]
    origin: Origin = record.get("origin") or {}
    if origin.get("kind") == "task-notification":
        content = record["message"]["content"]
        return content if isinstance(content, str) else None
    return None
