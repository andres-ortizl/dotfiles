"""`slices brief` prints everything an agent needs to start a slice and hand in its report."""

import json
import shlex
import subprocess
from pathlib import Path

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
    assert out.startswith(
        '# First thing\nSlice S1-first-thing of epic "epic"\nreviewer, round 1\n\n'
    )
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
    assert "coder's report" not in brief(loop, "coder").stdout


def test_the_brief_says_which_fields_tie_the_report_to_its_round(tmp_path):
    loop = loop_of(tmp_path)
    assert "set `round` to 1 and `sha`" in brief(loop, "reviewer").stdout
    assert "set `head`" in brief(loop, "coder").stdout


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
    assert out.startswith(
        f'# First thing\nSlice S1-first-thing of epic "epic"\n{role}, round {round_number}\n\n'
    )
    wanted = [
        "## Goal",
        "## Constraints",
        *(
            [
                f"## Findings to {'fix' if role == 'coder' else 'check'} (review of round 1)"
            ]
            if round_number == 2
            else []
        ),
        "## Design",
        "## Steps",
        "## Done when",
        "## Places",
    ]
    assert [line for line in out.splitlines() if line.startswith("## ")] == wanted, out
    assert "{" not in out and '"problem"' not in out and "```json" not in out, out
    for line in (
        "- Reports stay JSON.",
        "- Do not push.",
        "- Out of scope: the retro.",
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
        "## Findings to fix (review of round 1)" in done.stdout
        and "lost write" in done.stdout
    )


def test_a_review_that_passed_gives_the_coder_no_findings(tmp_path):
    loop = ruled(tmp_path)
    fix_review(
        loop,
        1,
        verdict="ship",
        acceptance=[
            *REVIEWER["acceptance"],
            {"id": "AC2", "pass": "pending user", "evidence": "e"},
        ],
    )
    out = brief(loop, "coder", 2).stdout
    assert "lost write" not in out and "passed" in out, out


def test_the_brief_names_the_branch_and_how_to_start_it(tmp_path):
    loop = ruled(tmp_path)
    out = brief(loop, "coder", 1, "S1", "--base", "b" * 40).stdout
    assert (
        "- Branch: slices/epic-S1-first-thing\n" in out
        and "create it from the base commit with `git switch -c`" in out
    ), out
    assert "slices-children" not in out
    other = brief(
        loop, "coder", 1, "S1", "--branch", "feat/x", "--register", "/repo"
    ).stdout
    assert "- Branch: feat/x\n" in other and "slices/epic-" not in other, other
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
    assert "git diff" in out and "b" * 40 in out and "c" * 40 in out, out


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
        "acceptance": [
            *REVIEWER["acceptance"],
            {"id": "AC2", "pass": "pending user", "evidence": "e"},
        ],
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


def decided(loop, slice_id, chosen, *more):
    done = slices(
        "record",
        loop,
        "decided",
        "--slice",
        slice_id,
        "--by",
        "user",
        f"chosen={chosen}",
        *more,
    )
    assert done.returncode == 0, done.stderr


def test_a_user_decision_that_holds_only_its_choice_prints(tmp_path):
    loop = ruled(tmp_path)
    decided(loop, "S1", "bare choice")
    done = brief(loop)
    assert done.returncode == 0, done.stderr
    assert "- L1: bare choice\n" in done.stdout, done.stdout


def test_only_the_decisions_of_the_slice_or_of_the_whole_plan_are_printed(tmp_path):
    loop = ruled(tmp_path)
    decided(loop, "S1", "of this slice")
    decided(loop, "plan", "of the plan")
    decided(loop, "S2", "of another slice")
    out = brief(loop).stdout
    assert (
        "of this slice" in out and "of the plan" in out and "another slice" not in out
    ), out


def test_a_locked_decision_of_the_next_plan_is_left_out(tmp_path):
    loop = ruled(tmp_path)
    plan = (loop / "plan.md").read_text()
    locked = "- Keep it local.\n- Webhooks enter the web.\n  The API checks them. (next plan)\n- Triggers are set. (next plan)\n- One PR.\n"
    (loop / "plan.md").write_text(plan.replace("- Keep it local.\n", locked))
    out = brief(loop).stdout
    assert "Keep it local." in out and "One PR." in out, out
    assert "Webhooks" not in out and "Triggers" not in out, out


