from collections.abc import Sequence

SHOWN = 5


class AtelierError(Exception):
    """A failure the user can act on; its message says what."""


class Problems(AtelierError):
    """Several things to fix, one per line."""

    def __init__(self, title: str, problems: Sequence[str]) -> None:
        super().__init__("\n- ".join([f"{title}:", *problems]))


def listed(names: Sequence[str]) -> str:
    more = f" and {len(names) - SHOWN} more" if len(names) > SHOWN else ""
    return ", ".join(names[:SHOWN]) + more
