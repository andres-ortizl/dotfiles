"""Events as CloudEvents 1.0 JSON; `by`, `agent` and `round` are our extension attributes."""

import json
from collections.abc import Mapping
from dataclasses import fields
from functools import cache
from typing import Any, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
)

from atelier.domain.errors import AtelierError
from atelier.domain.events import EVENT_TYPES, Actor, Event, EventData

PREFIX = "dev.atelier."


class StoredEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    specversion: Literal["1.0"] = "1.0"
    id: str = Field(pattern=r"^[CL][1-9][0-9]*$")
    type: str = Field(pattern=rf"^{PREFIX}")
    source: str
    subject: str | None = None
    time: AwareDatetime
    by: Actor
    agent: str | None = None
    round: int | None = None
    data: dict[str, Any]


@cache
def adapter(shape: type[EventData]) -> TypeAdapter:
    return TypeAdapter(shape)


def data_class(event_type: str) -> type[EventData]:
    if event_type not in EVENT_TYPES:
        known = ", ".join(EVENT_TYPES)
        raise AtelierError(f"unknown event type '{event_type}'; the types are {known}")
    return EVENT_TYPES[event_type]


def parse_data(event_type: str, values: Mapping[str, Any]) -> EventData:
    shape = data_class(event_type)
    names = [field.name for field in fields(shape)]
    if unknown := [name for name in values if name not in names]:
        raise AtelierError(
            f"{event_type} has no field {', '.join(unknown)}; it takes {', '.join(names)}"
        )
    try:
        return adapter(shape).validate_python(values)
    except ValidationError as error:
        raise AtelierError(f"{event_type} refused: {problems(error)}") from None


def encode(event: Event, source: str) -> str:
    stored = StoredEvent(
        id=event.id,
        type=PREFIX + event.type,
        source=source,
        subject=event.slice,
        time=event.time,
        by=event.by,
        agent=event.agent,
        round=event.round,
        data=adapter(type(event.data)).dump_python(event.data, exclude_none=True),
    )
    values = stored.model_dump(mode="json", exclude_none=True)
    return json.dumps(values, ensure_ascii=False)


def decode(line: bytes) -> Event:
    try:
        stored = StoredEvent.model_validate_json(line)
    except ValidationError as error:
        raise AtelierError(problems(error)) from None
    data = parse_data(stored.type.removeprefix(PREFIX), stored.data)
    if not stored.id.startswith(data.id_prefix):
        raise AtelierError(f"{stored.id} is not an id for {data.type}")
    return Event(
        stored.id,
        stored.time,
        stored.by,
        stored.subject,
        data,
        stored.agent,
        stored.round,
    )


def problems(error: ValidationError) -> str:
    return "; ".join(
        ": ".join(filter(None, (".".join(map(str, item["loc"])), item["msg"])))
        for item in error.errors()
    )
