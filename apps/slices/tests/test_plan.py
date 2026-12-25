import pytest

from slices.domain.errors import SlicesError
from slices.domain.plan import parse_plan

PLAN = parse_plan("""\
# Epic
## Slices
### S1-first-thing: The first thing
- Goal: `### S9: not a heading`
### S12-other: Another
### S2-a: One
### S2-b: Two
""")


def test_the_headings_are_the_slices():
    assert {slice.id: slice.name for slice in PLAN.slices.values()} == {
        "S1-first-thing": "The first thing",
        "S12-other": "Another",
        "S2-a": "One",
        "S2-b": "Two",
    }


def test_a_slice_answers_to_its_id_and_to_its_number():
    assert PLAN.slice_id("S1-first-thing") == PLAN.slice_id("S1") == "S1-first-thing"


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("S3", "it has S1-first-thing, S12-other, .* `### S1-lowercase-name: Title`"),
        ("S2", "'S2' matches S2-a, S2-b"),
    ],
)
def test_a_name_without_one_slice_is_refused(name, message):
    with pytest.raises(SlicesError, match=message):
        PLAN.slice_id(name)
