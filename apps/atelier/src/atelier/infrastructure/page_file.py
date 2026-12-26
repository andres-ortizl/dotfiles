"""The data of a page: a JSON list of AG-UI events, https://docs.ag-ui.com/spec/1.0/events/activity.md"""

import json
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError

from atelier.domain.errors import AtelierError
from atelier.domain.page import (
    Closing,
    Comparison,
    Component,
    Decision,
    History,
    Measures,
    Option,
    States,
    Trend,
)
from atelier.infrastructure.event_format import problems

SHAPES: dict[str, type[Component]] = {
    "atelier.decision": Decision,
    "atelier.comparison": Comparison,
    "atelier.measures": Measures,
    "atelier.states": States,
    "atelier.trend": Trend,
    "atelier.history": History,
    "atelier.closing": Closing,
}


class Activity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["ACTIVITY_SNAPSHOT"]
    messageId: str
    activityType: str
    content: dict[str, Any]


@cache
def adapter(shape: Any) -> TypeAdapter:
    return TypeAdapter(shape)


def read_page(path: Path) -> list[Component]:
    try:
        activities = adapter(list[Activity]).validate_json(path.read_bytes())
    except OSError as error:
        raise AtelierError(f"cannot read {path}: {error.strerror}") from None
    except ValidationError as error:
        raise AtelierError(f"{path}: {problems(error)}") from None
    if not activities:
        raise AtelierError(f"{path} has no components")
    return [component(activity, path.resolve().parent) for activity in activities]


def component(activity: Activity, folder: Path) -> Component:
    kind = activity.activityType
    if kind not in SHAPES:
        raise AtelierError(f"unknown component '{kind}'; use {', '.join(SHAPES)}")
    try:
        shape = SHAPES[kind]
        if shape is Measures:
            # Strict, or true and "12" would be read as numbers. Only JSON keeps lists valid then.
            text = json.dumps(activity.content)
            found = adapter(shape).validate_json(text, strict=True)
        else:
            found = adapter(shape).validate_python(activity.content)
        if isinstance(found, Decision):
            options = tuple(with_image(option, folder) for option in found.options)
            return replace(found, options=options)
    except ValidationError as error:
        raise AtelierError(f"{activity.messageId}: {problems(error)}") from None
    except AtelierError as error:
        raise AtelierError(f"{activity.messageId}: {error}") from None
    return found


def with_image(option: Option, folder: Path) -> Option:
    """A path is from the folder of the data; the page has the whole one, so that it can be anywhere."""
    if not option.image:
        return option
    image = folder / option.image
    if not image.is_file():
        raise AtelierError(f"no image at {image}")
    return replace(option, image=str(image))
