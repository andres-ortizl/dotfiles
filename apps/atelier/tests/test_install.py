from pathlib import Path

import pytest

from atelier.domain.errors import AtelierError
from atelier.infrastructure.harnesses import HARNESSES
from atelier.infrastructure.role_files import install_roles

OWN = Path(__file__).parents[3] / "config/agents"


@pytest.fixture
def agents(tmp_path) -> Path:
    folder = tmp_path / "dotfiles/config/agents"
    (folder / "roles").mkdir(parents=True)
    (folder / "roles/coder.md").write_text(
        "---\ndescription: Codes: well\n---\n\nCode.\n"
    )
    (folder / "roles/explorer.md").write_text(
        "---\ndescription: Looks\nread_only: true\n---\nLook.\n"
    )
    (folder / "models.toml").write_text(
        '[claude]\ncoder = "sonnet"\n[pi]\ncoder = "o/x:high"\n'
    )
    return folder


@pytest.fixture
def home(tmp_path) -> Path:
    for harness in HARNESSES.values():
        (tmp_path / "home" / harness.home).mkdir(parents=True)
    return tmp_path / "home"


def test_each_harness_gets_every_role_in_its_own_form(agents, home):
    install_roles(agents, home)
    claude = (home / ".claude/agents/coder.md").read_text()
    assert claude.startswith(
        '---\nname: coder\ndescription: "Codes: well"\nmodel: sonnet\n---\n\nCode.\n'
    )
    assert "model: o/x:high" in (home / ".pi/agent/agents/coder.md").read_text()
    opencode = (home / ".config/opencode/agents/explorer.md").read_text()
    assert (
        "mode: all" in opencode
        and "effect: deny" in opencode
        and "model" not in opencode
    )


def test_a_harness_that_is_not_here_gets_nothing(agents, tmp_path):
    (tmp_path / "home/.claude").mkdir(parents=True)
    written = install_roles(agents, tmp_path / "home")
    assert {path.parent.parent.name for path in written} == {".claude"}


def test_it_writes_again_over_its_own_files_and_the_old_links(agents, home):
    old = agents.parent / "claude/agents/coder.md"
    link = home / ".claude/agents/coder.md"
    link.parent.mkdir()
    link.symlink_to(old)
    install_roles(agents, home)
    (agents / "roles/coder.md").write_text("---\ndescription: New\n---\nNew.\n")
    install_roles(agents, home)
    assert not link.is_symlink() and "New." in link.read_text()


def test_a_file_of_somebody_else_stops_it_before_any_change(agents, home):
    theirs = home / ".pi/agent/agents/coder.md"
    theirs.parent.mkdir()
    theirs.write_text("mine")
    with pytest.raises(AtelierError, match="is not from atelier"):
        install_roles(agents, home)
    assert theirs.read_text() == "mine" and not (home / ".claude/agents").exists()


def test_a_folder_that_is_a_link_is_left_alone(agents, home, tmp_path):
    (tmp_path / "repo").mkdir()
    (home / ".pi/agent/agents").symlink_to(tmp_path / "repo")
    with pytest.raises(AtelierError, match="is a link"):
        install_roles(agents, home)


@pytest.mark.parametrize(
    ("file", "text", "message"),
    [
        ("roles/coder.md", "no header", "needs a header"),
        ("roles/coder.md", "---\ndescription: a\nmodel: b\n---\n", "needs a header"),
        ("models.toml", "[cursor]", "names cursor"),
        ("models.toml", "[", "is not TOML"),
    ],
)
def test_a_source_with_a_mistake_is_refused(agents, home, file, text, message):
    (agents / file).write_text(text)
    with pytest.raises(AtelierError, match=message):
        install_roles(agents, home)


def test_the_roles_of_this_repository_are_right(home):
    names = {path.stem for path in install_roles(OWN, home)}
    assert names == {"coder", "designer", "explorer", "reviewer"}
