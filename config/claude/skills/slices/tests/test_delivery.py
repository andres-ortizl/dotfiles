"""`profiles/<repo>/profile.toml` says how a repository ships; `brief`, `row` and `status` apply it."""

import json
import os
import subprocess

import pytest
from conftest import SLICES, load_schema, validate
from test_brief import PLAN
from test_log import make_loop

STACK = '[delivery]\nmode = "stack"\nmax_prs = 2\nbot = "greptile"\n'
SINGLE = '[delivery]\nmode = "single"\nreason = "one small CI machine"\nbot = "kody"\n'
TABLE = """# epic - loop

## Slices

| Slice | Status | PR | Run |
|---|---|---|---|
| S1-first-thing | review | | |
| S2-second-thing | review | | |
| S3-third-thing | todo | | |
"""


def url(number):
    return f"https://github.com/o/r/pull/{number}"


class Repo:
    def __init__(self, tmp_path, profile=None):
        self.loop = make_loop(tmp_path / "myrepo" / "loops" / "epic")
        (self.loop / "plan.md").write_text(PLAN)
        (self.loop / "loop.md").write_text(TABLE)
        self.profile = tmp_path / "profiles" / "myrepo" / "profile.toml"
        self.profile.parent.mkdir(parents=True)
        if profile is not None:
            self.profile.write_text(profile)
        self.env = {**os.environ, "SLICES_PROFILES": str(tmp_path / "profiles")}

    def slices(self, *args):
        return subprocess.run(
            [str(SLICES), *map(str, args)],
            capture_output=True,
            text=True,
            env=self.env,
        )

    def brief(self):
        return self.slices(
            "brief", self.loop, "S1", "--role", "coder", "--round", 1,
            "--worktree", "/w/tree",
        )  # fmt: skip

    def pr(self, key, value):
        return self.slices("row", self.loop / "loop.md", "Slices", key, "PR", value)


@pytest.mark.parametrize(
    ("profile", "words"),
    [
        (None, ["stack", "at most 5 PRs", "no "]),
        (STACK, ["stack", "at most 2 PRs", "greptile"]),
        ('[delivery]\nmode = "stack"\n', ["stack", "at most 5 PRs"]),
        (SINGLE, ["single", "one small CI machine", "kody"]),
    ],
)
def test_the_brief_prints_the_delivery_rule(tmp_path, profile, words):
    repo = Repo(tmp_path, profile)
    done = repo.brief()
    assert done.returncode == 0, done.stderr
    rule = done.stdout.split("## Delivery\n\n")[1].split("\n\n")[0]
    for word in [*words, str(repo.profile), "Do not push"]:
        assert word in rule, (word, rule)


@pytest.mark.parametrize(
    ("profile", "name"),
    [
        ('[delivery]\nmode = "train"\n', "train"),
        ('[delivery]\nmode = "stack"\nmax_pr = 3\n', "max_pr"),
        ('[delivery]\nmode = "single"\nreason = "r"\nmax_prs = 3\n', "max_prs"),
        ('[delivry]\nmode = "single"\n', "delivry"),
        ('[delivery]\nmode = "single"\n', "reason"),
        ("[delivery\n", "line 1"),
    ],
)
def test_a_profile_the_tool_does_not_take_is_refused_by_name(tmp_path, profile, name):
    repo = Repo(tmp_path, profile)
    for done, code in (
        (repo.brief(), 2),
        (repo.pr("S1", url(1)), 1),
        (repo.slices("status", repo.loop), 1),
    ):
        assert done.returncode == code, (done.returncode, done.stderr)
        assert str(repo.profile) in done.stderr and name in done.stderr, done.stderr
    assert (repo.loop / "loop.md").read_text() == TABLE


def test_a_single_loop_refuses_a_second_pr(tmp_path):
    repo = Repo(tmp_path, SINGLE)
    assert repo.pr("S1", url(1)).returncode == 0
    before = (repo.loop / "loop.md").read_text()
    done = repo.pr("S2", url(2))
    assert done.returncode == 1 and str(repo.profile) in done.stderr, done.stderr
    assert repo.pr("S1", f"{url(1)} {url(2)}").returncode == 1
    assert (repo.loop / "loop.md").read_text() == before
    assert repo.pr("S2", f"[#1]({url(1)})").returncode == 0
    assert repo.pr("S1", url(1)).returncode == 0


