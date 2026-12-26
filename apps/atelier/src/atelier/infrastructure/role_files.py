"""Write the roles where each harness looks for them."""

import tomllib
from collections.abc import Mapping
from pathlib import Path

from atelier.domain.errors import AtelierError
from atelier.domain.role import parse_role
from atelier.infrastructure.harnesses import HARNESSES

MARK = "<!-- Written by `atelier install` from {source}. Change that file, not this one. -->"


def install_roles(agents: Path, home: Path) -> list[Path]:
    """Every role in every harness that is here. A file that somebody else wrote stops it all."""
    models = read_models(agents / "models.toml")
    roles = [
        parse_role(path.stem, path.read_text(encoding="utf-8"))
        for path in sorted((agents / "roles").glob("*.md"))
    ]
    if unknown := models.keys() - HARNESSES.keys():
        raise AtelierError(
            f"models.toml names {', '.join(unknown)}, which we do not know"
        )
    files = {}
    for name, harness in HARNESSES.items():
        if not (home / harness.home).is_dir():
            continue
        folder = home / harness.roles
        if folder.is_symlink():
            raise AtelierError(
                f"{folder} is a link; remove it, so the roles stay out of its target"
            )
        for role in roles:
            path = folder / f"{role.name}.md"
            mark = MARK.format(source=agents / "roles" / path.name)
            check_owner(path, agents)
            text = harness.role_file(role, models.get(name, {}).get(role.name))
            files[path] = f"{text}\n{mark}\n"
    for path, text in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        path.write_text(text, encoding="utf-8")
    return list(files)


def check_owner(path: Path, agents: Path) -> None:
    """Ours are the ones with the mark, and the links into this repository from before it."""
    if path.is_symlink():
        ours = path.readlink().is_relative_to(agents.parent)
    else:
        ours = not path.exists() or MARK[:25] in path.read_text(encoding="utf-8")
    if not ours:
        raise AtelierError(f"{path} is not from atelier; move it away first")


def read_models(path: Path) -> Mapping[str, Mapping[str, str]]:
    """The model of each role in each harness."""
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise AtelierError(f"{path} is not TOML: {error}") from None
