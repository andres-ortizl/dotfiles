"""`slices brief` prints everything an agent needs to start a slice and hand in its report."""

import json
import shlex
import subprocess

import pytest
from conftest import SLICES
from test_ingest import FINDING, REVIEWER
from test_log import make_loop, slices
from test_submit import SUBMITTED, submit

PROBE = {"target": "t", "location": "l", "inputs": "i", "result": "r"}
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
    for part in ("it works.", "- [ ] AC1: `true` -> pass", "- Keep it local.", "/w/tree", "b" * 40, "c" * 40,
                 str(loop), str(scratch), command):  # fmt: skip
        assert part in out, part


def test_a_round_two_brief_lists_the_findings_of_round_one(tmp_path):
    loop = loop_of(tmp_path)
    missing = brief(loop, "coder", 2)
    assert missing.returncode == 2 and "round 1" in missing.stderr, missing.stderr
    finding = {**FINDING, "title": "lost write"}
    review = {
        **REVIEWER,
        "verdict": "fix",
        "round": 1,
        "findings": [finding],
        "probes": [PROBE],
    }
    assert submit(loop, review, "reviewer", 1).returncode == 0
    done = brief(loop, "coder", 2)
    assert done.returncode == 0, done.stderr
    assert (
        "lost write" in done.stdout and f"- Where: {finding['location']}" in done.stdout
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


HEADINGS = ["## Goal", "## Constraints", "## Steps", "## Done when"]
RULED = """### S1-first-thing: First thing
- **Goal:** it works.
- **Constraints:** Reports stay JSON. Do not push.
- **Design:**
  - One template:
    - nested line
- **Out of scope:** the retro.
- **Acceptance:**
  - AC1: `true` -> pass
  - AC2: the user reads the page -> pending user
"""


def ruled(tmp_path, block=RULED):
    loop = loop_of(tmp_path)
    (loop / "plan.md").write_text(PLAN.replace(BLOCK, block))
    return loop


def fix_review(loop, round_number=1, **extra):
    review = {
        **REVIEWER,
        "verdict": "fix",
        "round": round_number,
        "findings": [{**FINDING, "title": "lost write"}],
        "probes": [PROBE],
        **extra,
    }
    done = submit(loop, review, "reviewer", round_number)
    assert done.returncode == 0, done.stderr


@pytest.mark.parametrize(
    ("role", "round_number"),
    [("coder", 1), ("coder", 2), ("reviewer", 1), ("reviewer", 2)],
)
def test_a_brief_is_markdown_with_headings_and_no_json(tmp_path, role, round_number):
    loop = ruled(tmp_path)
    assert submit(loop, SUBMITTED).returncode == 0
    fix_review(loop)
    done = brief(loop, role, round_number, "S1", "--base", "b" * 40)
    assert done.returncode == 0, done.stderr
    out = done.stdout
    assert out.startswith('Slice S1-first-thing of epic "epic"\n\n')
    for heading in HEADINGS:
        assert f"\n{heading}\n" in out, (heading, out)
    assert ("\n## Findings of the review of round 1\n" in out) == (round_number == 2)
    assert "{" not in out and '"problem"' not in out and "```json" not in out, out
    for line in (
        "- Reports stay JSON.",
        "- Do not push.",
        "- Out of scope: the retro.",
        "  - nested line",
        "- [ ] AC1: `true` -> pass",
    ):
        assert line in out, (line, out)


def test_each_finding_has_its_heading_and_three_lines(tmp_path):
    loop = ruled(tmp_path)
    fix_review(loop)
    out = brief(loop, "coder", 2).stdout
    assert (
        "### 1 [P2] lost write\n\n- Where: a.py:3\n- Problem: p\n- Fix: f\n" in out
    ), out


def test_the_brief_takes_the_newest_review_below_its_round(tmp_path):
    loop = ruled(tmp_path)
    fix_review(loop, 1)
    done = brief(loop, "coder", 3)
    assert done.returncode == 0, done.stderr
    assert (
        "## Findings of the review of round 1" in done.stdout
        and "lost write" in done.stdout
    )


def test_a_review_that_passed_gives_the_coder_no_findings(tmp_path):
    loop = ruled(tmp_path)
    fix_review(loop, 1, verdict="ship")
    out = brief(loop, "coder", 2).stdout
    assert "lost write" not in out and "passed" in out, out


def test_the_brief_names_the_branch_and_how_to_start_it(tmp_path):
    loop = ruled(tmp_path)
    out = brief(loop, "coder", 1, "S1", "--base", "b" * 40).stdout
    assert f"git switch -c slices/epic-S1-first-thing {'b' * 40}" in out, out
    assert "slices-children" not in out
    other = brief(
        loop, "coder", 1, "S1", "--branch", "feat/x", "--register", "/repo"
    ).stdout
    assert "`feat/x`" in other and "slices/epic-" not in other, other
    assert (
        "git -C /repo rev-parse --absolute-git-dir" in other
        and "slices-children" in other
    )


def test_the_brief_lists_the_decisions_of_the_user_still_standing(tmp_path):
    loop = ruled(tmp_path)
    for by, chosen in (
        ("user", "old choice"),
        ("main", "agent choice"),
        ("user", "new choice"),
    ):
        extra = ["revises=L1"] if chosen == "new choice" else []
        slices(
            "record",
            loop,
            "decided",
            "--slice",
            "S1",
            "--by",
            by,
            f"chosen={chosen}",
            "over=o",
            "why=w",
            "revert=r",
            *extra,
        )
    out = brief(loop).stdout
    assert (
        "new choice" in out and "old choice" not in out and "agent choice" not in out
    ), out


@pytest.mark.parametrize(
    ("block", "word"),
    [
        (RULED.replace("it works.", "word " * 41), "40 words"),
        (RULED.replace("`true` -> pass", "the thing works"), "AC1"),
        (
            RULED.replace("the user reads the page -> pending user", "it reads well"),
            "AC2",
        ),
    ],
)
def test_a_long_goal_and_a_criterion_without_a_command_are_refused(
    tmp_path, block, word
):
    loop = ruled(tmp_path, block)
    done = brief(loop)
    assert (
        done.returncode == 2 and word in done.stderr and "--old-plan" in done.stderr
    ), done.stderr
    assert done.stdout == ""
    old = brief(loop, "coder", 1, "S1", "--old-plan")
    assert old.returncode == 0, old.stderr


def test_the_reviewer_brief_links_the_coder_report(tmp_path):
    loop = ruled(tmp_path)
    assert submit(loop, SUBMITTED).returncode == 0
    out = brief(
        loop, "reviewer", 1, "S1", "--base", "b" * 40, "--head", "c" * 40
    ).stdout
    path = loop / "reports" / "S1-first-thing-coder-r1.json"
    assert f"[{path.name}]({path})" in out, out
    assert f"git diff {'b' * 40}..{'c' * 40}" in out, out


def git(tree, *args):
    done = subprocess.run(
        ["git", "-C", str(tree), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


@pytest.fixture
def commits(tmp_path):
    tree = tmp_path / "repo"
    tree.mkdir()
    git(tree, "init", "-q", "-b", "trunk")
    git(tree, "commit", "-q", "--allow-empty", "-m", "base")
    base = git(tree, "rev-parse", "HEAD")
    git(tree, "commit", "-q", "--allow-empty", "-m", "work")
    head = git(tree, "rev-parse", "HEAD")
    git(tree, "switch", "-q", "--orphan", "other")
    git(tree, "commit", "-q", "--allow-empty", "-m", "unrelated")
    return tree, base, head, git(tree, "rev-parse", "HEAD")


def test_submit_refuses_a_head_that_does_not_descend_from_the_base(tmp_path, commits):
    tree, base, head, unrelated = commits
    loop = ruled(tmp_path)
    done = slices(
        "brief",
        loop,
        "S1",
        "--role",
        "coder",
        "--round",
        1,
        "--worktree",
        tree,
        "--base",
        base,
    )
    assert done.returncode == 0, done.stderr
    for wrong in (unrelated, "f" * 40):
        refused = submit(loop, {**SUBMITTED, "head": wrong})
        assert refused.returncode == 2 and base in refused.stderr, refused.stderr
        assert not (loop / "reports").exists() and not (loop / "log.jsonl").exists()
    # A later round printed without --base keeps the base of the slice.
    brief(loop, "coder", 1, "S1", "--old-plan")
    done = slices(
        "brief", loop, "S1", "--role", "coder", "--round", 1, "--worktree", tree
    )
    assert submit(loop, {**SUBMITTED, "head": unrelated}).returncode == 2
    assert submit(loop, {**SUBMITTED, "head": head}).returncode == 0


def criterion(value, name="AC2"):
    return [{"id": name, "command": "", "output": "o", "pass": value}]


def test_a_criterion_the_plan_leaves_to_the_user_is_handed_in_as_pending(tmp_path):
    loop = ruled(tmp_path)
    done = submit(loop, {**SUBMITTED, "acceptance": criterion("pending user", "AC1")})
    assert done.returncode == 2 and "AC1" in done.stderr, done.stderr
    done = submit(loop, {**SUBMITTED, "acceptance": criterion("pending user")})
    assert done.returncode == 0, done.stderr
    assert "`pending user`" in brief(loop).stdout and "AC2" in brief(loop).stdout
    review = {
        **REVIEWER,
        "round": 1,
        "probes": [PROBE],
        "acceptance": [{"id": "AC2", "pass": "pending user", "evidence": "e"}],
    }
    done = submit(loop, review, "reviewer", 1)
    assert done.returncode == 0, done.stderr


@pytest.mark.parametrize(
    ("change", "name"),
    [
        ({"acceptance": [{"id": "AC1", "pass": False, "evidence": "e"}]}, "verdict"),
        ({"acceptance": []}, "verdict"),
        ({"probes": []}, "probes"),
    ],
)
def test_submit_holds_a_review_to_what_the_wave_checked(tmp_path, change, name):
    loop = ruled(tmp_path)
    review = {**REVIEWER, "round": 1, "probes": [PROBE], **change}
    done = submit(loop, review, "reviewer", 1)
    assert done.returncode == 2 and name in done.stderr, done.stderr
    assert not (loop / "reports").exists()
