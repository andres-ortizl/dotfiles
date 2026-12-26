"""The reports of the agents as JSON."""

from functools import cache

from pydantic import TypeAdapter, ValidationError

from atelier.domain.errors import AtelierError
from atelier.domain.report import CoderReport, Report, ReviewerReport
from atelier.infrastructure.event_format import problems


@cache
def adapter[T: Report](shape: type[T]) -> TypeAdapter[T]:
    return TypeAdapter(shape)


def parse_report[T: Report](shape: type[T], text: str) -> T:
    try:
        return adapter(shape).validate_json(text)
    except ValidationError as error:
        role = "coder" if shape is CoderReport else "reviewer"
        raise AtelierError(f"the {role}'s report: {problems(error)}") from None


def format_report(report: Report) -> str:
    shape = CoderReport if isinstance(report, CoderReport) else ReviewerReport
    return adapter(shape).dump_json(report, indent=2).decode() + "\n"
