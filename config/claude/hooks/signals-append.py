#!/usr/bin/env python3
"""PostToolUse on Agent: hand the report to `slices ingest` for the loop its brief names.

A round that `slices submit` already stored in reports/ is skipped. A refused report still saves its `Signals:` lines (exit 2 shows the refusal to the main agent); a loop with
signals.md and no log.jsonl gets the lines appended there. A slices-wave run is not an Agent call: the main
agent runs `slices ingest --wave` on its result. SLICES_LOOP_ROOT replaces ~/.artifacts, for tests.
"""

import datetime
import json
import os
import re
import subprocess
import sys
from pathlib import Path

SLICES = Path(__file__).resolve().parents[1] / "skills" / "slices" / "slices"
LOOP = re.compile(r"(?:~|/Users/[^/\s]+)/\.artifacts/([\w.-]+)/loops/([\w.-]+)")
SLICE = re.compile(r"^Slice (\S+) of epic", re.MULTILINE)
# The brief states role and round; a prompt that only runs `slices brief` states them as options.
ROUND = re.compile(r"(?:Role: |--role )(coder|reviewer)(?:, round | --round )(\d+)")
FENCED_JSON = re.compile(r"```json\s*\n.*?\n```", re.DOTALL)
NONE = re.compile(r'^\(?"?(none|ninguna|-)"?\)?\W*$', re.IGNORECASE)


def signals(report: str) -> list[str]:
    found = []
    lines = report.splitlines()
    for i, line in enumerate(lines):
        if not line.startswith("Signals:"):
            continue
        first = line.removeprefix("Signals:").strip()
        if first:
            found.append(first)
        for more in lines[i + 1 :]:
            if not more.strip().startswith(("- [", "[")):
                break
            found.append(more.strip().removeprefix("- "))
    return [s for s in found if not NONE.match(s)]


def loop_folder(prompt: str) -> Path | None:
    match = LOOP.search(prompt)
    if not match:
        return None
    root = os.environ.get("SLICES_LOOP_ROOT")
    return (
        Path(root) / match[1] / "loops" / match[2]
        if root
        else Path(match[0]).expanduser()
    )


def handed_in(loop: Path, prompt: str) -> bool:
    """True when `slices submit` already stored the report of the slice, role and round this prompt names."""
    named, turn = SLICE.search(prompt), ROUND.search(prompt)
    if not (named and turn):
        return False
    slice_id, name = named[1], f"{turn[1]}-r{turn[2]}.json"
    stored = (path.name for path in (loop / "reports").glob(f"*-{name}"))
    return any(file.startswith(f"{slice_id}-") for file in stored)


def ingest(
    loop: Path, report: str, slice_id: str | None, agent: str
) -> subprocess.CompletedProcess[str]:
    # Without a Slice line the brief only names the loop, so its verdicts and follow-ups are not this loop's.
    args = ["--slice", slice_id or "plan", "--role", agent] + (
        [] if slice_id else ["--signals-only"]
    )
    return subprocess.run(
        [str(SLICES), "ingest", str(loop), "-", *args],
        input=report,
        capture_output=True,
        text=True,
    )


def refuse(message: str) -> None:
    print(message, file=sys.stderr)
    sys.exit(2)


def main() -> None:
    event = json.load(sys.stdin)
    response = event.get("tool_response") or {}
    if not isinstance(response, dict) or response.get("status") != "completed":
        return
    tool_input = event.get("tool_input", {})
    prompt = tool_input.get("prompt", "")
    loop = loop_folder(prompt)
    if not loop or not (loop / "plan.md").is_file() or handed_in(loop, prompt):
        return
    report = "\n".join(
        b.get("text", "") for b in response.get("content") or [] if isinstance(b, dict)
    )
    agent = response.get("agentType") or tool_input.get("subagent_type", "agent")
    if (loop / "signals.md").is_file() and not (loop / "log.jsonl").exists():
        date = datetime.date.today().isoformat()
        with (loop / "signals.md").open("a") as fh:
            fh.writelines(f"- {date} [{agent}] {entry}\n" for entry in signals(report))
        return
    slice_id = SLICE.search(prompt)
    done = ingest(loop, report, slice_id[1] if slice_id else None, agent)
    if not done.returncode:
        return
    refusal = done.stderr.strip()
    if not signals(report):
        refuse(
            f"{refusal}\nslices hook: the report has no Signals: lines, so nothing was saved"
        )
    saved = ingest(
        loop, FENCED_JSON.sub("", report), slice_id[1] if slice_id else None, agent
    )
    outcome = (
        "its Signals: lines were saved"
        if not saved.returncode
        else f"its Signals: lines were not saved either: {saved.stderr.strip()}"
    )
    refuse(f"{refusal}\nslices hook: {outcome}")


if __name__ == "__main__":
    main()
