"""How the work of a repository reaches its main branch."""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import ClassVar

from atelier.domain.agents import Agents
from atelier.domain.errors import AtelierError
from atelier.domain.events import Text


class Mode(StrEnum):
    STACK = "stack"
    SINGLE = "single"


@dataclass(frozen=True)
class Delivery(Text):
    """`stack`: one PR per slice, at most `max_prs` open. `single`: one PR for the whole loop."""

    __pydantic_config__: ClassVar = {"extra": "forbid"}

    mode: Mode = Mode.STACK
    max_prs: int = 10
    reason: str | None = None
    bot: str | None = None

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.mode is Mode.SINGLE and not self.reason:
            raise AtelierError("the mode `single` needs a reason")
        if self.max_prs < 1:
            raise AtelierError("max_prs must be 1 or more")

    def __str__(self) -> str:
        how = (
            f"one PR for the whole loop, because of {self.reason}"
            if self.mode is Mode.SINGLE
            else f"one PR per slice, at most {self.max_prs} open"
        )
        return how + (f"; {self.bot} reviews" if self.bot else "")


@dataclass(frozen=True)
class RepositoryRules:
    """`immutable_paths` keep old text on purpose, such as decision records.

    `agents` are the ones of every loop here whose plan does not name others.
    """

    __pydantic_config__: ClassVar = {"extra": "forbid"}

    delivery: Delivery = Delivery()
    immutable_paths: tuple[str, ...] = ()
    agents: Agents = field(default_factory=dict)
