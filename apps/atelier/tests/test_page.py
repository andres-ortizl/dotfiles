import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from atelier.domain.errors import AtelierError
from atelier.domain.loop import Loop
from atelier.domain.page import (
    BarForm,
    Comparison,
    Decision,
    DecisionForm,
    Evidence,
    Goal,
    Item,
    Measure,
    Measures,
    MeasuresForm,
    Net,
    Observed,
    Option,
    States,
    StatesForm,
    TotalForm,
    number,
)
from atelier.domain.plan import parse_plan
from atelier.rendering.loop_page import loop_page
from atelier.usecases.track import loop_status

SHORT = Option("Stop", "It hides the matches.")
DECISION = Decision(
    "What?", "It fails.", (SHORT, SHORT), "B", "It is simpler.", "Wait."
)
BARS = Comparison(
    "Times", "Milliseconds.", ("Before", "After"), (Item("Cold start", (480, 320)),)
)


def activity(kind: str, content: dict) -> dict:
    return {
        "type": "ACTIVITY_SNAPSHOT",
        "messageId": "m1",
        "activityType": f"atelier.{kind}",
        "content": content,
    }


@pytest.fixture
def render(atelier, tmp_path: Path):
    def run(activities: list[dict], *options: str) -> tuple[int, str, str]:
        (tmp_path / "data.json").write_text(json.dumps(activities))
        target = tmp_path / "page.html"
        code, _, err = atelier(
            "render", str(tmp_path / "data.json"), str(target), *options
        )
        return code, target.read_text() if target.exists() else "", err

    return run


def test_the_examples_make_a_page_in_each_language(render, atelier):
    examples = json.loads(atelier("render", "--examples")[1])
    kinds = {example["activityType"] for example in examples}
    assert len(kinds) == 7 and len(examples) == 8
    _, english, _ = render(examples[::-1])
    assert english.count("<h2>") == 8 and english.count("<h2><svg") == 8
    assert english.index("Recommend B.") < english.index("Not checked")
    assert "Recomiendo B." in render(examples, "--language", "es")[1]


@pytest.mark.parametrize(
    ("options", "form"),
    [
        ((SHORT,) * 3, DecisionForm.COLUMNS),
        ((SHORT,) * 4, DecisionForm.ROWS),
        ((SHORT, Option("Stop", "It hides. " * 9)), DecisionForm.ROWS),
        ((SHORT, Option("a\nb", "c")), DecisionForm.ROWS),
        ((Option("a", "b", "a.png", "c"),) * 2, DecisionForm.IMAGES),
    ],
)
def test_the_options_choose_the_form_of_a_decision(options, form):
    assert replace(DECISION, options=options).form is form


@pytest.mark.parametrize(
    ("items", "form"),
    [
        ((Item("Cold start", (480, 320)),) * 6, BarForm.VERTICAL),
        ((Item("Cold start", (480, 320)),) * 7, BarForm.HORIZONTAL),
        ((Item("Initialization", (480, 320)),), BarForm.HORIZONTAL),
        ((Item("Cold start", (4800, 320)),), BarForm.HORIZONTAL),
    ],
)
def test_the_items_choose_the_direction_of_the_bars(items, form):
    assert replace(BARS, items=items).form is form


@pytest.mark.parametrize(
    ("kind", "content", "message"),
    [
        ("chart", {}, "unknown component 'atelier.chart'"),
        (
            "closing",
            {"changed": "a", "checked": "b"},
            "m1: not_checked: Field required",
        ),
        ("closing", {"changed": "a", "checked": "b", "not_checked": " "}, "is empty"),
        ("history", {"title": "a", "colour": "b"}, "colour: Unexpected keyword"),
        (
            "comparison",
            {
                "title": "a",
                "caption": "b",
                "series": ["c", "d"],
                "items": [{"name": "e", "values": [1]}],
            },
            "each one needs 2 values",
        ),
        (
            "comparison",
            {
                "title": "a",
                "caption": "b",
                "series": ["c"],
                "items": [{"name": "e", "values": [-1]}],
            },
            "no value can be negative",
        ),
        (
            "trend",
            {
                "title": "a",
                "caption": "b",
                "unit": "ms",
                "series": ["c"],
                "points": [
                    {"at": "2026-03-02T10:00", "values": [1]},
                    {"at": "2026-03-02T09:00", "values": [2]},
                ],
            },
            "from old to new",
        ),
    ],
)
def test_data_with_a_mistake_makes_no_page(render, kind, content, message):
    code, page, err = render([activity(kind, content)])
    assert (code, page) == (1, "") and message in err


