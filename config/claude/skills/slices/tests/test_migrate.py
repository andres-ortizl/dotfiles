"""`slices migrate` turns a loop of free-text files into plan.md slugs, a short loop.md and log.jsonl."""

from collections import Counter

from conftest import load_schema, validate
from test_log import check, records, slices

PLAN = """# epic - plan

### S1: system workflow per config hash
- **Goal:** one

### S2: the public parse routes
- **Goal:** two

### S12: a Runs page
- **Goal:** twelve
"""

LOOP = """# epic - loop

Status values: todo | doing

| Slice | Goal | Status | Evidence | PR | Run |
|---|---|---|---|---|---|
| S1 | system workflow | merged | 57990a8846: AC pass | [#1](https://github.com/o/r/pull/1) | |
| S2 | routes | doing | | | |
| S12 | runs page | merged | | | |
| HR | added: Hugo's review | done | | | |

## Decided for you

Decisions taken without asking.

| Date | Slice | Decided | Over | Why | Revert | Veto |
|---|---|---|---|---|---|---|
| 2026-12-04 | S1 | derive five | derive all | validators | swap | |
| 2026-12-04 | S1 | ~~PATCH clears~~ superseded: kept | | Andres chose | | |
| 2026-12-05 | S2 | x | y | z | w | no, wrong |

## Follow-ups

P2 findings.

| Slice | Finding | Location | Outcome |
|---|---|---|---|
| S1 | field named - accepted | `atomic.py` | fix in S30 |
| S2 | docstrings | `checks.py` | open |
| S12 | issue one | `x.py` | issue https://github.com/o/r/issues/5 |
| S2 | a fourth | `z.py` | fixed in S22 |
"""

SIGNALS = """# epic - signals

<!-- template comment -->
- 2026-12-03 [reviewer] [slice] generated files -> map them
- [plan] git grep takes a tree
- [S12] [reviewer] [repo] late finding -> ask earlier [used]
- 2026-12-04: free text
- 2026-12-04 [general-purpose] [repo] a thing [dropped: dup]
"""

LOGBOOK = """# epic - logbook

- 2026-12-03 plan written; reviewer fix
- decided: S1 derives only five. Alt: all. Revert: swap.
- 2026-12-04 decided (Andres): option A
- 2026-12-03 Andres: pages IN
- 2026-12-04 S12 reviewer round 2 Verdict: pass
"""


def migrate(loop, *args):
    return slices("migrate", loop, "--user", "Andres", *args)


def legacy_loop(tmp_path):
    for name, text in (
        ("plan.md", PLAN),
        ("loop.md", LOOP),
        ("signals.md", SIGNALS),
        ("logbook.md", LOGBOOK),
    ):
        (tmp_path / name).write_text(text)
    return tmp_path


def test_migrate_counts_every_old_line_once(tmp_path):
    loop = legacy_loop(tmp_path)
    done = migrate(loop)
    assert done.returncode == 0, done.stderr
    assert Counter(r["kind"] for r in records(loop)) == {
        "decided": 6,
        "event": 4,
        "followup": 4,
        "signal": 5,
        "outcome": 6,
    }
    assert [check(r) for r in records(loop)] == [[]] * len(records(loop))


def test_slugs_come_from_the_plan_headings_and_reach_every_file(tmp_path):
    loop = legacy_loop(tmp_path)
    migrate(loop)
    plan = (loop / "plan.md").read_text()
    assert "### S1-system-workflow-config: system workflow per config hash" in plan
    assert (
        "### S12-runs-page: a Runs page" in plan
        and "### HR-hugo-s-review: Hugo's review (added)" in plan
    )
    text = (loop / "loop.md").read_text()
    assert "## Slices" in text and "| Slice | Status | PR | Run |" in text
    assert (
        "| S12-runs-page | merged |" in text
        and "| S2-public-parse-routes | coding |" in text
    )
    assert (
        "Decided for you" not in text
        and "Follow-ups" not in text
        and "Goal" not in text
    )
    assert {r["slice"] for r in records(loop)} <= {
        "plan",
        "S1-system-workflow-config",
        "S2-public-parse-routes",
        "S12-runs-page",
        "HR-hugo-s-review",
    }


def test_old_files_move_to_legacy_and_the_loop_reads_as_before(tmp_path):
    loop = legacy_loop(tmp_path)
    migrate(loop)
    assert sorted(p.name for p in (loop / "legacy").iterdir()) == [
        "logbook.md",
        "loop.md",
        "signals.md",
    ]
    assert not (loop / "signals.md").exists() and not (loop / "logbook.md").exists()
    assert migrate(loop).returncode == 1


