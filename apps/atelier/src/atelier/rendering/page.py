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
    Evidence,
    Goal,
    History,
    Item,
    Measure,
    Measures,
    Net,
    Observed,
    Option,
    States,
    Trend,
    in_order,
    number,
)
from atelier.rendering.kit import (
    counted,
    document,
    empty,
    folded,
    guide,
    named,
    paragraph,
    section,
    table,
)

EXAMPLES = files("atelier.rendering").joinpath("examples.json")
ARROWS = {Goal.HIGHER: "\N{UPWARDS ARROW}", Goal.LOWER: "\N{DOWNWARDS ARROW}"}
# More parts or very small shares use a bar in each cell instead of a band.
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
        "peak": "Peak",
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
        "point": "point",
        "points": "points",
        "no data": "No data",
        "noise": "Noise",
        "variation": "Variation",
        "no repeats": "No repeats: the change may be noise",
        "net": "Net",
        "count better": "better",
        "count worse": "worse",
        "count same": "back to the first",
        "count steady": "unchanged",
        "count tied": "tied",
        "count unranked": "unranked",
        "count missing": "missing",
        "with changes": "Changed",
        "with gaps": "Changed or incomplete",
        "steady": "Unchanged",
        "part": "Part",
        "no share": "No share",
    },
    "es": {
        "decision": "Decisión",
        "recommend": "Recomiendo",
        "no reply": "Sin respuesta:",
        "last": "último",
        "peak": "Máximo",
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
        "point": "punto",
        "points": "puntos",
        "no data": "Sin datos",
        "noise": "Ruido",
        "variation": "Variación",
        "no repeats": "Sin repeticiones: el cambio puede ser ruido",
        "net": "Balance",
        "count better": "a mejor",
        "count worse": "a peor",
        "count same": "como al principio",
        "count steady": "sin cambios",
        "count tied": "en empate",
        "count unranked": "sin clasificar",
        "count missing": "sin datos",
        "with changes": "Con cambios",
        "with gaps": "Con cambios o huecos",
        "steady": "Sin cambios",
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
    has_chart = comparison.has_chart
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
            share_cell(
                value,
                comparison.share(value, series),
                total=0 if has_chart else totals[series],
            )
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


def share_cell(value: float, share: str | None, total: float = 0) -> str:
    written = f' <span class="at-share">{escape(share)}</span>' if share else ""
    bar = (
        f' class="at-proportion" style="--at-share:{value / total:.2%}"'
        if total and value
        else ""
    )
    return f"<td{bar}>{number(value)}{written}</td>"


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
        f'<div class="at-bands{above}" aria-hidden="true" '
        f'style="--at-max:{max(comparison.totals)}">\n{"\n".join(bands)}\n</div>'
    )


def heading_row(columns: Iterable[str]) -> str:
    cells = "".join(f'<th scope="col">{escape(column)}</th>' for column in columns)
    return f"<tr>{cells}</tr>"


def measures_html(measures: Measures, words: dict[str, str]) -> str:
    repeated = any(item.repeats for item in measures.items)
    # Beside a column of variation, every row without repeats shows the "?" that this explains.
    unproven = any(
        not item.repeats and (repeated or item.difference) for item in measures.items
    )
    used = {item.better for item in measures.items}
    notes = [f"{ARROWS[goal]} {words[goal]}" for goal in Goal if goal in used]
    if unproven:
        mark = "? " if repeated else ""
        notes.append(mark + words["no repeats"])
    rows = []
    for item in measures.items:
        arrow = f" <span>{ARROWS[item.better]}</span>" if item.better else ""
        readings = "".join(
            f'<td role="cell">{named(name, escape(words["missing"] if value is None else item.reading(value)))}</td>'
            for name, value in zip(measures.series, item.values, strict=True)
        )
        spread = spread_cell(item, words) if repeated else ""
        rows.append(
            f'<tr role="row"><th role="rowheader" scope="row">{escape(item.name)}{arrow}</th>'
            f"{readings}{change_cell(item, words)}{spread}</tr>"
        )
    columns = [words["measure"], *measures.series, words["change"]]
    if repeated:
        columns.append(words["variation"])
    return section(
        measures.title,
        f"<figure><figcaption>{escape(measures.caption)}</figcaption>",
        guide(notes),
        table("at-measures", columns, rows) + "</figure>",
    )


def change_cell(measure: Measure, words: dict[str, str]) -> str:
    """Only a change that the repeats prove stands out."""
    difference = measure.difference
    evidence = measure.evidence
    quiet = "" if evidence is Evidence.BEYOND else " at-quiet"
    if difference is None or not difference:
        written = words[evidence]
    else:
        sign = "+" if difference > 0 else "\N{MINUS SIGN}"
        written = escape(sign + amount_of_change(measure, abs(difference), words))
        if measure.is_better is not None:
            direction = "better" if measure.is_better else "worse"
            written += f' <strong data-result="{direction}">{words[direction]}</strong>'
        elif evidence is Evidence.WITHIN:
            written += f" {words['noise']}"
    return f'<td role="cell" class="at-change{quiet}">{written}</td>'


