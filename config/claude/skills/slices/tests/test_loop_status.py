"""`slices status` on a loop folder: the slice of each PR, loop blockers and the output schema."""

from conftest import load_schema, validate

LOOP = """# epic - loop

## Slices

| Slice | Goal | Status | Evidence | PR | Run |
|---|---|---|---|---|---|
| S1-first-thing | one | pr | | https://github.com/o/r/pull/1 | |
| S12-other-thing | twelve | merged | | | |
| S13-third-thing | three | done | | | |
"""


def loop_dir(tmp_path, text=LOOP):
    (tmp_path / "loop.md").write_text(text)
    return str(tmp_path)


def test_each_pr_names_its_slice(fake, tmp_path):
    fake.pr(1)
    data = fake.status(loop_dir(tmp_path))
    assert data["prs"][0]["slice"] == "S1-first-thing"


def test_a_pr_given_by_reference_has_no_slice(fake):
    fake.pr(1)
    assert fake.status("o/r#1")["prs"][0]["slice"] is None


def test_a_merged_row_with_no_pr_link_blocks_the_loop(fake, tmp_path):
    fake.pr(1)
    data = fake.status(loop_dir(tmp_path))
    blockers = data["loop_blockers"]
    assert [(b["kind"], b["slice"]) for b in blockers] == [
        ("pr_missing", "S12-other-thing")
    ]


def test_output_validates_against_the_status_schema(fake, tmp_path):
    fake.pr(1)
    data = fake.status(loop_dir(tmp_path))
    assert data["schema"] == 2
    assert validate(data, load_schema("status")) == []
    fake.pr(2, state="MERGED", merge_commit="c" * 40)
    assert validate(fake.status("o/r#2"), load_schema("status")) == []