def test_a_decision_is_one_that_can_be_answered():
    for change, message in (
        ({"options": (SHORT,)}, "2 to 26 options"),
        ({"recommend": "C"}, "one of A, B"),
        ({"options": (SHORT, Option("a", "b", "a.png", "c"))}, "or none has"),
        ({"options": (Option("a", "b", "a.png"),) * 2}, "needs its alt"),
    ):
        with pytest.raises(AtelierError, match=message):
            replace(DECISION, **change)


def test_an_image_is_found_from_the_data_and_text_is_never_markup(render, tmp_path):
    option = {"title": "<b>", "cost": "c", "image": "a.png", "alt": '"x'}
    content = {
        "question": "<script>",
        "problem": "a",
        "options": [option, option],
        "recommend": "A",
        "why": "b",
        "no_reply": "c",
    }
    assert "no image at" in render([activity("decision", content)])[2]
    (tmp_path / "a.png").write_bytes(b"")
    page = render([activity("decision", content)])[1]
    assert f'src="{tmp_path.resolve()}/a.png" alt="&quot;x"' in page
    assert "<script>" not in page and "<b>" not in page


def test_numbers_keep_every_digit():
    space = "\N{NARROW NO-BREAK SPACE}"
    assert [number(value) for value in (0.0, 0.35, 1234567.0)] == [
        "0",
        "0.35",
        f"1{space}234{space}567",
    ]


def test_a_plan_is_a_tree_even_when_its_order_is_wrong():
    text = "### S1-a: One\n- **Depends on:** {}\n### S2-b: Two\n### S3-c: Three\n- **Depends on:** S1, S2\n"
    for first in ("S2", "S3", "S1"):
        page = loop_page(
            "epic", loop_status(Loop(parse_plan(text.format(first)))), "now"
        )
        assert page.count('class="at-branch"') == 3
        assert "After S1 and S2" in page and 'class="at-loop"' not in page


def test_a_dependency_that_is_not_a_slice_is_refused_when_the_plan_is_shown():
    text = "### S1-a: One\n### S2-b: Two\n- **Depends on:** {}\n"
    for written in ("S9", "S1-S4", "every other slice"):
        with pytest.raises(AtelierError, match="no slice|write the ids"):
            loop_status(Loop(parse_plan(text.format(written))))
    status = loop_status(Loop(parse_plan(text.format("S1 (S1 adds the table)"))))
    assert "After S1<" in loop_page("epic", status, "now")


def test_the_page_never_replaces_its_data(atelier, tmp_path):
    data = tmp_path / "data.json"
    data.write_text("[]")
    code, _, err = atelier("render", str(data), str(data))
    assert (code, data.read_text()) == (1, "[]") and "its own data" in err


def test_times_in_one_minute_are_told_apart(render):
    points = [
        {"at": f"2026-03-02T10:00:{second}", "values": [1]} for second in ("05", "20")
    ]
    content = {
        "title": "a",
        "caption": "b",
        "unit": "s",
        "series": ["c"],
        "points": points,
    }
    page = render([activity("trend", content)])[1]
    assert "10:00:05" in page and "10:00:20" in page


TIME = Measure("Time", (55, 62), Goal.LOWER, unit="s")
MEASURES = Measures("a", "b", ("April", "May"), (TIME,))
ROUTES = States(
    "a",
    "b",
    ("Mon", "Tue", "Wed", "Thu"),
    (Observed("North", ("Late", "Late", "Early", "Early")),),
    (("Late",), ("Early",)),
)
PARTS = Comparison(
    "a",
    "b",
    ("April", "May"),
    (Item("Depot", (24, 14)), Item("Driving", (48, 52)), Item("Stops", (24, 24))),
    "Trip time",
)