def test_signals_decisions_and_outcomes_keep_their_meaning(tmp_path):
    loop = legacy_loop(tmp_path)
    migrate(loop)
    got = records(loop)
    signals = [r for r in got if r["kind"] == "signal"]
    assert (
        signals[0]["by"],
        signals[0]["scope"],
        signals[0]["fix"],
        signals[0]["at"],
    ) == ("reviewer", "slice", "map them", "2026-12-03")
    assert signals[1]["slice"] == "plan" and signals[1]["legacy"] is True
    assert signals[2]["slice"] == "S12-runs-page" and signals[2]["scope"] == "repo"
    by_id = {r["id"]: r for r in got}
    results = Counter(
        (by_id[o["closes"]]["kind"], o["result"]) for o in got if o["kind"] == "outcome"
    )
    assert results == {
        ("signal", "used"): 1,
        ("signal", "dropped"): 1,
        ("decided", "vetoed"): 1,
        ("decided", "dropped"): 1,
        ("followup", "fixed"): 1,
        ("followup", "issue"): 1,
    }
    users = [r for r in got if r["kind"] == "decided" and r["by"] == "user"]
    assert sorted(r["chosen"] for r in users) == ["option A", "pages IN"]
    assert (
        "S2-public-parse-routes"
        in slices("log", loop, "--kind", "decided", "--slice", "S2").stdout
    )


def test_status_reads_the_migrated_loop(fake, tmp_path):
    loop = legacy_loop(tmp_path)
    migrate(loop)
    fake.pr(1, state="MERGED", merge_commit="c" * 40)
    data = fake.status(str(loop))
    assert data["prs"][0]["slice"] == "S1-system-workflow-config"
    assert data["signals_open"] == 3 and data["followups_open"] == 2
    assert [b["slice"] for b in data["loop_blockers"]] == ["S12-runs-page"]
    assert validate(data, load_schema("status")) == []


def untouched(loop):
    return (
        not (loop / "log.jsonl").exists()
        and not (loop / "legacy").exists()
        and (loop / "signals.md").exists()
    )


def test_a_slice_row_below_follow_ups_is_refused_with_its_line(tmp_path):
    loop = legacy_loop(tmp_path)
    (loop / "loop.md").write_text(LOOP + "| S32 | a late slice | coding | | | |\n")
    done = migrate(loop)
    line = len((LOOP + "x").splitlines())
    assert done.returncode == 1 and f"loop.md:{line}" in done.stderr
    assert "6 cells" in done.stderr and "fix loop.md" in done.stderr
    assert untouched(loop)


def test_a_follow_ups_row_that_holds_a_status_is_refused(tmp_path):
    loop = legacy_loop(tmp_path)
    (loop / "loop.md").write_text(LOOP + "| S33 | todo | | |\n")
    done = migrate(loop)
    assert done.returncode == 1 and "Status value" in done.stderr
    assert untouched(loop)


def test_a_follow_up_without_a_fixed_result_stays_open_and_keeps_its_text(tmp_path):
    loop = legacy_loop(tmp_path)
    migrate(loop)
    got = records(loop)
    (kept,) = [
        r
        for r in got
        if r["kind"] == "followup" and r["finding"] == "field named - accepted"
    ]
    assert not [r for r in got if r["kind"] == "outcome" and r["closes"] == kept["id"]]
    assert any(
        r["kind"] == "event" and kept["id"] in r["text"] and "fix in S30" in r["text"]
        for r in got
    )


def test_an_outcome_takes_the_slice_of_the_record_it_closes(tmp_path):
    loop = legacy_loop(tmp_path)
    migrate(loop)
    got = records(loop)
    by_id = {r["id"]: r for r in got}
    for outcome in (r for r in got if r["kind"] == "outcome"):
        assert outcome["slice"] == by_id[outcome["closes"]]["slice"]
    assert [
        r["slice"]
        for r in got
        if r["kind"] == "outcome" and by_id[r["closes"]]["kind"] == "followup"
    ] == ["S12-runs-page", "S2-public-parse-routes"]


def test_migrated_records_name_the_line_they_came_from(tmp_path):
    loop = legacy_loop(tmp_path)
    migrate(loop)
    got = records(loop)
    first = next(r for r in got if r["kind"] == "signal")
    assert first["source"] == "signals.md:4"
    decided = next(r for r in got if r["kind"] == "decided" and r["by"] == "user")
    assert decided["source"] == "logbook.md:5"
    followup = next(r for r in got if r["kind"] == "followup")
    assert followup["source"].startswith("loop.md:")
    assert all(check(r) == [] for r in got)


def test_migrate_needs_the_name_the_logbook_uses_for_the_user(tmp_path):
    loop = legacy_loop(tmp_path)
    done = slices("migrate", loop)
    assert done.returncode != 0 and "--user" in done.stderr
    assert not (loop / "log.jsonl").exists()


def test_the_given_name_and_the_word_user_both_mark_the_users_decisions(tmp_path):
    loop = legacy_loop(tmp_path)
    logbook = loop / "logbook.md"
    logbook.write_text(
        logbook.read_text()
        + "- 2026-12-05 decided (user): option C\n- 2026-12-06 decided (Robin): option D\n"
    )
    assert slices("migrate", loop, "--user", "Robin").returncode == 0
    users = [
        r["chosen"]
        for r in records(loop)
        if r["kind"] == "decided" and r["by"] == "user"
    ]
    assert "option C" in users and "option D" in users
