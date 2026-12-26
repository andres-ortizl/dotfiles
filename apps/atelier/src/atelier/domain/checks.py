"""What can be wrong with a check before anybody runs it, and whether it could run at all."""

import re
import shlex
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from atelier.domain.plan import Check, Expected, Slice

SEARCHES = {"grep", "egrep", "rg", "ag"}
# A redirection with its file, a word with its quotes, or an operator.
TOKEN = re.compile(
    r"""(?P<redirection>\d*&?[<>][<>&]*\s*[^\s|;&()<>]*)"""
    r"""|(?P<word>(?:[^\s'"\\|;&()<>]|\\.|'[^']*'|"(?:\\.|[^"\\])*")+)"""
    r"""|(?P<operator>[|;&()]+)"""
)
RANGE = re.compile(r"[^\s.]\.\.\.?[^\s.]")
NOT_A_PATH = re.compile(r"^(HEAD\S*|origin/\S+|\S*~\d*|[0-9a-f]{7,40})$")
# Only the shell's own error line: other output can quote the phrase.
NO_PROGRAM = re.compile(
    r"^(?:\S*/)?(?:ba|z|da)?sh:(?: line \d+:| \d+:)? "
    r"(?:\S+: command not found|command not found: \S+|\S+: not found)$",
    re.MULTILINE,
)
NO_FILE = re.compile(
    r"can't open file '([^']+)'|(\S+): No such file or directory"
    r"|No such file or directory: '([^']+)'|file or directory not found: (\S+)"
)


@dataclass(frozen=True)
class Outcome:
    """How a command ended; `exit` is None when it was stopped for taking too long."""

    exit: int | None
    output: str
    seconds: float


def problems_of(slice: Slice, immutable: Sequence[str] = ()) -> list[str]:
    """`immutable` are paths that keep old text on purpose, so a search there always finds it."""
    found = [f"{slice.id}: {problem}" for problem in slice.problems]
    for check in slice.checks:
        if check.expected is not Expected.USER:
            found += [
                f"{check.id}: {problem}"
                for problem in command_problems(check, immutable)
            ]
    return found


def command_problems(check: Check, immutable: Sequence[str]) -> list[str]:
    problems = []
    for words, reads_a_pipe in parts(check.text):
        if words[:2] == ["cd", "-"]:
            problems.append("`cd -` goes nowhere in a new shell; use an absolute path")
        if runs_a_whole_suite(words) and "whole suite" not in check.note:
            problems.append(
                "name the test files that cover this slice. When it really needs the whole"
                " suite, say why: `-> pass: whole suite because ...`"
            )
        if words[:2] == ["git", "grep"] and any(
            RANGE.search(word) and not word.startswith("-") for word in words
        ):
            problems.append("`git grep` takes one commit, not a range A..B")
        if check.expected is Expected.NO_OUTPUT:
            problems += [
                f"it searches {path}, which keeps old text; leave it out with ':!{path}'"
                for path in searched_records(words, immutable, reads_a_pipe)
            ]
    return problems


def parts(command: str) -> list[tuple[list[str], bool]]:
    """The words of each simple command, and whether it reads what the one before it prints."""
    found: list[tuple[list[str], bool]] = [([], False)]
    for token in TOKEN.finditer(command):
        if operator := token["operator"]:
            found.append(([], operator in ("|", "|&")))
        elif word := token["word"]:
            found[-1][0].extend(shlex.split(word))
    return found


def runs_a_whole_suite(words: Sequence[str]) -> bool:
    if words and words[0] in SEARCHES | {"git", "echo"}:
        return False
    for index, word in enumerate(words):
        rest = words[index + 1 :]
        # `uv run --with pytest pytest a.py` names the program and, before it, the package.
        if word.rpartition("/")[2] == "pytest" and words[index - 1 : index] != [
            "--with"
        ]:
            return not any(".py" in argument for argument in rest)
        if word == "bun" and rest[:1] == ["test"]:
            return not any(re.search(r"\.[jt]sx?$", argument) for argument in rest)
    return False


def searched_records(
    words: Sequence[str], immutable: Sequence[str], reads_a_pipe: bool
) -> list[str]:
    is_git = words[:2] == ["git", "grep"]
    if not is_git and (not words or words[0] not in SEARCHES):
        return []
    arguments = [
        word for word in words[2 if is_git else 1 :] if not word.startswith("-")
    ]
    paths = [path for path in arguments[1:] if not NOT_A_PATH.match(path)]
    excluded = [
        re.sub(r"^:(?:!|\^|\(exclude\))", "", path)
        for path in paths
        if path.startswith(":")
    ]
    searched = [path for path in paths if not path.startswith(":")]
    if not searched and (is_git or not reads_a_pipe):
        searched = ["."]
    return [
        record
        for record in immutable
        if any(overlaps(path, record) for path in searched)
        and not any(contains(path, record) for path in excluded)
    ]


def contains(folder: str, path: str) -> bool:
    folder = folder.removeprefix("./").rstrip("/")
    return folder in ("", ".", path) or path.startswith(f"{folder}/")


def overlaps(path: str, record: str) -> bool:
    return contains(path, record) or contains(record, path)


def could_not_run(outcome: Outcome, new_files: Collection[str]) -> str | None:
    """Why a command failed to start; a file that the work will add is not a reason."""
    exit, output = outcome.exit, outcome.output
    if exit is None:
        return "it did not end in time"
    if exit == 0:
        return None
    if found := NO_PROGRAM.search(output):
        return found[0]
    missing = [next(filter(None, found.groups())) for found in NO_FILE.finditer(output)]
    unknown = [path for path in missing if not is_new(path, new_files)]
    if unknown:
        return (
            f"{unknown[0]} does not exist, and Touches does not list it as `path` (new)"
        )
    return f"exit {exit}" if exit in (126, 127) and not missing else None


def is_new(path: str, new_files: Collection[str]) -> bool:
    path = path.strip("'\"").removeprefix("./").partition("::")[0]
    return any(
        path == new or path.endswith(f"/{new}") or new.endswith(f"/{path}")
        for new in new_files
    )