@pytest.mark.parametrize(
    ("values", "repeats", "evidence", "is_better"),
    [
        ((55, 62), None, Evidence.NO_REPEATS, None),
        ((55, 56), (54, 56, 55), Evidence.WITHIN, None),
        ((55, 57), (54, 56, 55), Evidence.WITHIN, None),
        ((55, 58), (54, 56, 55), Evidence.BEYOND, False),
        ((55, 52), (54, 56), Evidence.BEYOND, True),
        ((55, 56), (55, 55), Evidence.BEYOND, False),
        ((55, 55), (54, 56), Evidence.SAME, None),
        ((55, None), (54, 56), Evidence.NO_DATA, None),
        ((None, 0), None, Evidence.NO_DATA, None),
        ((0, 0), None, Evidence.SAME, None),
        ((0.1, 0.3), (0.1, 0.3), Evidence.WITHIN, None),
        # The reference is one more reading of the same conditions.
        ((12, 14), (10,), Evidence.WITHIN, None),
        ((12, 15), (10,), Evidence.BEYOND, False),
        ((55, 57), (56, 57), Evidence.WITHIN, None),
        ((None, 57), (10,), Evidence.NO_DATA, None),
    ],
)
def test_a_change_is_better_or_worse_only_beyond_the_spread(
    values, repeats, evidence, is_better
):
    measure = replace(TIME, values=values, repeats=repeats)
    assert (measure.evidence, measure.is_better) == (evidence, is_better)


def test_the_goal_of_a_measure_says_which_change_is_better():
    higher = replace(TIME, better=Goal.HIGHER, repeats=(54, 56))
    assert higher.is_better is True


def test_the_spread_has_the_reference_and_each_repeat():
    assert replace(TIME, values=(12, 14), repeats=(10,)).spread == 2
    assert replace(TIME, values=(None, 14), repeats=(10,)).spread is None


def test_differences_show_no_binary_noise():
    cost = Measure("Cost", (7.9, 7.1), Goal.LOWER, unit="USD")
    assert cost.difference == -0.8
    parts = replace(PARTS, items=(Item("a", (0.1, 1)), Item("b", (0.2, 2))))
    assert parts.totals == (0.3, 3)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"values": (1,)}, "two values"),
        ({"of": 16}, "unit or of"),
        ({"unit": None, "of": 0}, "positive"),
        ({"unit": None, "of": 60}, "from 0 to 60"),
        ({"unit": None, "of": 70, "values": (1.5, 2)}, "from 0 to 70"),
        ({"unit": None, "of": 70, "repeats": (1, 71)}, "from 0 to 70"),
        ({"repeats": ()}, "one reading or more"),
        ({"values": (float("nan"), 1)}, "not a number"),
        ({"unit": " "}, "unit is empty"),
    ],
)
def test_a_measure_that_cannot_be_compared_is_refused(change, message):
    with pytest.raises(AtelierError, match=message):
        replace(TIME, **change)


@pytest.mark.parametrize(
    ("kind", "content", "message"),
    [
        ("measures", {"series": ["a"]}, "two names"),
        ("measures", {"series": ["a", "a"]}, "differ"),
        ("measures", {"series": ["a", " "]}, "series has an empty"),
        ("measures", {"items": []}, "nothing to draw"),
        ("measures", {"items": [{"name": "n", "values": [1, 2]}]}, "better"),
        ("states", {"series": ["a"]}, "2 to 4"),
        ("states", {"series": list("abcde")}, "2 to 4"),
        ("states", {"items": [{"name": "n", "values": ["x"]}]}, "needs 2 values"),
        ("states", {"items": [{"name": "n", "values": ["x", ""]}]}, "empty"),
        ("states", {"items": [{"name": "n", "values": [1, 2]}]}, "string"),
        ("states", {"items": [{"name": "n", "values": ["x", "y"]}] * 2}, "differ"),
        ("states", {"order": [["x"], []]}, "empty group"),
        ("states", {"order": [["x"], ["x"]]}, "only once"),
        ("comparison", {"total": " "}, "total is empty"),
        ("comparison", {"items": [{"name": "n", "values": [1, None]}]}, "number"),
    ],
)
def test_new_data_with_a_mistake_makes_no_page(render, kind, content, message):
    values = {"measures": [1, 2], "states": ["x", "y"], "comparison": [1, 2]}[kind]
    item = {"name": "n", "values": values}
    if kind == "measures":
        item["better"] = "lower"
    full = {"title": "a", "caption": "b", "series": ["c", "d"], "items": [item]}
    code, page, err = render([activity(kind, {**full, **content})])
    assert (code, page) == (1, "") and message in err


@pytest.mark.parametrize(
    ("values", "net"),
    [
        (("Late", "Early"), Net.BETTER),
        (("Early", "Late"), Net.WORSE),
        (("Early", "Gone"), Net.UNRANKED),
        (("Gone", "Gone"), Net.SAME),
        (("Late", "Early", "Late"), Net.SAME),
        (("Late", "Early", None), Net.MISSING),
        ((None, None), Net.MISSING),
        (("Late", None, "Early"), Net.BETTER),
    ],
)
def test_the_net_compares_the_first_with_the_last_by_the_order(values, net):
    assert ROUTES.net(Observed("a", values)) is net


