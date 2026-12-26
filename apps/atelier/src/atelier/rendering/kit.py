"""The pages that a person sees. The look is all in `kit.css`; here is only its HTML."""

from collections.abc import Iterable
from html import escape
from importlib.resources import files

# The small mark of `apps/atelier/logo`, which signs every component.
MARK = (
    '<svg viewBox="0 0 64 64" aria-hidden="true">'
    '<g fill="none" stroke="currentColor" stroke-width="4" stroke-linecap="butt" stroke-linejoin="miter"><path d="M6 60V30A24 24 0 0 1 30 6H60"/><path d="M18 60V30A12 12 0 0 1 30 18H60"/><path d="M30 60V30H60"/></g></svg>'
)
STATE_NAMES = {"pr": "PR open"}


def document(title: str, sections: Iterable[str], language: str = "en") -> str:
    """One file without anything from outside, to open, to send or to show in a thread."""
    style = files("atelier.rendering").joinpath("kit.css").read_text("utf-8")
    return (
        f'<!doctype html>\n<html lang="{language}">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        '<meta name="color-scheme" content="light dark">\n'
        f"<title>{escape(title)}</title>\n<style>\n{style}</style>\n</head>\n"
        f'<body class="at-page">\n{"\n".join(sections)}\n</body>\n</html>\n'
    )


def section(title: str, *body: str) -> str:
    return f'<section class="at-kit">\n<h2>{MARK}{escape(title)}</h2>\n{"\n".join(body)}\n</section>'


def paragraph(text: str, label: str = "") -> str:
    strong = f"<strong>{escape(label)}</strong> " if label else ""
    return f"<p>{strong}{escape(text)}</p>"


def empty(text: str) -> str:
    return f'<p class="at-empty">{escape(text)}</p>'


def table(kind: str, columns: Iterable[str], rows: Iterable[str]) -> str:
    head = "".join(f'<th scope="col">{escape(column)}</th>' for column in columns)
    return (
        f'<table class="{kind}"><thead><tr>{head}</tr></thead>\n'
        f"<tbody>\n{'\n'.join(rows)}\n</tbody></table>"
    )


def named(label: str, html: str) -> str:
    """The label shows on a phone, where the table has no header, and a screen reader says it."""
    return f'<span class="at-sr">{escape(label)} </span>{html}'


def state_mark(state: str) -> str:
    name = STATE_NAMES.get(state, state.capitalize())
    return f'<span class="at-state at-{name.lower().replace(" ", "-")}">{name}</span>'
