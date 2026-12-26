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
    Goal,
    History,
    Item,
    Measure,
    Measures,
    Net,
    Observed,
    Option,
    States,
    TotalForm,
    Trend,
    in_order,
    number,
)
from atelier.rendering.kit import document, empty, named, paragraph, section, table

EXAMPLES = files("atelier.rendering").joinpath("examples.json")
ARROWS = {Goal.HIGHER: "\N{UPWARDS ARROW}", Goal.LOWER: "\N{DOWNWARDS ARROW}"}
# A longer list of repeats shows its ends and not every reading.
REPEATS = 6
# The first three parts of a total, in the order of the data; more parts have no chart.
PATTERNS = ("at-solid", "at-hatch", "at-open")
SHARE_DIGITS = 6
# A long table of parts says its column names again.
HEADINGS_EVERY = 10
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
        "higher": "Higher is better",
        "lower": "Lower is better",
        "measure": "Measure",
        "change": "Change",
        "better": "Better",
        "worse": "Worse",
        "same": "Same",
        "tied": "Tied",
        "unranked": "Unranked",
        "missing": "Missing",
        "no data": "No data",
        "no repeats": "No repeats",
        "within spread": "Within spread",
        "beyond spread": "Beyond spread",
        "repeats": "Repeats",
        "readings": "readings",
        "all readings": "Reference and repeats",
        "point": "point",
        "points": "points",
        "min": "min",
        "max": "max",
        "spread": "spread",
        "net": "Net",
        "count better": "better",
        "count worse": "worse",
        "count same": "same",
        "count tied": "tied",
        "count unranked": "unranked",
        "count missing": "missing",
        "with changes": "Changed",
        "with gaps": "Changed or incomplete",
        "steady": "Unchanged",
        "both": "Both",
        "part": "Part",
        "no share": "No share",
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
        "higher": "Cuanto más alto, mejor",
        "lower": "Cuanto más bajo, mejor",
        "measure": "Medida",
        "change": "Cambio",
        "better": "Mejor",
        "worse": "Peor",
        "same": "Igual",
        "tied": "Empate",
        "unranked": "Sin clasificar",
        "missing": "Falta",
        "no data": "Sin datos",
        "no repeats": "Sin repeticiones",
        "within spread": "Dentro de la variación",
        "beyond spread": "Supera la variación",
        "repeats": "Repeticiones",
        "readings": "lecturas",
        "all readings": "Referencia y repeticiones",
        "point": "punto",
        "points": "puntos",
        "min": "mínimo",
        "max": "máximo",
        "spread": "variación",
        "net": "Balance",
        "count better": "a mejor",
        "count worse": "a peor",
        "count same": "sin cambios",
        "count tied": "en empate",
        "count unranked": "sin clasificar",
        "count missing": "sin datos",
        "with changes": "Con cambios",
        "with gaps": "Con cambios o huecos",
        "steady": "Sin cambios",
        "both": "En las dos",
        "part": "Parte",
        "no share": "Sin porcentaje",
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
        case Comparison(total=None):
            return comparison_html(component)
        case Comparison():
            return total_html(component, words)
        case Measures():
            return measures_html(component, words)
        case States():
            return states_html(component, words)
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


def total_html(comparison: Comparison, words: dict[str, str]) -> str:
    form = comparison.total_form
    has_chart = form is not TotalForm.TABLE
    totals = comparison.totals
    columns = [words["part"], *comparison.series]
    rows = []
    for index, item in enumerate(comparison.items):
        if index and not index % HEADINGS_EVERY:
            rows.append(heading_row(columns))
        swatch = (
            f'<i class="{PATTERNS[index]}" aria-hidden="true"></i>' if has_chart else ""
        )
        cells = (
            share_cell(value, comparison.share(value, series))
            for series, value in enumerate(item.values)
        )
        rows.append(
            f'<tr><th scope="row">{swatch}{escape(item.name)}</th>{"".join(cells)}</tr>'
        )
    whole = "".join(
        share_cell(total, "100%" if total else words["no share"]) for total in totals
    )
    rows.append(
        f'<tr class="at-total"><th scope="row">{escape(comparison.total or "")}</th>{whole}</tr>'
    )
    amounts = [*totals, *(value for item in comparison.items for value in item.values)]
    # The narrowest column of amounts still holds a share, such as 100%.
    digits = max(SHARE_DIGITS, *(len(number(value)) for value in amounts))
    return section(
        comparison.title,
        f'<figure style="--at-digits:{digits}"><figcaption>{escape(comparison.caption)}</figcaption>',
        bands_html(comparison) if has_chart else "",
        table("at-parts", columns, rows) + "</figure>",
    )


def share_cell(value: float, share: str | None) -> str:
    written = f' <span class="at-share">{escape(share)}</span>' if share else ""
    return f"<td>{number(value)}{written}</td>"


def bands_html(comparison: Comparison) -> str:
    """One band for each total that is not zero, all on the scale of the largest."""
    bands = []
    for series, (name, total) in enumerate(
        zip(comparison.series, comparison.totals, strict=True)
    ):
        if not total:
            continue
        parts = "".join(
            f'<i class="{pattern}" style="--at-value:{item.values[series]}"></i>'
            for pattern, item in zip(PATTERNS, comparison.items, strict=False)
            if item.values[series]
        )
        bands.append(
            f'<div><span>{escape(name)}</span><span class="at-strip">{parts}</span></div>'
        )
    above = " at-above" if comparison.has_long_series else ""
    return (
        f'<div class="{comparison.total_form}{above}" aria-hidden="true" '
        f'style="--at-max:{max(comparison.totals)}">\n{"\n".join(bands)}\n</div>'
    )