def test_states_of_one_group_are_tied_and_without_an_order_none_is_graded():
    item = Observed("a", ("Found", "Clean"))
    assert replace(ROUTES, order=(("Found", "Clean"),)).net(item) is Net.TIED
    assert replace(ROUTES, order=None).net(item) is Net.UNRANKED


def test_changed_and_incomplete_rows_come_first_in_their_order():
    items = tuple(
        Observed(name, values)
        for name, values in (
            ("steady", ("a", "a")),
            ("moved", ("a", "b")),
            ("gap", (None, None)),
            ("still", ("b", "b")),
        )
    )
    states = replace(ROUTES, series=("x", "y"), items=items)
    changed, steady = states.groups
    assert [item.name for item in changed] == ["moved", "gap"]
    assert [item.name for item in steady] == ["steady", "still"]
    assert states.counts == ((Net.UNRANKED, 1), (Net.MISSING, 1), (Net.SAME, 2))


@pytest.mark.parametrize(
    ("states", "form"),
    [
        (ROUTES, StatesForm.ROWS),
        (
            replace(ROUTES, items=ROUTES.items + (Observed("b", ("a",) * 4),)),
            StatesForm.ROWS,
        ),
        (
            replace(ROUTES, items=(ROUTES.items[0], Observed("b", ("a", "b") * 2))),
            StatesForm.TURNED,
        ),
        (
            replace(ROUTES, series=("Monday!", "Tue", "Wed", "Thu")),
            StatesForm.ROWS,
        ),
        (
            replace(ROUTES, series=("a", "b"), items=(Observed("n", ("x", "y")),)),
            StatesForm.PAIR,
        ),
        (
            replace(
                ROUTES, series=("a", "b"), items=(Observed("n", ("x", "Postponed!")),)
            ),
            StatesForm.LONG_PAIR,
        ),
    ],
)
def test_the_items_choose_the_form_of_states(states, form):
    assert states.form is form


def test_states_turn_with_two_or_three_items_of_one_group():
    steady = Observed("b", ("a",) * 4)
    two = (ROUTES.items[0], Observed("c", ("a", "b", "a", "b")))
    assert replace(ROUTES, items=two).form is StatesForm.TURNED
    assert replace(ROUTES, items=(*two, steady)).form is StatesForm.ROWS
    four = (*two, *(replace(item, name=item.name + "2") for item in two))
    assert replace(ROUTES, items=four).form is StatesForm.ROWS


@pytest.mark.parametrize(
    ("series", "reading", "form"),
    [
        (("April", "May"), 62, MeasuresForm.TABLE),
        (("September", "May"), 62, MeasuresForm.LONG),
        (("April", "May"), 1234567, MeasuresForm.LONG),
    ],
)
def test_long_readings_make_a_list_of_the_measures(series, reading, form):
    items = (replace(TIME, values=(55, reading)),)
    assert replace(MEASURES, series=series, items=items).form is form


def test_totals_and_shares():
    assert PARTS.totals == (96, 90)
    assert [PARTS.share(item.values[1], 1) for item in PARTS.items] == [
        "16%",
        "58%",
        "27%",
    ]
    small = replace(PARTS, items=(Item("a", (999, 0)), Item("b", (1, 0))))
    assert small.share(1, 0) == "<1%" and small.share(0, 0) == "0%"
    assert small.share(0, 1) is None


@pytest.mark.parametrize(
    ("change", "form"),
    [
        ({}, TotalForm.STACKS),
        ({"series": ("September 1", "May")}, TotalForm.BANDS),
        ({"items": (Item("a", (1234567, 1)), Item("b", (1, 1)))}, TotalForm.TABLE),
        ({"items": (Item("a", (24, 14)),)}, TotalForm.TABLE),
        ({"items": PARTS.items + (Item("d", (1, 1)),)}, TotalForm.TABLE),
        ({"items": (Item("a", (1000, 1000)), Item("b", (1, 1)))}, TotalForm.TABLE),
        ({"items": (Item("a", (1000, 1000)), Item("b", (13, 13)))}, TotalForm.BANDS),
        ({"items": (Item("a", (0, 0)), Item("b", (0, 0)))}, TotalForm.TABLE),
        ({"items": (Item("a", (1, 0)), Item("b", (1, 0)))}, TotalForm.BANDS),
    ],
)
def test_the_parts_choose_the_chart_of_a_total(change, form):
    assert replace(PARTS, **change).total_form is form


