from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def test_a_loop_is_a_plan_a_slice_table_and_a_log():
    assert sorted(p.name for p in TEMPLATES.iterdir()) == ["loop.md", "plan.md"]
    loop = (TEMPLATES / "loop.md").read_text()
    assert "| Slice | Status | PR | Run |" in loop
    assert (
        "Decided for you" not in loop
        and "Follow-ups" not in loop
        and "Goal" not in loop
    )


def test_the_plan_heading_carries_the_slug():
    assert "### S1-<slug>: <name>" in (TEMPLATES / "plan.md").read_text()
