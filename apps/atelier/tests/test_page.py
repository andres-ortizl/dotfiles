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
    Net,
    Observed,
    Option,
    States,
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


def test_peak_marks_the_highest_sample_not_the_axis_limit(render):
    content = {
        "title": "a",
        "caption": "b",
        "unit": "C",
        "series": ["Air", "Soil"],
        "points": [
            {"at": f"2026-03-02T10:{minute}", "values": values}
            for minute, values in [("00", [-6, -7]), ("05", [-8, -2]), ("20", [-5, -4])]
        ],
    }
    page = render([activity("trend", content)])[1]
    assert "Peak: Soil -2 C</strong> 10:05" in page
    assert "--at-x:25.00%;--at-y:25.00%" in page
    content["points"][1]["at"] = "2026-03-03T00:00:20"
    content["points"][2]["at"] = "2026-03-03T01:00"
    page = render([activity("trend", content)], "--language", "es")[1]
    assert "Máximo: Soil -2 C</strong> 2026-03-03 00:00:20" in page


def test_many_parts_draw_each_share_against_its_own_total(render):
    content = {
        "title": "a",
        "caption": "b",
        "series": ["Mon", "Tue"],
        "total": "All",
        "items": [
            {"name": str(i), "values": values}
            for i, values in enumerate([[1, 0], [2, 0], [3, 0], [4, 0]])
        ],
    }
    page = render([activity("comparison", content)])[1]
    assert re.findall(r'style="--at-share:([\d.]+)%"', page) == [
        "10.00",
        "20.00",
        "30.00",
        "40.00",
    ]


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
        (
            "measures",
            {"items": [{"name": "n", "values": [1, 2], "better": "up"}]},
            "better",
        ),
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
    assert states.counts == ((Net.UNRANKED, 1), (Net.MISSING, 1))
    returned = replace(
        ROUTES,
        series=("x", "y", "z"),
        items=(Observed("a", ("Late", "Early", "Late")),),
    )
    assert returned.counts == ((Net.SAME, 1),)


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
    ("change", "has_chart"),
    [
        ({}, True),
        ({"items": (Item("a", (24, 14)),)}, False),
        ({"items": PARTS.items + (Item("d", (1, 1)),)}, False),
        ({"items": (Item("a", (1000, 1000)), Item("b", (1, 1)))}, False),
        ({"items": (Item("a", (1000, 1000)), Item("b", (13, 13)))}, True),
        ({"items": (Item("a", (0, 0)), Item("b", (0, 0)))}, False),
        ({"items": (Item("a", (1, 0)), Item("b", (1, 0)))}, True),
    ],
)
def test_the_parts_choose_the_chart_of_a_total(change, has_chart):
    assert replace(PARTS, **change).has_chart is has_chart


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
    page = measures_page(
        render,
        [
            measured("Time", [55, 62], unit="s", repeats=[54, 56, 55]),
            measured("On time", [36, 38], "higher", of=40, repeats=[35, 36, 36]),
            measured("Noise", [3, 2], repeats=[1, 2, 3]),
            measured("Alone", [3, 2]),
            measured("Still", [3, 3], repeats=[3]),
            measured("Fuel", [8.6, None], unit="L", repeats=[9]),
        ],
    )
    for role in ("table", "rowgroup", "row", "columnheader", "rowheader", "cell"):
        assert f'role="{role}"' in page
    assert 'data-result="worse"' in page and 'data-result="better"' in page
    head, *body = texts(page)
    assert head == "Measure | Old | New | Change | Variation"
    down, up = "\N{DOWNWARDS ARROW}", "\N{UPWARDS ARROW}"
    assert body == [
        f"Time {down} | Old 55 s | New 62 s | +7 s Worse | Variation 2 s",
        f"On time {up} | Old 36 / 40 | New 38 / 40 | +2 Better | Variation 1",
        f"Noise {down} | Old 3 | New 2 | \N{MINUS SIGN}1 Noise | Variation 2",
        f"Alone {down} | Old 3 | New 2 | \N{MINUS SIGN}1 | Variation ?",
        f"Still {down} | Old 3 | New 3 | Same | Variation 0",
        f"Fuel {down} | Old 8.6 L | New Missing | No data | Variation 0.4 L",
    ]
    quiet = [row[3][0] == "at-change at-quiet" for row in rows(page)[1:]]
    assert quiet == [False, False, True, True, True, True]
    assert "? No repeats: the change may be noise" in page