def test_a_zero_total_has_no_share_and_a_long_table_repeats_its_labels(render):
    items = [{"name": f"part {index}", "values": [1, 0]} for index in range(29)]
    content = {
        "title": "a",
        "caption": "b",
        "series": ["c", "d"],
        "total": "All",
        "items": items,
    }
    page = render([activity("comparison", content)])[1]
    assert page.count("No share") == 1 and page.count('scope="col">Part<') == 3
    assert (
        "Sin porcentaje"
        in render([activity("comparison", content)], "--language", "es")[1]
    )


def test_a_comparison_without_total_is_as_it_was(render):
    content = {
        "title": "Times",
        "caption": "Milliseconds.",
        "series": ["Before", "After"],
        "items": [{"name": "Cold start", "values": [480, 320]}],
    }
    page = render([activity("comparison", content)])[1]
    body = page[page.index("<body") :]
    mark = body[body.index("<svg") : body.index("</svg>") + 6]
    assert body.replace(mark, "MARK") == (
        '<body class="at-page">\n<section class="at-kit">\n<h2>MARKTimes</h2>\n'
        "<figure><figcaption>Milliseconds.</figcaption>\n"
        '<div class="at-key "><span>Before</span><span>After</span></div>\n'
        '<ol role="list" class="at-bars at-vertical" style="--at-max:480.0;--at-digits:3">\n'
        '<li><span>Cold start</span><span class="at-plot" aria-hidden="true">'
        '<i style="--at-value:480.0"></i><i style="--at-value:320.0"></i></span>'
        '<data value="480.0"><span class="at-sr">Before: </span>480</data>'
        '<data value="320.0"><span class="at-sr">After: </span>320</data></li>\n'
        "</ol></figure>\n</section>\n</body>\n</html>\n"
    )


def rows(page: str) -> list[list[tuple[str, str]]]:
    """The class and the text of each cell, row by row, as a screen reader gets them."""
    return [
        [
            (" ".join(re.findall(r'class="([^"]*)"', attributes)), plain(html))
            for attributes, html in re.findall(r"<t[hd]([^>]*)>(.*?)</t[hd]>", row)
        ]
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.DOTALL)
    ]


