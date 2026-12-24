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
        (None, ["stack", "at most 10 PRs", "no "]),
        (STACK, ["stack", "at most 2 PRs", "greptile"]),
        ('[delivery]\nmode = "stack"\n', ["stack", "at most 10 PRs"]),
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
        ('artifacts = "other"\n', "artifacts"),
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


def test_without_a_file_the_eleventh_pr_is_refused(tmp_path):
    repo = Repo(tmp_path)
    ten = " ".join(url(n) for n in range(1, 11))
    assert repo.pr("S1", ten).returncode == 0
    done = repo.pr("S2", url(11))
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
        (None, {"mode": "stack", "max_prs": 10, "bot": None}, "stack, at most 10 PRs"),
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


def merged_table(count):
    rows = [f"| S{n}-slice | merged | {url(n)} | |" for n in range(1, count + 1)]
    free = [f"| S{n}-slice | review | | |" for n in range(count + 1, count + 8)]
    return TABLE.split("| S1-first-thing")[0] + "\n".join(rows + free) + "\n"


def test_merged_prs_leave_room_for_the_next_stack(tmp_path):
    repo = Repo(tmp_path, STACK)
    (repo.loop / "loop.md").write_text(merged_table(5))
    assert repo.pr("S6", url(6)).returncode == 0
    assert repo.pr("S7", url(7)).returncode == 0
    done = repo.pr("S8", url(8))
    assert done.returncode == 1 and "3 unmerged PRs" in done.stderr, done.stderr
    assert repo.pr("S7", url(9)).returncode == 0
    assert repo.pr("S1", url(1)).returncode == 0


def test_a_stack_over_its_limit_can_replace_a_pr(tmp_path):
    repo = Repo(tmp_path, STACK)
    table = TABLE
    for number in (1, 2, 3):
        table = table.replace("| | |", f"| {url(number)} | |", 1)
    (repo.loop / "loop.md").write_text(table)
    done = repo.pr("S3", url(4))
    assert done.returncode == 0, done.stderr


def test_a_single_loop_counts_its_merged_pr(tmp_path):
    repo = Repo(tmp_path, SINGLE)
    (repo.loop / "loop.md").write_text(merged_table(1))
    assert repo.pr("S2", url(2)).returncode == 1
    assert repo.pr("S2", url(1)).returncode == 0


@pytest.mark.parametrize("value", ["#3", "o/r#2", "PR #12 stacked"])
def test_a_pr_number_without_its_url_is_refused(tmp_path, value):
    repo = Repo(tmp_path, SINGLE)
    done = repo.pr("S1", value)
    assert done.returncode == 1, done.stdout
    assert "https://github.com/<owner>/<repo>/pull/<n>" in done.stderr, done.stderr
    assert (repo.loop / "loop.md").read_text() == TABLE


def test_a_pr_url_may_carry_numbers_of_other_prs(tmp_path):
    repo = Repo(tmp_path, SINGLE)
    assert repo.pr("S1", f"[#1]({url(1)}) stacked on #7").returncode == 0


def test_the_letter_case_of_owner_and_repository_does_not_make_a_new_pr(tmp_path):
    repo = Repo(tmp_path, SINGLE)
    assert repo.pr("S1", url(1)).returncode == 0
    done = repo.pr("S2", "https://github.com/O/R/pull/1")
    assert done.returncode == 0, done.stderr


def test_status_lists_a_pr_written_in_two_cases_once(fake, tmp_path):
    loop = make_loop(tmp_path / "epic")
    table = TABLE.replace("| | |", f"| {url(1)} | |", 1)
    table = table.replace("| | |", "| https://github.com/O/R/pull/1 | |", 1)
    (loop / "loop.md").write_text(table)
    fake.pr(1)
    data = fake.status(str(loop))
    assert [(p["pr"], p["slice"]) for p in data["prs"]] == [(1, "S1-first-thing")]


def claim(repo, folder, name):
    other = repo.profile.parent.parent / folder
    other.mkdir(exist_ok=True)
    (other / "profile.toml").write_text(f'artifacts = ["{name}"]\n{SINGLE}')
    return other / "profile.toml"


