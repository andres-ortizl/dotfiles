import re
import shlex
import subprocess
from pathlib import Path

from conftest import SLICES

LOOP = """# epic - loop

| Slice | Goal | Status |
|---|---|---|
| S1 | one | todo |
| S10 | ten | todo |
| added S1 | extra | todo |

## Other

| Slice | Goal | Status |
|---|---|---|
| S1 | elsewhere | todo |
"""


def row(path, *args):
    return subprocess.run(
        [str(SLICES), "row", str(path), *args], capture_output=True, text=True
    )


def test_exact_key_updates_only_its_row(tmp_path):
    loop = tmp_path / "loop.md"
    loop.write_text(LOOP)
    done = row(loop, "epic - loop", "S1", "Goal", "done | merged")
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "| S1 | done \\| merged | todo |"
    text = loop.read_text().split("\n")
    assert "| S1 | done \\| merged | todo |" in text
    assert "| S10 | ten | todo |" in text and "| added S1 | extra | todo |" in text
    assert "| S1 | elsewhere | todo |" in text


def test_a_prefix_key_matches_nothing(tmp_path):
    loop = tmp_path / "loop.md"
    loop.write_text(LOOP)
    done = row(loop, "epic - loop", "S", "Status", "done")
    assert done.returncode == 1 and "found 0" in done.stderr
    assert loop.read_text() == LOOP


def test_unknown_key_section_and_column_exit_1(tmp_path):
    loop = tmp_path / "loop.md"
    loop.write_text(LOOP)
    for args in (
        ("epic - loop", "S99", "Status", "x"),
        ("Nope", "S1", "Status", "x"),
        ("epic - loop", "S1", "Nope", "x"),
    ):
        done = row(loop, *args)
        assert done.returncode == 1 and "Traceback" not in done.stderr
    assert loop.read_text() == LOOP


SLUGGED = """# epic - loop

## Slices

| Slice | Status |
|---|---|
| S1-first-thing | todo |
| S12-other-thing | todo |
"""


def test_a_bare_slice_prefix_matches_one_slugged_row_exactly(tmp_path):
    loop = tmp_path / "loop.md"
    loop.write_text(SLUGGED)
    done = row(loop, "Slices", "S1", "Status", "coding")
    assert done.returncode == 0, done.stderr
    text = loop.read_text()
    assert (
        "| S1-first-thing | coding |" in text and "| S12-other-thing | todo |" in text
    )


def test_a_status_outside_the_enum_is_refused(tmp_path):
    loop = tmp_path / "loop.md"
    loop.write_text(SLUGGED)
    done = row(loop, "Slices", "S1", "Status", "doing")
    assert done.returncode == 1 and "folded" in done.stderr
    assert loop.read_text() == SLUGGED
    assert row(loop, "Slices", "S1", "Status", "folded").returncode == 0


def test_the_documented_example_runs_on_the_template(tmp_path):
    template = (Path(SLICES).parent / "templates" / "loop.md").read_text()
    loop = tmp_path / "loop.md"
    loop.write_text(template)
    example = re.search(r"Example: slices row (.*)", row(loop, "--help").stdout)
    assert example, "the help carries no example"
    args = shlex.split(example[1])
    done = row(tmp_path / args[0], *args[1:])
    assert done.returncode == 0, done.stderr