def test_the_only_pr_of_a_single_loop_can_be_replaced(tmp_path):
    repo = Repo(tmp_path, SINGLE)
    assert repo.pr("S1", url(1)).returncode == 0
    assert repo.pr("S1", url(2)).returncode == 0


def test_a_stack_refuses_the_pr_over_its_limit(tmp_path):
    repo = Repo(tmp_path, STACK)
    assert repo.pr("S1", url(1)).returncode == 0
    assert repo.pr("S2", url(2)).returncode == 0
    done = repo.pr("S3", url(3))
    assert done.returncode == 1 and "2 PRs" in done.stderr, done.stderr
    assert str(repo.profile) in done.stderr


def test_without_a_file_the_sixth_pr_is_refused(tmp_path):
    repo = Repo(tmp_path)
    five = " ".join(url(n) for n in range(1, 6))
    assert repo.pr("S1", five).returncode == 0
    done = repo.pr("S2", url(6))
    assert done.returncode == 1 and str(repo.profile) in done.stderr, done.stderr


def test_a_loop_already_over_the_limit_keeps_working(tmp_path):
    repo = Repo(tmp_path, SINGLE)
    table = TABLE.replace("| review | |", f"| review | {url(1)} |", 1)
    table = table.replace("| review | |", f"| review | {url(2)} |", 1)
    (repo.loop / "loop.md").write_text(table)
    assert repo.pr("S2", f"{url(2)} merged").returncode == 0
    assert repo.pr("S3", url(1)).returncode == 0
    assert repo.pr("S3", "-").returncode == 0
    assert repo.pr("S3", url(3)).returncode == 1
    assert repo.slices("row", repo.loop / "loop.md", "Slices", "S3", "Status", "done").returncode == 0  # fmt: skip


@pytest.mark.parametrize(
    ("profile", "delivery", "line"),
    [
        (None, {"mode": "stack", "max_prs": 5, "bot": None}, "stack, at most 5 PRs"),
        (SINGLE, {"mode": "single", "reason": "one small CI machine", "bot": "kody"}, "single PR"),
    ],
)  # fmt: skip
def test_status_shows_the_mode(tmp_path, profile, delivery, line):
    repo = Repo(tmp_path, profile)
    done = repo.slices("status", repo.loop, "--json")
    assert done.returncode == 0, done.stderr
    data = json.loads(done.stdout)
    assert data["delivery"] == delivery
    assert validate(data, load_schema("status")) == []
    text = repo.slices("status", repo.loop)
    assert f"delivery: {line}" in text.stdout, text.stdout
    page = tmp_path / "status.html"
    assert repo.slices("status", repo.loop, "--html", page).returncode == 0
    assert line in page.read_text()


def test_status_of_a_pr_reference_has_no_delivery(fake):
    fake.pr(1)
    data = fake.status("o/r#1")
    assert data["delivery"] is None
    assert validate(data, load_schema("status")) == []


@pytest.mark.parametrize(
    ("name", "words"),
    [
        ("anyformat", ["stack", "at most 5 PRs", "greptile"]),
        ("woolwatch", ["single", "one small CI machine", "kody"]),
    ],
)
def test_the_profiles_of_this_repository(tmp_path, name, words):
    loop = make_loop(tmp_path / name / "loops" / "epic")
    (loop / "plan.md").write_text(PLAN)
    env = {k: v for k, v in os.environ.items() if k != "SLICES_PROFILES"}
    done = subprocess.run(
        [str(SLICES), "brief", str(loop), "S1", "--role", "coder", "--round", "1", "--worktree", "/w"],
        capture_output=True, text=True, env=env,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    rule = done.stdout.split("## Delivery\n\n")[1].split("\n\n")[0]
    for word in [*words, f"profiles/{name}/profile.toml"]:
        assert word in rule, (word, rule)