NOTED = RULED.replace(
    "- **Out of scope:** the retro.\n",
    """- **Out of scope:** the retro.
- **Touches:** a.py
- **Paid check, at most 12 USD:** six changes.
- **Checked by hand:**
  - open the page
- **Merge:** manual
""",
)


def test_the_design_is_printed_in_round_one_and_linked_after_it(tmp_path):
    loop = ruled(tmp_path, NOTED)
    link = f"[plan.md]({loop / 'plan.md'})"
    first = brief(loop).stdout
    assert "  - nested line" in first and link not in first, first
    fix_review(loop)
    for role, round_number in (("coder", 2), ("reviewer", 1)):
        out = brief(loop, role, round_number).stdout
        assert "nested line" not in out and link in out, out
        assert (
            "a.py\n- **" not in out and "Touches" not in out and "manual" not in out
        ), out


def test_done_when_holds_the_paid_check_and_the_checks_by_hand(tmp_path):
    out = brief(ruled(tmp_path, NOTED)).stdout
    done = out.split("## Done when\n\n")[1].split("\n\n## ")[0]
    assert (
        "- [ ] Paid check, at most 12 USD (run it once; ask before you repeat it): six changes."
        in done
    ), done
    assert "- [ ] Checked by hand:\n  - open the page" in done, done


def test_the_brief_says_each_place_and_command_once(tmp_path):
    loop = ruled(tmp_path)
    out = brief(loop, "coder", 1, "S1", "--base", "b" * 40).stdout
    places = out.split("## Places\n\n")[1]
    assert out.count("b" * 40) == 1 and "b" * 40 in places, out
    assert out.count("/w/tree") == 1 and out.count("slices/epic-S1-first-thing") == 1, (
        out
    )
    assert sum(" submit " in line for line in out.splitlines()) == 1, out
    assert out.count("Do not push") == 1, out
    assert "## Delivery" not in out and "profile.toml" not in out, out


def test_do_not_push_is_said_once_when_the_slice_does_not_say_it(tmp_path):
    out = brief(loop_of(tmp_path)).stdout
    assert out.count("Do not push") == 1, out


def steps(out):
    return out.split("## Steps\n\n")[1].split("\n\n## ")[0]


def test_every_role_is_told_its_main_step(tmp_path):
    loop = ruled(tmp_path)
    assert "Implement the goal, test first." in steps(brief(loop).stdout)
    fix_review(loop)
    fix = steps(brief(loop, "coder", 2).stdout)
    assert "Fix each finding above." in fix and "Implement the goal" not in fix, fix
    out = brief(
        loop, "reviewer", 1, "S1", "--base", "b" * 40, "--head", "c" * 40
    ).stdout
    assert "Review `git diff" in steps(out), out


AGENTS = Path(__file__).resolve().parents[3] / "agents"


@pytest.mark.parametrize(
    ("role", "round_number", "rule"),
    [
        ("reviewer", 1, "re-run its command yourself"),
        ("coder", 1, "criterion cannot be met as written"),
        ("coder", 1, "leave the change unfinished"),
        ("coder", 1, "cannot start from the base"),
        ("coder", 1, "chdir to an absolute path"),
        ("reviewer", 1, "chdir to an absolute path"),
        ("coder", 2, "Run each AC command again"),
    ],
)
def test_each_rule_of_the_wave_is_said_once_in_the_brief_or_the_agent_file(
    tmp_path, role, round_number, rule
):
    loop = ruled(tmp_path)
    fix_review(loop)
    out = brief(loop, role, round_number, "S1", "--base", "b" * 40).stdout
    assert (out + (AGENTS / f"{role}.md").read_text()).count(rule) == 1, rule


@pytest.mark.parametrize("role", ["coder", "reviewer"])
def test_an_agent_without_a_submit_command_is_told_to_give_the_json_block(role):
    text = (AGENTS / f"{role}.md").read_text()
    assert "no `submit` command" in text and f"schemas/{role}.json" in text


