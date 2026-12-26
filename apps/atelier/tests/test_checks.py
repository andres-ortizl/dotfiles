import pytest

from atelier.domain.checks import Outcome, could_not_run, problems_of
from atelier.domain.plan import Check, Expected, parse_plan


def plan(acceptance: str, *, goal: str = "Do it", more: str = ""):
    return parse_plan(
        f"### S1-a: A\n- **Goal:** {goal}\n{more}- **Acceptance:**\n{acceptance}\n"
    )


def problems(
    command: str, expected: str = "pass", immutable: tuple[str, ...] = ()
) -> str:
    slice = plan(f"  - AC1: `{command}` -> {expected}").slice("S1")
    return "; ".join(problems_of(slice, immutable))


def test_a_check_is_a_command_with_its_result_or_a_question_for_the_user():
    slice = plan(
        "  - AC1: `echo '->'` -> pass: the note\n"
        "  - AC2 (paid): `./bench` -> pass\n"
        "  - AC3: `rg old` -> no output\n"
        "  - AC4: does it look right -> pending user"
    ).slice("S1")
    assert slice.problems == ()
    assert [str(check) for check in slice.checks] == [
        "AC1: `echo '->'` -> pass: the note",
        "AC2 (paid): `./bench` -> pass",
        "AC3: `rg old` -> no output",
        "AC4: does it look right -> pending user",
    ]
    assert [check.id for check in slice.checks if check.runs_alone] == ["AC1", "AC3"]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("  - AC1: `ls` -> 3 passed", "write AC1 as"),
        (
            "  - AC1: `ls` -> pass\n  - AC1: `pwd` -> pass",
            "two checks have the same id",
        ),
        ("nothing", "it has no checks"),
        ("  - AC1: `ls` -> pass\n- **Goal:** again", "the field Goal is there twice"),
    ],
)
def test_a_plan_that_nobody_can_run_says_what_to_change(text, message):
    assert message in "; ".join(problems_of(plan(text).slice("S1")))


def test_a_goal_has_a_limit():
    slice = plan("  - AC1: `ls` -> pass", goal="word " * 41).slice("S1")
    assert "the goal has 41 words" in slice.problems[0]


def test_none_is_an_empty_field():
    text = plan("  - AC1: `ls` -> pass", more="- **Constraints:** None.\n")
    assert text.slice("S1").text("Constraints") == ""


def test_the_fingerprint_changes_with_a_command_and_not_with_the_goal():
    one = plan("  - AC1: `ls` -> pass").slice("S1").fingerprint
    assert plan("  - AC1: `ls` -> pass", goal="Other").slice("S1").fingerprint == one
    assert plan("  - AC1: `ls` -> no output").slice("S1").fingerprint != one


@pytest.mark.parametrize(
    ("command", "refused"),
    [
        ("uv run pytest", True),
        ("uv run pytest -q tests/", True),
        ("cd app && uv run --with pytest pytest -q", True),
        ("uv run --with pytest pytest tests/test_a.py", False),
        ("uv run pytest tests/test_a.py::test_b -q", False),
        ("bun test", True),
        ("bun test src/a.test.ts", False),
        ("rg pytest docs", False),
        ("pytest -k 'a or b;c' tests/test_a.py", False),
        ("ls && pytest 2>&1 | tail -3", True),
    ],
)
def test_a_check_names_its_test_files(command, refused):
    assert ("name the test files" in problems(command)) is refused


def test_a_whole_suite_needs_a_reason():
    assert problems("uv run pytest", "pass: whole suite because the lock changed") == ""


@pytest.mark.parametrize(
    ("command", "refused"),
    [
        ("git grep old", True),
        ("git grep old -- docs", True),
        ("rg old docs/adr/one.md", True),
        ("git grep old -- src", False),
        ("git grep old -- . ':!docs/adr'", False),
        ('rg "old|new" src', False),
        ("git grep -E 'old|new' -- . ':!docs/adr'", False),
        ("cat README | grep old", False),
        ("cat README | grep old docs/adr/one.md", True),
        ("ls; rg old 2>/dev/null", True),
        ("rg old src 2>&1", False),
    ],
)
def test_a_search_leaves_out_the_files_that_keep_old_text(command, refused):
    assert (
        "keeps old text" in problems(command, "no output", ("docs/adr",))
    ) is refused


@pytest.mark.parametrize(
    ("command", "message"),
    [("cd - && ls", "cd -"), ("git grep x HEAD~2..HEAD", "not a range")],
)
def test_a_command_that_never_works_is_refused(command, message):
    assert message in problems(command)


@pytest.mark.parametrize(
    ("expected", "exit", "output", "met"),
    [
        ("pass", 0, "x", True),
        ("pass", 1, "", False),
        ("pass", None, "", False),
        ("no output", 1, "\n", True),
        ("no output", 0, "", True),
        ("no output", 0, "found", False),
        ("no output", 2, "", False),
    ],
)
def test_when_a_check_is_met(expected, exit, output, met):
    assert Check("AC1", "x", Expected(expected)).is_met(exit, output) is met


@pytest.mark.parametrize(
    ("exit", "output", "reason"),
    [
        (0, "bash: line 1: x: command not found", None),
        (1, "1 failed", None),
        (127, "bash: line 1: nope: command not found", "command not found"),
        (
            4,
            "ERROR: file or directory not found: tests/test_old.py",
            "test_old.py does not",
        ),
        (4, "ERROR: file or directory not found: tests/test_new.py", None),
        (2, "cat: src/new.txt: No such file or directory", None),
        (126, "", "exit 126"),
        (None, "", "did not end in time"),
    ],
)
def test_a_command_that_could_not_run(exit, output, reason):
    new = {"app/tests/test_new.py", "src/new.txt"}
    found = could_not_run(Outcome(exit, output, 1), new)
    assert found is None if reason is None else reason in (found or "")


def test_the_new_files_of_a_slice_have_those_of_the_ones_before_it():
    text = """\
### S1-a: A
- **Touches:** `a.py` (new), `old.py`
### S2-b: B
- **Depends on:** S1
- **Touches:** `./b.py` (new)
### S3-c: C
- **Depends on:** S2-b
"""
    assert parse_plan(text).new_files("S3-c") == {"a.py", "b.py"}


def test_the_locked_decisions_of_both_forms():
    for text in (
        "**Locked decisions:** one\ntwo\n\n## Slices",
        "## Locked decisions\none\ntwo\n## X",
    ):
        assert parse_plan(text).locked == "one\ntwo"
