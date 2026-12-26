"""The components that an agent fills with data."""

from collections.abc import Iterable
from datetime import datetime
from html import escape
from importlib.resources import files

from atelier.domain.page import (
    Closing,
    Comparison,
    Component,
    Decision,
    History,
    Item,
    Option,
    Trend,
    in_order,
    number,
)
from atelier.rendering.kit import document, empty, paragraph, section, table

EXAMPLES = files("atelier.rendering").joinpath("examples.json")
WORDS = {
    "en": {
        "decision": "Decision",
        "recommend": "Recommend",
        "no reply": "No reply:",
        "last": "last",
        "to": "to",
        "time": "Time",
        "values": "Read all values",
        "nothing": "No events recorded.",
        "closing": "Closing note",
        "changed": "Changed",
        "checked": "Checked",
        "not checked": "Not checked",
    },
    "es": {
        "decision": "Decisión",
        "recommend": "Recomiendo",
        "no reply": "Sin respuesta:",
        "last": "último",
        "to": "a",
        "time": "Hora",
        "values": "Leer todos los valores",
        "nothing": "No hay nada registrado.",
        "closing": "Cierre",
        "changed": "Cambiado",
        "checked": "Comprobado",
        "not checked": "Sin probar",
    },
}


def page(title: str, components: list[Component], language: str) -> str:
    words = WORDS[language]
    sections = [component_html(one, words) for one in in_order(components)]
    return document(title, sections, language)


def component_html(component: Component, words: dict[str, str]) -> str:
    match component:
        case Decision():
            return decision_html(component, words)
        case Comparison():
            return comparison_html(component)
        case Trend():
            return trend_html(component, words)
        case History():
            return history_html(component, words)
        case Closing():
            return closing_html(component, words)


def decision_html(decision: Decision, words: dict[str, str]) -> str:
    options = (
        option_html(letter, option, letter == decision.recommend)
        for letter, option in zip(decision.letters, decision.options, strict=True)
    )
    return section(
        words["decision"],
        f"<h3>{escape(decision.question)}</h3>",
        paragraph(decision.problem),
        paragraph(decision.why, f"{words['recommend']} {decision.recommend}."),
        f'<ol class="at-options {decision.form}" role="list">\n{"\n".join(options)}\n</ol>',
        paragraph(decision.no_reply, words["no reply"]),
    )


def option_html(letter: str, option: Option, is_picked: bool) -> str:
    body = f"<strong>{escape(option.title)}</strong>\n{paragraph(option.cost)}"
    if option.image:
        image = f'<img src="{escape(option.image)}" alt="{escape(option.alt or "")}">'
        body = f"<div>{body}\n{image}</div>"
    picked = ' class="at-pick"' if is_picked else ""
    return f'<li{picked}><span class="at-letter">{letter}</span>\n{body}</li>'


def comparison_html(comparison: Comparison) -> str:
    items = "\n".join(bar_html(item, comparison.series) for item in comparison.items)
    # Every row is its own grid: one width for all of them keeps the bars on one scale.
    longest = max(
        len(number(value)) for one in comparison.items for value in one.values
    )
    return section(
        comparison.title,
        f"<figure><figcaption>{escape(comparison.caption)}</figcaption>",
        key_html(comparison.series),
        f'<ol role="list" class="at-bars {comparison.form}" style="--at-max:{comparison.largest};--at-digits:{longest}">',
        f"{items}\n</ol></figure>",
    )


def bar_html(item: Item, series: Iterable[str]) -> str:
    bars = "".join(
        f'<i style="--at-value:{value}"></i>' if value else '<i class="at-zero"></i>'
        for value in item.values
    )
    data = "".join(
        f'<data value="{value}"><span class="at-sr">{escape(name)}: </span>{number(value)}</data>'
        for name, value in zip(series, item.values, strict=True)
    )
    return (
        f'<li><span>{escape(item.name)}</span><span class="at-plot" aria-hidden="true">'
        f"{bars}</span>{data}</li>"
    )


def key_html(names: Iterable[str], kind: str = "") -> str:
    spans = "".join(f"<span>{escape(name)}</span>" for name in names)
    return f'<div class="at-key {kind}">{spans}</div>'


def trend_html(trend: Trend, words: dict[str, str]) -> str:
    low, high = trend.range
    first, last = trend.points[0], trend.points[-1]
    width = 100 * (len(trend.points) - 1)
    has_seconds = any(point.at.second for point in trend.points)

    def when(time: datetime) -> str:
        if trend.is_one_day:
            return f"{time:%H:%M:%S}" if has_seconds else f"{time:%H:%M}"
        return f"{time:%Y-%m-%d}" if is_midnight(time) else f"{time:%Y-%m-%d %H:%M}"

    def line(index: int) -> str:
        spots = (
            f"{width * ((point.at - first.at) / (last.at - first.at)):.2f},"
            f"{100 - 100 * (point.values[index] - low) / (high - low):.2f}"
            for point in trend.points
        )
        return f'<polyline points="{" ".join(spots)}"/>'

    names = [
        f"{name} \N{MIDDLE DOT} {words['last']} {number(value)} {trend.unit}"
        for name, value in zip(trend.series, last.values, strict=True)
    ]
    rows = (
        "<tr>"
        + "".join(f"<td>{text}</td>" for text in (when(p.at), *map(number, p.values)))
        + "</tr>"
        for p in trend.points
    )
    columns = [words["time"], *(f"{name} ({trend.unit})" for name in trend.series)]
    scale = f"{number(low)} {words['to']} {number(high)} {trend.unit}"
    return section(
        trend.title,
        f"<figure><figcaption>{escape(trend.caption)}</figcaption>",
        key_html(names, "at-lines"),
        f'<svg class="at-trend" viewBox="0 -4 {width} 108" preserveAspectRatio="none" aria-hidden="true">',
        "".join(map(line, range(len(trend.series)))) + "</svg>",
        f'<div class="at-scale"><span>{when(first.at)}</span><span>{escape(scale)}</span>'
        f"<span>{when(last.at)}</span></div>",
        f"<details><summary>{words['values']}</summary>",
        f"{table('at-values', columns, rows)}</details></figure>",
    )


def is_midnight(time: datetime) -> bool:
    return (time.hour, time.minute) == (0, 0)


def history_html(history: History, words: dict[str, str]) -> str:
    if not history.moments:
        return section(history.title, empty(words["nothing"]))
    rows = []
    for moment in history.moments:
        verdict = (
            f' <code class="at-verdict">{escape(moment.verdict)}</code>'
            if moment.verdict
            else ""
        )
        rows.append(
            f"<li><time>{escape(moment.at)}</time><strong>{escape(moment.what)}{verdict}</strong>"
            f"{paragraph(moment.text)}</li>"
        )
    return section(
        history.title, f'<ol class="at-log" role="list">\n{"\n".join(rows)}\n</ol>'
    )


def closing_html(closing: Closing, words: dict[str, str]) -> str:
    rows = (
        f"<div><dt>{words[name]}</dt><dd>{escape(text)}</dd></div>"
        for name, text in (
            ("changed", closing.changed),
            ("checked", closing.checked),
            ("not checked", closing.not_checked),
        )
    )
    return section(words["closing"], f'<dl class="at-close">\n{"\n".join(rows)}\n</dl>')