def test_a_profile_claims_the_artifacts_folders_it_lists(tmp_path):
    repo = Repo(tmp_path)
    repo.profile.parent.rmdir()
    path = claim(repo, "other-name", "myrepo")
    done = repo.brief()
    assert done.returncode == 0, done.stderr
    assert "single PR" in done.stdout and str(path) in done.stdout


@pytest.mark.parametrize("own", [True, False])
def test_two_profiles_that_claim_one_name_are_refused(tmp_path, own):
    repo = Repo(tmp_path, STACK if own else None)
    if not own:
        repo.profile.parent.rmdir()
        claim(repo, "first", "myrepo")
    claim(repo, "second", "myrepo")
    done = repo.brief()
    assert done.returncode == 2, done.stdout
    for name in ("myrepo" if own else "first", "second"):
        assert str(repo.profile.parent.parent / name) in done.stderr, done.stderr


def slices_here(*args):
    env = {k: v for k, v in os.environ.items() if k != "SLICES_PROFILES"}
    return subprocess.run(
        [str(SLICES), *map(str, args)], capture_output=True, text=True, env=env
    )


@pytest.mark.parametrize(
    ("folder", "name", "words"),
    [
        ("anyformat-backend", "anyformat", ["stack", "at most 10 PRs", "greptile"]),
        ("woolwatch", "woolwatch", ["single", "one small CI machine", "kody"]),
    ],
)
def test_the_profiles_of_this_repository(tmp_path, folder, name, words):
    loop = make_loop(tmp_path / folder / "loops" / "epic")
    (loop / "plan.md").write_text(PLAN)
    done = slices_here(
        "brief", loop, "S1", "--role", "coder", "--round", 1, "--worktree", "/w"
    )
    assert done.returncode == 0, done.stderr
    rule = done.stdout.split("## Delivery\n\n")[1].split("\n\n")[0]
    for word in [*words, f"profiles/{name}/profile.toml"]:
        assert word in rule, (word, rule)


def test_anyformat_loops_get_the_immutable_paths_of_their_profile(tmp_path):
    loop = make_loop(tmp_path / "anyformat-backend" / "loops" / "epic")
    (loop / "plan.md").write_text(
        "### S1-first-thing: a\n- **Acceptance:**\n  - AC1: `rg old .` -> no matches\n"
    )
    done = slices_here("rehearse", loop, "S1")
    assert done.returncode == 1 and "docs/adr" in done.stderr, done.stderr


def test_a_pr_linked_in_two_rows_shows_on_both(fake, tmp_path):
    loop = make_loop(tmp_path / "epic")
    table = TABLE.replace("| | |", f"| {url(1)} | |", 2)
    (loop / "loop.md").write_text(table)
    fake.pr(1)
    data = fake.status(str(loop))
    assert [s["prs"] for s in data["slices"]] == [[url(1)], [url(1)], []]
    printed = fake.run("status", str(loop)).stdout.split("\n")
    for name in ("S1-first-thing", "S2-second-thing"):
        line = next(x for x in printed if x.startswith(f"| {name} |"))
        assert f"| {url(1)} | yes |" in line, line


def broken(repo, folder="elsewhere"):
    path = repo.profile.parent.parent / folder / "profile.toml"
    path.parent.mkdir(exist_ok=True)
    path.write_text("artifacts = 3\n")
    return path


@pytest.mark.parametrize("claimed_by", ["its folder", "another profile"])
def test_a_broken_profile_leaves_the_loops_others_claim(tmp_path, claimed_by):
    repo = Repo(tmp_path, SINGLE if claimed_by == "its folder" else None)
    if claimed_by == "another profile":
        repo.profile.parent.rmdir()
        claim(repo, "other-name", "myrepo")
    broken(repo)
    done = repo.pr("S1", url(1))
    assert done.returncode == 0, done.stderr
    assert "single PR" in repo.brief().stdout


def test_a_broken_profile_stops_a_loop_no_profile_claims(tmp_path):
    repo = Repo(tmp_path)
    repo.profile.parent.rmdir()
    path = broken(repo)
    done = repo.brief()
    assert done.returncode == 2 and str(path) in done.stderr, done.stderr