def plain(html: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", "", html).split())


def texts(page: str) -> list[str]:
    return [" | ".join(text for _, text in row) for row in rows(page)]


def measured(name: str, values: list, better: str = "lower", **more) -> dict:
    return {"name": name, "values": values, "better": better, **more}


def measures_page(render, items: list[dict], *options: str) -> str:
    content = {"title": "a", "caption": "b", "series": ["Old", "New"], "items": items}
    return render([activity("measures", content)], *options)[1]


def test_the_page_of_measures_says_each_change(render):
    seven = [10, 11, 12, 10, 11, 12, 10]
    page = measures_page(
        render,
        [
            measured("Time", [55, 62], unit="s", repeats=[54, 56, 55]),
            measured("On time", [36, 38], "higher", of=40, repeats=[35, 36, 36]),
            measured("Fuel", [8.6, None], unit="L"),
            measured("Six", [3, 2], repeats=[1, 2, 3, 1, 2, 3]),
            measured("Seven", [20, 15], repeats=seven),
            measured("No reference", [None, 15], repeats=seven),
        ],
    )
    assert texts(page)[1:] == [
        "Time \N{DOWNWARDS ARROW} | Old 55 s | New 62 s | +7 s Worse Beyond spread",
        "Repeats: 54, 56, 55 \N{MIDDLE DOT} spread 2 s",
        "On time \N{UPWARDS ARROW} | Old 36 / 40 | New 38 / 40 | +2 Better Beyond spread",
        "Repeats: 35, 36, 36 \N{MIDDLE DOT} spread 1",
        "Fuel \N{DOWNWARDS ARROW} | Old 8.6 L | New Missing | No data",
        "Six \N{DOWNWARDS ARROW} | Old 3 | New 2 | \N{MINUS SIGN}1 Within spread",
        "Repeats: 1, 2, 3, 1, 2, 3 \N{MIDDLE DOT} spread 2",
        "Seven \N{DOWNWARDS ARROW} | Old 20 | New 15 | \N{MINUS SIGN}5 Within spread",
        (
            "Reference and repeats: 8 readings \N{MIDDLE DOT} min 10 \N{MIDDLE DOT} "
            "max 20 \N{MIDDLE DOT} spread 10"
        ),
        "No reference \N{DOWNWARDS ARROW} | Old Missing | New 15 | No data",
        "Repeats: 7 readings \N{MIDDLE DOT} min 10 \N{MIDDLE DOT} max 12",
    ]


def test_a_percentage_changes_in_points(render):
    items = [
        measured("Share", [40, 49], "higher", unit="%", repeats=[41]),
        measured("Other", [40, 41], unit="%"),
    ]
    english = texts(measures_page(render, items))
    assert english[1].endswith("Old 40 % | New 49 % | +9 points Better Beyond spread")
    assert english[2] == "Repeats: 41 \N{MIDDLE DOT} spread 1 point"
    assert english[3].endswith("+1 point No repeats")
    spanish = texts(measures_page(render, items, "--language", "es"))
    assert "+9 puntos Mejor" in spanish[1] and spanish[2].endswith("variación 1 punto")


@pytest.mark.parametrize(
    "change",
    [
        {"values": [True, 1]},
        {"values": ["12", 1]},
        {"repeats": [True]},
        {"repeats": ["12"]},
        {"of": True},
        {"of": "16"},
    ],
)
def test_a_measure_takes_only_numbers_as_numbers(render, change):
    item = measured("n", [1, 1])
    content = {
        "title": "a",
        "caption": "b",
        "series": ["c", "d"],
        "items": [{**item, **change}],
    }
    code, page, err = render([activity("measures", content)])
    assert (code, page) == (1, "") and "valid" in err


def test_the_page_of_states_marks_each_change(render):
    content = {
        "title": "a",
        "caption": "b",
        "series": ["Mon", "Tue"],
        "order": [["Late"], ["Early"]],
        "items": [
            {"name": "North", "values": ["Late", "Early"]},
            {"name": "East", "values": ["Early", "Late"]},
            {"name": "West", "values": ["Late", None]},
            {"name": "South", "values": ["Late", "Late"]},
        ],
    }
    page = render([activity("states", content)])[1]
    [guide] = re.findall(r'<div class="at-guide">(.*?)</div>', page, re.DOTALL)
    assert re.findall(r"<b>(\d+)</b> ([^<]+)", guide) == [
        ("1", "worse"),
        ("1", "better"),
        ("1", "missing"),
        ("1", "same"),
    ]
    changed, steady = re.findall(r"<tbody([^>]*)>(.*?)</tbody>", page, re.DOTALL)
    assert (changed[0], steady[0]) == ("", ' class="at-steady"')
    assert rows(changed[1])[1:] == [
        [
            ("", "North"),
            ("", "Mon Late"),
            ("at-moved", "Tue Early"),
            ("at-net", "Better"),
        ],
        [
            ("", "East"),
            ("", "Mon Early"),
            ("at-moved", "Tue Late"),
            ("at-net", "Worse"),
        ],
        [
            ("", "West"),
            ("", "Mon Late"),
            ("at-moved", "Tue Missing"),
            ("at-net", "Missing"),
        ],
    ]
    assert rows(steady[1])[1:] == [
        [("", "South"), ("", "Mon Late"), ("", "Tue Late"), ("at-net", "Same")]
    ]


def test_the_page_of_a_total_has_shares_and_one_pattern_for_each_part(render):
    items = [
        {"name": "Depot", "values": [24, 14]},
        {"name": "Driving", "values": [48, 52]},
        {"name": "Stops", "values": [24, 24]},
    ]
    content = {
        "title": "a",
        "caption": "b",
        "series": ["April", "May"],
        "total": "Trip time",
        "items": items,
    }
    page = render([activity("comparison", content)])[1]
    assert texts(page)[1:] == [
        "Depot | 24 25% | 14 16%",
        "Driving | 48 50% | 52 58%",
        "Stops | 24 25% | 24 27%",
        "Trip time | 96 100% | 90 100%",
    ]
    patterns = ["at-solid", "at-hatch", "at-open"]
    swatches = re.findall(r'<th scope="row"><i class="([\w-]+)"[^>]*></i>(\w+)', page)
    assert swatches == list(zip(patterns, ("Depot", "Driving", "Stops"), strict=True))
    bands = re.findall(r'<span class="at-strip">(.*?)</span></div>', page)
    for series, band in enumerate(bands):
        drawn = re.findall(r'<i class="([\w-]+)" style="--at-value:([\d.]+)">', band)
        assert drawn == [
            (pattern, f"{item['values'][series]:.1f}")
            for pattern, item in zip(patterns, items, strict=True)
        ]
    assert len(bands) == 2
