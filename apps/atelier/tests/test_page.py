import json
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
    Item,
    Option,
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
    assert len(kinds) == len(examples) == 5
    _, english, _ = render(examples[::-1])
    assert english.count("<h2>") == 5 and english.count("<h2><svg") == 5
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
