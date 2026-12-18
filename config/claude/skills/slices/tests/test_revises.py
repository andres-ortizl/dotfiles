import json

LOOP = """# epic - loop

| Slice | Goal | Status | Evidence | PR |
|---|---|---|---|---|
| S1 | x | pr | | https://github.com/o/r/pull/1 |

## Decided for you

| Date | Slice | Decided | Over | Why | Revert | Revises | Veto |
|---|---|---|---|---|---|---|---|
{rows}
"""

NONE_ROW = "| 2026-12-17 | S2 | a | b | c | d | none | |"
REVISING_ROW = "| 2026-12-17 | S29 | routes | types | c | d | 2026-12-17 plan | |"
ANSWER = "- **2026-12-18 S29:** revised: 2026-12-17 plan (types) -> routes; user answered: confirmed\n"


def loop_dir(tmp_path, rows, logbook=""):
    (tmp_path / "loop.md").write_text(LOOP.format(rows="\n".join(rows)))
    (tmp_path / "logbook.md").write_text("# logbook\n" + logbook)
    return str(tmp_path)


def test_a_row_that_revises_without_a_recorded_answer_blocks(fake, tmp_path):
    fake.pr(1)
    done = fake.run("status", "--json", loop_dir(tmp_path, [NONE_ROW, REVISING_ROW]))
    data = json.loads(done.stdout)
    assert [b["kind"] for b in data["loop_blockers"]] == ["revision_unconfirmed"]
    assert "S29" in data["loop_blockers"][0]["detail"]


def test_a_revised_line_naming_the_revised_line_clears_it(fake, tmp_path):
    fake.pr(1)
    data = fake.status(loop_dir(tmp_path, [REVISING_ROW], ANSWER))
    assert data["loop_blockers"] == []


def test_a_revised_line_for_another_line_does_not_clear_it(fake, tmp_path):
    fake.pr(1)
    other = "- **2026-12-18 S29:** revised: 2026-12-10 S5 -> x; user answered: ok\n"
    data = fake.status(loop_dir(tmp_path, [REVISING_ROW], other))
    assert len(data["loop_blockers"]) == 1


def test_rows_that_revise_nothing_do_not_block(fake, tmp_path):
    fake.pr(1)
    data = fake.status(loop_dir(tmp_path, [NONE_ROW]))
    assert data["loop_blockers"] == []


def test_check_exits_3_on_a_loop_blocker(fake, tmp_path):
    fake.pr(1)
    path = loop_dir(tmp_path, [REVISING_ROW])
    assert fake.run("status", "--check", path).returncode == 3
