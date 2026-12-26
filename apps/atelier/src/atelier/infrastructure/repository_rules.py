import os
import tomllib
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from atelier.domain.delivery import RepositoryRules
from atelier.domain.errors import AtelierError
from atelier.infrastructure.event_format import problems


def rules_folder() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "atelier"


def load_rules(folder: Path, repository: str) -> RepositoryRules:
    """`<folder>/<repository>.toml`, or the defaults when it is not there."""
    path = folder / f"{repository}.toml"
    try:
        values = tomllib.loads(path.read_text(encoding="utf-8"))
        return TypeAdapter(RepositoryRules).validate_python(values)
    except FileNotFoundError:
        return RepositoryRules()
    except tomllib.TOMLDecodeError as error:
        raise AtelierError(f"{path} is not TOML: {error}") from None
    except ValidationError as error:
        raise AtelierError(f"{path}: {problems(error)}") from None
    except AtelierError as error:
        raise AtelierError(f"{path}: {error}") from None