def test_a_refused_head_names_the_brief_to_print_again(tmp_path, commits):
    tree, base, _, unrelated = commits
    loop = ruled(tmp_path)
    slices(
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
    refused = submit(loop, {**SUBMITTED, "head": unrelated})
    command = shlex.join(
        [
            str(SLICES),
            "brief",
            str(loop),
            "S1-first-thing",
            "--role",
            "coder",
            "--round",
            "1",
            "--worktree",
            str(tree),
        ]
    )
    assert f"`{command} --base <new base>`" in refused.stderr, refused.stderr


def test_a_ship_that_leaves_a_criterion_of_the_plan_out_is_refused(tmp_path):
    loop = ruled(tmp_path)
    review = {**REVIEWER, "round": 1, "probes": [PROBE]}
    done = submit(loop, review, "reviewer", 1)
    assert done.returncode == 2 and "AC2" in done.stderr, done.stderr
    assert not (loop / "reports").exists()
    both = [
        *REVIEWER["acceptance"],
        {"id": "AC2", "pass": "pending user", "evidence": "e"},
    ]
    assert submit(loop, {**review, "acceptance": both}, "reviewer", 1).returncode == 0
    fix = {**review, "verdict": "fix", "round": 2}
    assert submit(loop, fix, "reviewer", 2).returncode == 0


def test_the_first_coder_brief_keeps_the_other_fields_of_the_plan(tmp_path):
    block = RULED.replace(
        "- **Acceptance:**",
        "- **Touches:** `a.py`,\n  its tests.\n- **Paid check, 2 USD:** run it.\n- **Acceptance:**",
    )
    loop = ruled(tmp_path, block)
    fix_review(loop)
    out = brief(loop, "coder", 1).stdout
    notes = "## Also in the plan\n\n- Touches: `a.py`,\n  its tests.\n\n## Steps"
    assert notes in out, out
    assert (
        "- [ ] Paid check, 2 USD (run it once; ask before you repeat it): run it."
        in out
    )
    assert "## Also in the plan" not in brief(loop, "coder", 2).stdout


def test_a_fix_round_repeats_the_commands_and_not_the_paid_check(tmp_path):
    loop = ruled(tmp_path, NOTED)
    fix_review(loop)
    out = brief(loop, "coder", 2).stdout
    assert "Run each AC command again after your fixes." in steps(out), out
    assert "every criterion" not in out, out
    assert (
        "Paid check, at most 12 USD (run it once; ask before you repeat it)" in out
    ), out
    assert "Checked by hand (" not in out, out


def test_the_text_before_the_first_field_is_printed(tmp_path):
    loop = ruled(
        tmp_path,
        RULED.replace(
            "First thing\n", "First thing\n\nA dated note of the user.\n\n", 1
        ),
    )
    out = brief(loop).stdout
    assert "## Also in the plan\n\nA dated note of the user.\n" in out, out


def test_a_slice_with_no_goal_is_refused_unless_the_plan_is_old(tmp_path):
    block = RULED.replace("- **Goal:** it works.", "**Goal.** It works.")
    loop = ruled(tmp_path, block)
    done = brief(loop)
    assert (
        done.returncode == 2
        and "- **Goal:**" in done.stderr
        and "--old-plan" in done.stderr
    ), done.stderr
    old = brief(loop, "coder", 1, "S1", "--old-plan")
    assert old.returncode == 0 and "**Goal.** It works." in old.stdout, old.stderr


def test_fields_with_nothing_to_say_are_left_out(tmp_path):
    block = RULED.replace(
        "it works.\n- **Constraints:** Reports stay JSON. Do not push.\n",
        "it works.\n- **Constraints:** none\n",
    ).replace(
        "- **Acceptance:**",
        "- **Packs:** none\n- **Depends on:** None.\n- **Claims:**\n- **Linear:** ABC-1\n- **Merge:** manual\n- **Ends in:** a local change\n- **Acceptance:**",
    )
    out = brief(ruled(tmp_path, block)).stdout
    for name in ("Packs", "Depends on", "Claims", "Linear", "Merge", "- none"):
        assert name not in out, (name, out)
    assert "- Ends in: a local change" in out, out


def test_the_brief_names_the_slice_id_once_at_its_head(tmp_path):
    head = brief(ruled(tmp_path)).stdout.split("\n\n")[0]
    assert head.count("S1-first-thing") == 1, head