def heading_row(columns: Iterable[str]) -> str:
    cells = "".join(f'<th scope="col">{escape(column)}</th>' for column in columns)
    return f'<tr class="at-head">{cells}</tr>'


def measures_html(measures: Measures, words: dict[str, str]) -> str:
    goals = "".join(f"<span>{ARROWS[goal]} {words[goal]}</span>" for goal in Goal)
    rows = []
    for item in measures.items:
        readings = "".join(
            f"<td>{named(name, escape(words['missing'] if value is None else item.reading(value)))}</td>"
            for name, value in zip(measures.series, item.values, strict=True)
        )
        rows.append(
            f'<tr><th scope="row">{escape(item.name)} <span>{ARROWS[item.better]}</span></th>'
            f'{readings}<td class="at-change">{change_html(item, words)}</td></tr>'
        )
        if item.repeats:
            rows.append(
                f'<tr class="at-evidence"><td colspan="4">{escape(repeats_text(item, words))}</td></tr>'
            )
    widest = max(len(words[item.evidence]) for item in measures.items)
    columns = [words["measure"], *measures.series, words["change"]]
    return section(
        measures.title,
        f'<figure style="--at-evidence:{widest}"><figcaption>{escape(measures.caption)}</figcaption>',
        f'<div class="at-guide">{goals}</div>',
        table(f"at-measures {measures.form}", columns, rows) + "</figure>",
    )


def change_html(measure: Measure, words: dict[str, str]) -> str:
    label = f"<small>{words[measure.evidence]}</small>"
    difference = measure.difference
    if difference is None:
        return label
    sign = "+" if difference > 0 else "\N{MINUS SIGN}" if difference < 0 else ""
    written = escape(sign + amount_of_change(measure, abs(difference), words))
    if measure.is_better is not None:
        written += (
            f" <strong>{words['better' if measure.is_better else 'worse']}</strong>"
        )
    return f'<span class="at-diff">{written}</span> {label}'


def amount_of_change(measure: Measure, amount: float, words: dict[str, str]) -> str:
    """A change of a percentage is in points, because "+9 %" reads as a share of the first value."""
    if measure.unit != "%":
        return measure.with_unit(number(amount))
    return f"{number(amount)} {words['point' if amount == 1 else 'points']}"


def repeats_text(measure: Measure, words: dict[str, str]) -> str:
    repeats = measure.repeats or ()
    if len(repeats) > REPEATS:
        # The spread has the reference, so the ends and the count have it too.
        reference = measure.values[0]
        readings = repeats if reference is None else (reference, *repeats)
        label = words["repeats" if reference is None else "all readings"]
        listed = (
            f"{len(readings)} {words['readings']} \N{MIDDLE DOT} "
            f"{words['min']} {number(min(readings))} \N{MIDDLE DOT} "
            f"{words['max']} {number(max(readings))}"
        )
    else:
        label = words["repeats"]
        listed = ", ".join(map(number, repeats))
    text = f"{label}: {listed}"
    if measure.spread is None:
        return text
    spread = amount_of_change(measure, measure.spread, words)
    return f"{text} \N{MIDDLE DOT} {words['spread']} {spread}"


def states_html(states: States, words: dict[str, str]) -> str:
    changed, steady = states.groups
    has_gaps = any(None in item.values for item in changed)
    bodies = []
    for items, label, is_steady in (
        (changed, words["with gaps" if has_gaps else "with changes"], False),
        (steady, words["steady"], True),
    ):
        if not items:
            continue
        both = f'<span class="at-both">{words["both"]}</span>' if is_steady else ""
        columns = "".join(
            f'<th scope="col">{escape(name)}</th>'
            for name in (*states.series, words["net"])
        )
        title = f"{label} \N{MIDDLE DOT} {len(items)}"
        # The characters of the label and of "A -> B", which a narrow list sets side by side:
        # 3 stands for the arrow and the gaps.
        width = len(title) + sum(map(len, states.series)) + 3
        head = (
            f'<tr class="at-head" style="--at-head:{width}"><th scope="col">{title}{both}</th>'
            f"{columns}</tr>"
        )
        rows = "\n".join(state_row(item, states, words) for item in items)
        steadiness = ' class="at-steady"' if is_steady else ""
        bodies.append(f"<tbody{steadiness}>\n{head}\n{rows}\n</tbody>")
    counts = "".join(
        f"<span><b>{count}</b> {words[f'count {net}']}</span>"
        for net, count in states.counts
    )
    longest = max(
        len(text)
        for text in (
            *states.series,
            words["missing"],
            *(value for item in states.items for value in item.values if value),
        )
    )
    return section(
        states.title,
        f'<figure style="--at-n:{len(states.series)};--at-chars:{longest}">'
        f"<figcaption>{escape(states.caption)}</figcaption>",
        f'<div class="at-guide">{counts}</div>',
        f'<table class="at-states {states.form}">\n{"\n".join(bodies)}\n</table></figure>',
    )


def state_row(item: Observed, states: States, words: dict[str, str]) -> str:
    cells = []
    previous = item.values[0]
    for name, value in zip(states.series, item.values, strict=True):
        moved = ' class="at-moved"' if value != previous else ""
        state = words["missing"] if value is None else value
        cells.append(f"<td{moved}>{named(name, escape(state))}</td>")
        previous = value
    net: Net = states.net(item)
    return (
        f'<tr><th scope="row">{escape(item.name)}</th>{"".join(cells)}'
        f'<td class="at-net">{words[net]}</td></tr>'
    )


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
