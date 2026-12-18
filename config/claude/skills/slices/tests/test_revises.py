"""A decision by main that revises a choice of the user stays a loop blocker until the user confirms it."""

from test_log import make_loop, record


def decide(loop, *extra, by="main"):
    fields = ["chosen=routes", "over=types", "why=simpler", "revert=revert it"]
    return record(
        loop,
        "decided",
        "--slice",
        "S1",
        "--by",
        by,
        *(fields if by != "user" else ["chosen=types"]),
        *extra,
    )


def blockers(fake, loop):
    fake.pr(1)
    return fake.status(str(loop))["loop_blockers"]


def test_a_revision_of_a_user_choice_without_the_users_answer_blocks(fake, tmp_path):
    loop = make_loop(tmp_path)
    user = decide(loop, by="user")
    revision = decide(loop, f"revises={user['id']}")
    found = blockers(fake, loop)
    assert [b["kind"] for b in found] == ["revision_unconfirmed"]
    assert (
        revision["id"] in found[0]["detail"] and found[0]["slice"] == "S1-first-thing"
    )


def test_the_users_answer_naming_the_revision_clears_it(fake, tmp_path):
    loop = make_loop(tmp_path)
    user = decide(loop, by="user")
    revision = decide(loop, f"revises={user['id']}")
    decide(loop, f"revises={revision['id']}", by="user")
    assert blockers(fake, loop) == []


def test_an_answer_for_another_record_does_not_clear_it(fake, tmp_path):
    """L1 must not clear L10: the match is on the whole id."""
    loop = make_loop(tmp_path)
    user = decide(loop, by="user")
    for i in range(8):
        record(loop, "event", "--slice", "S1", f"text=e{i}")
    revision = decide(loop, f"revises={user['id']}")
    assert revision["id"] == "L10"
    decide(loop, "revises=L1", by="user")
    assert [b["kind"] for b in blockers(fake, loop)] == ["revision_unconfirmed"]


def test_decisions_that_revise_nothing_or_a_main_decision_do_not_block(fake, tmp_path):
    loop = make_loop(tmp_path)
    first = decide(loop)
    decide(loop, f"revises={first['id']}")
    assert blockers(fake, loop) == []


def test_check_exits_3_on_a_loop_blocker(fake, tmp_path):
    loop = make_loop(tmp_path)
    user = decide(loop, by="user")
    decide(loop, f"revises={user['id']}")
    fake.pr(1)
    assert fake.run("status", "--check", str(loop)).returncode == 3
