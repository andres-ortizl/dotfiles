import os
import tomllib
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from slices.domain.delivery import RepositoryRules
from slices.domain.errors import SlicesError
from slices.infrastructure.event_format import problems


def rules_folder() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "slices"


def load_rules(folder: Path, repository: str) -> RepositoryRules:
    """`<folder>/<repository>.toml`, or the defaults when it is not there."""
    path = folder / f"{repository}.toml"
    try:
        values = tomllib.loads(path.read_text(encoding="utf-8"))
        return TypeAdapter(RepositoryRules).validate_python(values)
    except FileNotFoundError:
        return RepositoryRules()
    except tomllib.TOMLDecodeError as error:
        raise SlicesError(f"{path} is not TOML: {error}") from None
    except ValidationError as error:
        raise SlicesError(f"{path}: {problems(error)}") from None
    except SlicesError as error:
        raise SlicesError(f"{path}: {error}") from None
