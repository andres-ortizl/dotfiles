"""slices-wave.js runs under node with stubbed agent(), pipeline() and log()."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

WAVE = Path(__file__).resolve().parents[3] / "workflows" / "slices-wave.js"

DRIVER = """
const fs = require('fs')
const input = JSON.parse(fs.readFileSync(0, 'utf8'))
const body = fs.readFileSync(input.script, 'utf8').replace(/^export const meta = \\{[\\s\\S]*?\\n\\}\\n/m, '')
const seen = []
const agent = async (prompt, opts) => {
  seen.push({ agentType: opts.agentType, schema: opts.schema, prompt, isolation: opts.isolation })
  const role = opts.agentType
  const round = Number(prompt.match(/--round (\\d+)/)[1])
  const report = `/l/reports/S1-first-${role}-r${round}.json`
  const given = (input.receipts[role] || [])[round - 1]
  if (given !== undefined) return given && { report, ...given }
  if (role === 'coder') return { report, head: 'c0de' + round, branch: 'b', worktree_path: '/w' }
  return { report, verdict: 'ship' }
}
const pipeline = async (items, fn) => Promise.all(items.map(fn))
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor
const run = new AsyncFunction('args', 'agent', 'pipeline', 'log', body)
run(input.args, agent, pipeline, () => {}).then(
  result => console.log(JSON.stringify({ result, seen })),
  error => console.log(JSON.stringify({ error: error.message })),
)
"""

pytestmark = pytest.mark.skipif(
    not shutil.which("node"), reason="node is not installed"
)


def run_wave(args: dict, **receipts) -> dict:
    done = subprocess.run(
        ["node", "-e", DRIVER],
        input=json.dumps({"script": str(WAVE), "args": args, "receipts": receipts}),
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def wave_args(**slice_fields) -> dict:
    sl = {
        "id": "S1-first",
        "goal": "a goal only the plan should carry",
        "isolation": "none",
        "rehearsal": "L7",
        "base": "b4se000",
        **slice_fields,
    }
    return {"epic": "e", "repo_path": "/r", "loop_dir": "/l", "wave": 1, "slices": [sl]}


def only(out: dict) -> dict:
    return out["result"]["slices"][0]


def test_a_shipped_slice_returns_a_short_receipt():
    out = run_wave(wave_args())
    assert only(out) == {
        "id": "S1-first",
        "status": "done",
        "rounds": 1,
        "head": "c0de1",
        "verdict": "ship",
        "reports": {
            "coder": "/l/reports/S1-first-coder-r1.json",
            "reviewer": "/l/reports/S1-first-reviewer-r1.json",
        },
    }


def test_the_prompts_hold_the_brief_command_and_no_brief_text():
    out = run_wave(wave_args(), reviewer=[{"verdict": "fix"}, {"verdict": "ship"}])
    coder, reviewer, fixer, again = (s["prompt"] for s in out["seen"])
    start = "slices brief /l S1-first --role"
    assert f"{start} coder --round 1 --worktree /r --base b4se000" in coder, coder
    assert (
        f"{start} reviewer --round 1 --worktree /w --base b4se000 --head c0de1"
        in reviewer
    )
    assert f"{start} coder --round 2 --worktree /w --base b4se000" in fixer, fixer
    assert (
        f"{start} reviewer --round 2 --worktree /w --base b4se000 --head c0de2" in again
    )
    for prompt in (coder, reviewer, fixer, again):
        assert prompt.startswith('Slice S1-first of epic "e"\n')
        for word in ("a goal only", "finding", "Acceptance", "coder's report", "{"):
            assert word not in prompt, (word, prompt)
    assert only(out)["rounds"] == 2


def test_an_isolated_coder_finds_its_worktree_and_registers_it_once():
    out = run_wave(wave_args(isolation="worktree"), reviewer=[{"verdict": "fix"}])
    coder, _, fixer = out["seen"][:3]
    assert coder["isolation"] == "worktree" and fixer.get("isolation") is None
    assert "git rev-parse --show-toplevel" in coder["prompt"]
    assert "--register /r" in coder["prompt"] and "--register" not in fixer["prompt"]
    assert "--worktree /w" in fixer["prompt"]


def test_a_slice_of_a_plan_written_before_the_rules_says_so_to_brief():
    out = run_wave(wave_args(old_plan=True))
    assert all("--old-plan" in s["prompt"] for s in out["seen"])


@pytest.mark.parametrize(
    ("receipts", "status", "word"),
    [
        ({"coder": [None]}, "blocked", "died"),
        (
            {"coder": [{"report": "/l/reports/other.json", "head": "c0de1"}]},
            "blocked",
            "hand",
        ),
        ({"coder": [{"head": ""}]}, "blocked", "commit"),
        (
            {
                "coder": [
                    {"head": "", "stop": {"gate": "dependency", "reason": "needs one"}}
                ]
            },
            "stopped",
            "needs one",
        ),
        ({"reviewer": [None]}, "blocked", "died"),
        ({"reviewer": [{"report": "", "verdict": "ship"}]}, "blocked", "hand"),
        ({"reviewer": [{"verdict": "fix"}] * 3}, "blocked", "3 rounds"),
    ],
)
def test_a_slice_that_cannot_finish_says_why(receipts, status, word):
    result = only(run_wave(wave_args(), **receipts))
    assert result["status"] == status and word in result["reason"], result


def test_a_slice_named_by_its_bare_id_takes_the_report_stored_under_its_full_id():
    assert only(run_wave(wave_args(id="S1")))["status"] == "done"
    assert only(run_wave(wave_args(id="S2")))["status"] == "blocked"


def test_a_slice_with_no_rehearsal_record_is_refused():
    args = wave_args()
    del args["slices"][0]["rehearsal"]
    error = run_wave(args)["error"]
    assert "S1-first" in error and "slices rehearse" in error


def test_a_slice_with_no_base_is_refused():
    args = wave_args()
    del args["slices"][0]["base"]
    error = run_wave(args)["error"]
    assert "S1-first" in error and "`base`" in error
