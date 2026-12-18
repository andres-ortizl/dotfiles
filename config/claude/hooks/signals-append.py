#!/usr/bin/env python3
"""PostToolUse on Agent: hand the report to `slices ingest` for the loop its brief names.

A slices-wave run is not an Agent call: the main agent runs `slices ingest --wave` on its result.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

SLICES = Path(__file__).resolve().parents[1] / "skills" / "slices" / "slices"
LOOP = re.compile(r"(~|/Users/[^/\s]+)/\.artifacts/[\w.-]+/loops/[\w.-]+")
SLICE = re.compile(r"^Slice (\S+) of epic", re.MULTILINE)


def main() -> None:
    event = json.load(sys.stdin)
    response = event.get("tool_response") or {}
    if not isinstance(response, dict) or response.get("status") != "completed":
        return
    prompt = event.get("tool_input", {}).get("prompt", "")
    match = LOOP.search(prompt)
    loop = Path(match.group(0)).expanduser() if match else None
    if not loop or not (loop / "plan.md").is_file():
        return
    report = "\n".join(
        b.get("text", "") for b in response.get("content") or [] if isinstance(b, dict)
    )
    agent = response.get("agentType") or event.get("tool_input", {}).get(
        "subagent_type", ""
    )
    slice_id = SLICE.search(prompt)
    done = subprocess.run(
        [
            str(SLICES),
            "ingest",
            str(loop),
            "-",
            "--slice",
            slice_id[1] if slice_id else "plan",
            "--role",
            agent,
        ],
        input=report,
        capture_output=True,
        text=True,
    )
    if done.returncode:
        print(done.stderr.strip(), file=sys.stderr)


if __name__ == "__main__":
    main()
