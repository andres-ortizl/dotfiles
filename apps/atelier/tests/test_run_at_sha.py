"""Real git, a real virtual environment and a real pytest: the command is only about them."""

import pytest
from project import git, write

from atelier.domain.errors import AtelierError
from atelier.infrastructure.git import GitRepository
from atelier.infrastructure.python_environment import UvEnvironment


def test_the_tests_fail_at_the_parent_and_pass_at_the_head(project, capfd, monkeypatch):
    # The worktree's own code on PYTHONPATH must not hide the failure.
    monkeypatch.setenv("PYTHONPATH", str(project.root / "ns/src"))
    code, lines = project.run_at(project.parent)
    assert code == 1 and "3 failed" in capfd.readouterr().out
    other = project.root / ".claude/worktrees" / f"run-at-sha-{project.parent[:10]}"
    assert sorted(lines) == sorted(
        f"{project.root / s} -> {other / s}" for s in ("pkg/src", "ns/src", "flat")
    )
    code, _ = project.run_at(project.head)
    assert code == 0 and "3 passed" in capfd.readouterr().out
    assert project.leftovers() == []


def test_a_package_that_the_commit_does_not_have_is_left_out(project):
    tree = git(project.root, "mktree")
    bare = git(project.root, "commit-tree", tree, "-m", "bare")
    _, lines = project.run_at(bare, "--version")
    assert len(lines) == 3 and all("missing at that commit" in line for line in lines)


def test_an_unknown_commit_is_refused(project):
    with pytest.raises(AtelierError, match="rev-parse"):
        project.run_at("nosuchcommit")
    assert project.leftovers() == []


def test_a_failing_checkout_hook_leaves_no_worktree(project):
    hook = project.root / ".git/hooks/post-checkout"
    write(hook, "#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    try:
        with pytest.raises(AtelierError, match="worktree add"):
            project.run_at(project.parent)
    finally:
        hook.unlink()
    assert project.leftovers() == []


def test_a_folder_without_an_environment_is_refused(tmp_path):
    with pytest.raises(AtelierError, match="run `uv sync`"):
        UvEnvironment().run_pytest(tmp_path, tmp_path, [], print)


def test_a_folder_that_another_run_holds_is_left_alone(project):
    repository = GitRepository()
    with repository.detached_worktree(project.root, project.head) as held:
        with pytest.raises(AtelierError, match="another run may be using it"):
            project.run_at(project.head)
        assert (held / "tests").is_dir()
    assert project.leftovers() == []


def test_a_commit_that_git_cannot_check_out_leaves_no_folder(project):
    with (
        pytest.raises(AtelierError, match="worktree add"),
        GitRepository().detached_worktree(project.root, "0" * 40),
    ):
        pass
    assert project.leftovers() == []


def test_a_folder_that_cannot_be_removed_keeps_the_result(project, capsys):
    with GitRepository().detached_worktree(project.root, project.head) as other:
        git(project.root, "worktree", "lock", str(other))
    assert f"could not remove {other}" in capsys.readouterr().err
    git(project.root, "worktree", "unlock", str(other))
    git(project.root, "worktree", "remove", "--force", str(other))


def test_a_project_in_a_subfolder_maps_to_the_same_subfolder(project):
    folder = project.root / "pkg"
    with GitRepository().detached_worktree(folder, project.head) as other:
        assert (other / "src/mypkg").is_dir()