def test_without_repeats_there_is_no_column_and_the_page_says_so_once(render):
    page = measures_page(render, [measured("a", [1, 2]), measured("b", [2, 2])])
    assert texts(page)[0] == "Measure | Old | New | Change"
    assert page.count("No repeats: the change may be noise") == 1
    assert "?" not in plain(page[page.index("<body") :])
    repeated = measures_page(render, [measured("a", [1, 2], repeats=[1])])
    assert "No repeats" not in repeated


def test_a_row_without_repeats_is_explained_beside_a_variation(render):
    items = [measured("a", [1, 2], repeats=[1]), measured("b", [2, 2])]
    page = measures_page(render, items)
    assert texts(page)[2].endswith("Variation ?")
    assert page.count("? No repeats: the change may be noise") == 1


def test_a_neutral_measure_shows_only_its_change(render):
    items = [
        {"name": "Tokens", "values": [10, 20], "repeats": [10]},
        {"name": "Calls", "values": [10, 11], "repeats": [12]},
    ]
    page = measures_page(render, items)
    assert texts(page)[1:] == [
        "Tokens | Old 10 | New 20 | +10 | Variation 0",
        "Calls | Old 10 | New 11 | +1 Noise | Variation 2",
    ]
    assert [row[3][0] for row in rows(page)[1:]] == ["at-change", "at-change at-quiet"]
    assert "is better" not in page


def test_a_percentage_changes_in_points(render):
    items = [
        measured("Share", [40, 49], "higher", unit="%", repeats=[41]),
        measured("Other", [40, 41], unit="%", repeats=[40]),
    ]
    english = texts(measures_page(render, items))
    assert english[1].endswith("| +9 points Better | Variation 1 point")
    assert english[2].endswith("| +1 point Worse | Variation 0 points")
    spanish = texts(measures_page(render, items, "--language", "es"))
    assert spanish[1].endswith("| +9 puntos Mejor | Variación 1 punto")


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
        ("1", "unchanged"),
    ]
    assert texts(page) == [
        "Changed or incomplete \N{MIDDLE DOT} 3 | Mon | Tue | Net",
        "North | Mon Late | Tue Early | Better",
        "East | Mon Early | Tue Late | Worse",
        "West | Mon Late | Tue Missing | Missing",
    ]
    assert 'data-result="worse"' in page and 'data-result="better"' in page
    moved = [[kind for kind, _ in row[1:]] for row in rows(page)[1:]]
    assert moved == [["", "at-moved", "at-net"]] * 3
    assert steady_lines(page) == [
        "Unchanged \N{MIDDLE DOT} 1",
        "Late \N{MIDDLE DOT} 1: South",
    ]


def test_the_unchanged_items_take_one_line_for_each_state(render):
    states = ["Found", "Clean", "Found", "Found"]
    content = {
        "title": "a",
        "caption": "b",
        "series": ["Mon", "Tue", "Wed"],
        "items": [
            *({"name": f"n{i}", "values": [x] * 3} for i, x in enumerate(states)),
            {"name": "gaps", "values": [None] * 3},
        ],
    }
    page = render([activity("states", content)])[1]
    assert steady_lines(page) == [
        "Unchanged \N{MIDDLE DOT} 4",
        "Found \N{MIDDLE DOT} 3: n0, n2, n3",
        "Clean \N{MIDDLE DOT} 1: n1",
    ]
    assert texts(page)[1] == "gaps | Mon Missing | Tue Missing | Wed Missing | Missing"


def steady_lines(page: str) -> list[str]:
    [block] = re.findall(r'<div class="at-steady">(.*?)</div>', page, re.DOTALL)
    return [plain(line) for line in re.findall(r"<p>(.*?)</p>", block)]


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
