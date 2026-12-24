"""`slices brief` prints everything an agent needs to start a slice and hand in its report."""

import json
import shlex

from conftest import SLICES
from test_ingest import FINDING, REVIEWER
from test_log import make_loop, slices
from test_submit import SUBMITTED, submit

BLOCK = """### S1-first-thing: First thing
- **Goal:** it works.
- **Acceptance:**
  - AC1: `true` -> pass
"""
PLAN = f"""# epic - plan

**Locked decisions (user):**
- Keep it local.

## Code map

map

## Slices

{BLOCK}
### S2-bare: Bare
- **Goal:** no criteria.
"""


def loop_of(tmp_path):
    loop = make_loop(tmp_path / "epic")
    (loop / "plan.md").write_text(PLAN)
    return loop


def brief(loop, role="coder", round_number=1, slice_id="S1", *extra):
    return slices(
        "brief", loop, slice_id, "--role", role, "--round", round_number,
        "--worktree", "/w/tree", *extra,
    )  # fmt: skip


def test_the_brief_holds_the_block_the_decisions_the_places_and_the_command(tmp_path):
    loop = loop_of(tmp_path)
    done = brief(loop, "reviewer", 1, "S1", "--base", "b" * 40, "--head", "c" * 40)
    assert done.returncode == 0, done.stderr
    out = done.stdout
    assert out.startswith('Slice S1-first-thing of epic "epic"\n')
    scratch = loop / "scratch" / "S1-first-thing" / "reviewer-r1"
    assert scratch.is_dir()
    command = shlex.join(
        [str(SLICES), "submit", str(loop), "S1-first-thing", "--role", "reviewer",
         "--round", "1", str(scratch / "report.json")]
    )  # fmt: skip
    for part in (BLOCK.rstrip(), "- Keep it local.", "/w/tree", "b" * 40, "c" * 40,
                 str(loop), str(scratch), command):  # fmt: skip
        assert part in out, part


def test_a_round_two_brief_lists_the_findings_of_round_one(tmp_path):
    loop = loop_of(tmp_path)
    missing = brief(loop, "coder", 2)
    assert missing.returncode == 2 and "round 1" in missing.stderr, missing.stderr
    finding = {**FINDING, "title": "lost write"}
    review = {**REVIEWER, "verdict": "fix", "round": 1, "findings": [finding]}
    assert submit(loop, review, "reviewer", 1).returncode == 0
    done = brief(loop, "coder", 2)
    assert done.returncode == 0, done.stderr
    assert (
        "lost write" in done.stdout and json.dumps(finding["location"]) in done.stdout
    )


def test_a_slice_without_acceptance_criteria_is_refused(tmp_path):
    loop = loop_of(tmp_path)
    done = brief(loop, slice_id="S2")
    assert done.returncode == 2 and "acceptance" in done.stderr, done.stderr
    assert done.stdout == ""


def test_the_submit_command_of_the_brief_accepts_the_report(tmp_path):
    loop = loop_of(tmp_path)
    out = brief(loop).stdout
    command = next(line.strip() for line in out.splitlines() if " submit " in line)
    argv = shlex.split(command)
    with open(argv[-1], "w") as handle:
        json.dump(SUBMITTED, handle)
    done = slices(*argv[1:])
    assert done.returncode == 0, done.stderr


def test_the_reviewer_brief_names_the_coder_report_of_its_round_or_says_there_is_none(
    tmp_path,
):
    loop = loop_of(tmp_path)
    assert "No coder report was handed in for round 1" in brief(loop, "reviewer").stdout
    assert submit(loop, SUBMITTED).returncode == 0
    out = brief(loop, "reviewer").stdout
    assert str(loop / "reports" / "S1-first-thing-coder-r1.json") in out
    assert "## Coder report" not in brief(loop, "coder").stdout


def test_the_brief_says_which_fields_tie_the_report_to_its_round(tmp_path):
    loop = loop_of(tmp_path)
    assert "set `round` to 1 and `sha`" in brief(loop, "reviewer").stdout
    assert "set `head`" in brief(loop, "coder").stdout
