"""slices-wave.js runs under node with stubbed agent(), pipeline() and log()."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import load_schema

WAVE = Path(__file__).resolve().parents[3] / "workflows" / "slices-wave.js"

DRIVER = """
const fs = require('fs')
const input = JSON.parse(fs.readFileSync(0, 'utf8'))
const body = fs.readFileSync(input.script, 'utf8').replace(/^export const meta = \\{[\\s\\S]*?\\n\\}\\n/m, '')
const seen = []
const agent = async (prompt, opts) => {
  seen.push({ agentType: opts.agentType, schema: opts.schema, prompt, isolation: opts.isolation })
  if (opts.agentType === 'coder')
    return input.coded || { acceptance: [{ id: 'BASE', command: 'git merge-base --is-ancestor b4se000 h1; echo $?', output: '0', pass: true }], files_changed: ['a'], red_run: [], characterization: [], new_test_files: [], head: 'h1', branch: 'b', worktree_path: '/w', decisions: [], not_checked: '', signals: [] }
  return { acceptance: [{ id: 'AC1', pass: true, evidence: 'x' }], findings: [], rules_read: [], probes: [{ target: 't', location: 'l', inputs: 'i', result: 'r' }], verdict: 'ship', verdict_line: 'Verdict: ship', not_checked: '', signals: [] }
}
const pipeline = async (items, fn) => Promise.all(items.map(fn))
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor
const run = new AsyncFunction('args', 'agent', 'pipeline', 'log', body)
run(input.args, agent, pipeline, () => {}).then(
  result => console.log(JSON.stringify({ result, seen })),
  error => console.log(JSON.stringify({ error: error.message })),
)
"""

PROVEN_BASE = {
    "id": "BASE",
    "command": "git merge-base --is-ancestor b4se000 h1; echo $?",
    "output": "0\n",
    "pass": True,
}

pytestmark = pytest.mark.skipif(
    not shutil.which("node"), reason="node is not installed"
)


def run_wave(args: dict, coded: dict | None = None) -> dict:
    done = subprocess.run(
        ["node", "-e", DRIVER],
        input=json.dumps({"script": str(WAVE), "args": args, "coded": coded}),
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def wave_args(**extra) -> dict:
    sl = {
        "id": "S1-first",
        "goal": "g",
        "out_of_scope": "-",
        "touches": "-",
        "isolation": "none",
        "rehearsal": "L7",
        "base": "b4se000",
        "acceptance": [{"id": "AC1", "command": "true", "expected": "ok"}],
    }
    return {
        "epic": "e",
        "repo_path": "/r",
        "loop_dir": "/l",
        "wave": 1,
        "slices": [sl],
        **extra,
    }


def test_the_schemas_are_files_the_agents_receive():
    schemas = {"coder": load_schema("coder"), "reviewer": load_schema("reviewer")}
    out = run_wave(wave_args(schemas=schemas))
    assert out["result"]["slices"][0]["status"] == "done"
    coder, reviewer = (s["schema"] for s in out["seen"])
    assert coder == schemas["coder"]
    # Round one makes the probes mandatory; the rest is the file.
    reviewer["properties"]["probes"].pop("minItems")
    assert reviewer == schemas["reviewer"]


def test_a_wave_without_the_schemas_is_refused():
    assert "args.schemas" in run_wave(wave_args())["error"]


def test_a_slice_with_no_rehearsal_record_is_refused():
    args = wave_args(schemas={"coder": {}, "reviewer": {}})
    del args["slices"][0]["rehearsal"]
    assert (
        "S1-first" in run_wave(args)["error"]
        and "slices rehearse" in run_wave(args)["error"]
    )


@pytest.mark.parametrize(
    ("proof", "status"),
    [
        ({"file": "a/tests/test_x.py", "test": "test_x.py (before any code)"}, "done"),
        ({"file": "a/tests/test_y.py", "test": "a/tests/test_x.py"}, "blocked"),
    ],
)
def test_a_new_test_file_is_proven_by_the_file_of_its_proof(proof, status):
    coded = {
        "acceptance": [PROVEN_BASE], "files_changed": ["a"], "characterization": [],
        "red_run": [{**proof, "command": "c", "output": "o"}],
        "new_test_files": ["a/tests/test_x.py"], "head": "h1", "branch": "b",
        "worktree_path": "/w", "decisions": [], "not_checked": "", "signals": [],
    }  # fmt: skip
    schemas = {"coder": load_schema("coder"), "reviewer": load_schema("reviewer")}
    out = run_wave(wave_args(schemas=schemas), coded)
    assert out["result"]["slices"][0]["status"] == status


@pytest.mark.parametrize(
    ("field", "empty"),
    [
        ("red_run", "test"),
        ("red_run", "command"),
        ("red_run", "output"),
        ("characterization", "mutant"),
    ],
)
def test_a_proof_with_only_its_file_filled_does_not_prove_a_new_test_file(field, empty):
    proof = {
        "file": "a/tests/test_x.py",
        "test": "t",
        "command": "c",
        "mutant": "m",
        "output": "o",
        empty: " ",
    }
    coded = {
        "acceptance": [PROVEN_BASE], "files_changed": ["a"], "red_run": [], "characterization": [],
        "new_test_files": ["a/tests/test_x.py"], "head": "h1", "branch": "b",
        "worktree_path": "/w", "decisions": [], "not_checked": "", "signals": [],
    }  # fmt: skip
    coded[field] = [proof]
    schemas = {"coder": load_schema("coder"), "reviewer": load_schema("reviewer")}
    out = run_wave(wave_args(schemas=schemas), coded)
    assert out["result"]["slices"][0]["status"] == "blocked"


def schemas() -> dict:
    return {"coder": load_schema("coder"), "reviewer": load_schema("reviewer")}


def test_a_slice_with_no_base_is_refused():
    args = wave_args(schemas=schemas())
    del args["slices"][0]["base"]
    out = run_wave(args)
    assert "S1-first" in out["error"] and "`base`" in out["error"], out


@pytest.mark.parametrize("isolation", ["worktree", "none"])
def test_the_coder_starts_its_branch_from_the_base(isolation):
    args = wave_args(schemas=schemas())
    args["slices"][0]["isolation"] = isolation
    coder = run_wave(args)["seen"][0]["prompt"]
    assert "git switch -c slices/e-S1-first b4se000" in coder, coder
    assert "git merge-base --is-ancestor b4se000" in coder, coder


@pytest.mark.parametrize(
    "proof",
    [
        None,
        {**PROVEN_BASE, "output": "1"},
        {**PROVEN_BASE, "pass": False},
        {**PROVEN_BASE, "command": "git merge-base --is-ancestor other h1; echo $?"},
    ],
)
def test_a_head_not_proven_to_descend_from_the_base_is_not_reviewed(proof):
    coded = {
        "acceptance": [proof] if proof else [], "files_changed": ["a"],
        "red_run": [], "characterization": [], "new_test_files": [], "head": "h1",
        "branch": "b", "worktree_path": "/w", "decisions": [], "not_checked": "",
        "signals": [],
    }  # fmt: skip
    out = run_wave(wave_args(schemas=schemas()), coded)
    result = out["result"]["slices"][0]
    assert result["status"] == "blocked" and "b4se000" in result["reason"], result
    assert [s["agentType"] for s in out["seen"]] == ["coder"]