def spread_cell(measure: Measure, words: dict[str, str]) -> str:
    if not measure.repeats:
        written = "?"
    elif measure.spread is None:
        return '<td role="cell"></td>'
    else:
        written = escape(amount_of_change(measure, measure.spread, words))
    return (
        f'<td role="cell" class="at-spread">{named(words["variation"], written)}</td>'
    )


def amount_of_change(measure: Measure, amount: float, words: dict[str, str]) -> str:
    """A change of a percentage is in points, because "+9 %" reads as a share of the first value."""
    if measure.unit != "%":
        return measure.with_unit(number(amount))
    return f"{number(amount)} {words['point' if amount == 1 else 'points']}"


def states_html(states: States, words: dict[str, str]) -> str:
    changed, steady = states.groups
    counts = [counted(count, words[f"count {net}"]) for net, count in states.counts]
    if steady:
        counts.append(counted(len(steady), words["count steady"]))
    body = [guide(counts)]
    if changed:
        has_gaps = any(None in item.values for item in changed)
        label = words["with gaps" if has_gaps else "with changes"]
        columns = [
            f"{label} \N{MIDDLE DOT} {len(changed)}",
            *states.series,
            words["net"],
        ]
        kind = "at-states at-rows" if len(states.series) > 2 else "at-states"
        rows = [state_row(item, states, words) for item in changed]
        body.append(table(kind, columns, rows))
    if steady:
        body.append(steady_html(steady, words))
    return section(
        states.title,
        f"<figure><figcaption>{escape(states.caption)}</figcaption>",
        "\n".join(body) + "</figure>",
    )


def steady_html(items: tuple[Observed, ...], words: dict[str, str]) -> str:
    groups: dict[str, list[str]] = {}
    for item in items:
        groups.setdefault(str(item.values[0]), []).append(escape(item.name))
    return folded(groups.items(), f"{words['steady']} \N{MIDDLE DOT} {len(items)}")


def state_row(item: Observed, states: States, words: dict[str, str]) -> str:
    cells = []
    previous = item.values[0]
    for name, value in zip(states.series, item.values, strict=True):
        moved = ' class="at-moved"' if value != previous else ""
        state = words["missing"] if value is None else value
        cells.append(f'<td role="cell"{moved}>{named(name, escape(state))}</td>')
        previous = value
    net: Net = states.net(item)
    label = words[net]
    if net in (Net.BETTER, Net.WORSE):
        label = f'<strong data-result="{net}">{label}</strong>'
    return (
        f'<tr role="row"><th role="rowheader" scope="row">{escape(item.name)}</th>{"".join(cells)}'
        f'<td role="cell" class="at-net">{label}</td></tr>'
    )


def trend_html(trend: Trend, words: dict[str, str]) -> str:
    low, high = trend.range
    first, last = trend.points[0], trend.points[-1]
    width = 100 * (len(trend.points) - 1)
    has_seconds = any(point.at.second for point in trend.points)

    def when(time: datetime) -> str:
        if trend.is_one_day:
            return f"{time:%H:%M:%S}" if has_seconds else f"{time:%H:%M}"
        if is_midnight(time):
            return f"{time:%Y-%m-%d}"
        return f"{time:%Y-%m-%d %H:%M:%S}" if has_seconds else f"{time:%Y-%m-%d %H:%M}"

    def position(time: datetime) -> float:
        return (time - first.at) / (last.at - first.at)

    def height(value: float) -> float:
        return (high - value) / (high - low)

    def line(index: int) -> str:
        spots = (
            f"{width * position(point.at):.2f},{100 * height(point.values[index]):.2f}"
            for point in trend.points
        )
        return f'<polyline points="{" ".join(spots)}"/>'

    peak = max(trend.points, key=lambda point: max(point.values))
    value = max(peak.values)
    series = trend.series[peak.values.index(value)]
    label = f"{words['peak']}: {series} {number(value)} {trend.unit}"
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
        f'<div class="at-peak"><strong>{escape(label)}</strong> {when(peak.at)}</div>',
        f'<div class="at-chart" style="--at-x:{position(peak.at):.2%};--at-y:{height(value):.2%}">',
        f'<svg class="at-trend" viewBox="0 0 {width} 100" preserveAspectRatio="none" aria-hidden="true">',
        "".join(map(line, range(len(trend.series)))) + "</svg></div>",
        f'<div class="at-scale"><span>{when(first.at)}</span><span>{escape(scale)}</span>'
        f"<span>{when(last.at)}</span></div>",
        f"<details><summary>{words['values']}</summary>",
        f"{table('at-values', columns, rows)}</details></figure>",
    )


def is_midnight(time: datetime) -> bool:
    return (time.hour, time.minute, time.second) == (0, 0, 0)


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
