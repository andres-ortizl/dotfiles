"""log.jsonl: `slices record` writes typed records, `slices log` reads them, `slices status` counts them."""

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor

from conftest import SLICES, load_schema, validate

PLAN = """# epic - plan

### S1-first-thing: the first thing works
- **Goal:** one

### S12-other-thing: the twelfth thing works
- **Goal:** twelve
"""

LOOP = """# epic - loop

## Slices

| Slice | Status | PR | Run |
|---|---|---|---|
| S1-first-thing | pr | https://github.com/o/r/pull/1 | |
| S12-other-thing | todo | | |
"""


def make_loop(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "plan.md").write_text(PLAN)
    (tmp_path / "loop.md").write_text(LOOP)
    return tmp_path


def slices(*args):
    return subprocess.run(
        [str(SLICES), *map(str, args)], capture_output=True, text=True
    )


def record(loop, kind, *args):
    done = slices("record", loop, kind, *args)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def records(loop):
    return [json.loads(line) for line in (loop / "log.jsonl").read_text().splitlines()]


def check(rec):
    schema = load_schema("log")
    kind = schema["kinds"][rec["kind"]]
    merged = {
        "type": "object",
        "required": schema["common"]["required"] + kind["required"],
        "properties": {**schema["common"]["properties"], **kind["properties"]},
        "additionalProperties": False,
    }
    return validate(rec, merged)


def test_records_get_stable_ids_and_validate_against_the_schema(tmp_path):
    loop = make_loop(tmp_path)
    first = record(loop, "event", "--slice", "S1", "text=smoke passed")
    second = record(
        loop,
        "signal",
        "--slice",
        "S12",
        "--by",
        "reviewer",
        "scope=tooling",
        "text=filter cut the diff",
        "fix=one part per call",
    )
    assert (first["id"], second["id"]) == ("L1", "L2")
    assert first["slice"] == "S1-first-thing" and first["by"] == "main"
    assert [check(r) for r in records(loop)] == [[], []]


def test_typed_fields_are_parsed_by_the_schema(tmp_path):
    loop = make_loop(tmp_path)
    done = record(
        loop,
        "verdict",
        "--slice",
        "S1",
        "--by",
        "reviewer",
        "verdict=ship",
        "sha=abc1234",
        "round=2",
        'findings={"P0":0,"P1":0,"P2":2}',
        "acs_pass=true",
    )
    assert (
        done["round"] == 2 and done["acs_pass"] is True and done["findings"]["P2"] == 2
    )


def test_a_bare_prefix_never_matches_a_longer_number(tmp_path):
    loop = make_loop(tmp_path)
    assert (
        record(loop, "event", "--slice", "S12", "text=x")["slice"] == "S12-other-thing"
    )
    assert (
        record(loop, "event", "--slice", "S1-first-thing", "text=x")["slice"]
        == "S1-first-thing"
    )


def refused(loop, *args, message):
    before = (loop / "log.jsonl").read_text() if (loop / "log.jsonl").exists() else ""
    done = slices("record", loop, *args)
    assert (
        done.returncode == 1
        and message in done.stderr
        and "Traceback" not in done.stderr
    ), done.stderr
    after = (loop / "log.jsonl").read_text() if (loop / "log.jsonl").exists() else ""
    assert before == after


def test_record_refuses_bad_input(tmp_path):
    loop = make_loop(tmp_path)
    refused(loop, "nope", "--slice", "S1", message="unknown kind")
    refused(loop, "event", "--slice", "S1", message="missing text")
    refused(loop, "event", "--slice", "S1", "text=x", "colour=red", message="colour")
    refused(loop, "event", "--slice", "S99", "text=x", message="S99")
    refused(loop, "event", "--slice", "S1", "--by", "robot", "text=x", message="robot")
    refused(loop, "signal", "--slice", "S1", "scope=galaxy", "text=x", message="galaxy")
    refused(loop, "outcome", "--slice", "S1", "closes=L9", "result=used", message="L9")


def test_revises_must_name_a_decided_record(tmp_path):
    loop = make_loop(tmp_path)
    record(loop, "event", "--slice", "S1", "text=x")
    refused(
        loop,
        "decided",
        "--slice",
        "S1",
        "chosen=a",
        "over=b",
        "why=c",
        "revert=d",
        "revises=L1",
        message="not a decided",
    )


def test_a_decision_without_the_user_needs_its_alternatives(tmp_path):
    loop = make_loop(tmp_path)
    refused(loop, "decided", "--slice", "S1", "chosen=a", message="over")
    record(loop, "decided", "--slice", "S1", "--by", "user", "chosen=types")


def test_an_outcome_takes_the_slice_of_the_record_it_closes(tmp_path):
    loop = make_loop(tmp_path)
    record(loop, "signal", "--slice", "S12", "scope=repo", "text=t")
    out = record(loop, "outcome", "closes=L1", "result=used", "ref=G9")
    assert out["slice"] == "S12-other-thing"


def test_log_filters_and_open(tmp_path):
    loop = make_loop(tmp_path)
    record(loop, "signal", "--slice", "S1", "scope=repo", "text=one")
    record(loop, "signal", "--slice", "S12", "scope=repo", "text=twelve")
    record(loop, "event", "--slice", "S12", "text=ev")
    record(loop, "outcome", "closes=L1", "result=dup", "ref=L2")
    only = slices("log", loop, "--slice", "S12", "--kind", "signal")
    assert (
        "twelve" in only.stdout and "one" not in only.stdout and "ev" not in only.stdout
    )
    opened = slices("log", loop, "--open")
    assert "twelve" in opened.stdout and "one" not in opened.stdout
    assert "dup L2" in slices("log", loop, "--id", "L1").stdout
    as_json = json.loads(slices("log", loop, "--json", "--kind", "event").stdout)
    assert [r["id"] for r in as_json] == ["L3"]


def test_parallel_records_get_distinct_ids(tmp_path):
    loop = make_loop(tmp_path)
    with ThreadPoolExecutor(8) as pool:
        list(
            pool.map(
                lambda i: record(loop, "event", "--slice", "S1", f"text=e{i}"), range(8)
            )
        )
    assert sorted(r["id"] for r in records(loop)) == sorted(
        f"L{i}" for i in range(1, 9)
    )


def test_a_loop_with_old_files_must_migrate_before_it_is_written(tmp_path):
    loop = make_loop(tmp_path)
    (loop / "signals.md").write_text("# signals\n")
    refused(loop, "event", "--slice", "S1", "text=x", message="slices migrate")


def test_status_counts_open_signals_and_followups_from_the_log(fake, tmp_path):
    loop = make_loop(tmp_path)
    fake.pr(1)
    record(loop, "signal", "--slice", "S1", "scope=repo", "text=a")
    record(loop, "signal", "--slice", "S1", "scope=repo", "text=b")
    record(loop, "followup", "--slice", "S1", "finding=f", "location=x.py")
    record(loop, "outcome", "closes=L2", "result=dropped")
    data = fake.status(str(loop))
    assert data["signals_open"] == 1 and data["followups_open"] == 1
    assert validate(data, load_schema("status")) == []


def test_the_default_status_output_is_the_table_the_user_reads(fake, tmp_path):
    loop = make_loop(tmp_path)
    fake.pr(1)
    record(
        loop,
        "verdict",
        "--slice",
        "S1",
        "--by",
        "reviewer",
        "verdict=ship",
        "sha=abc1234",
        "round=2",
        'findings={"P0":0,"P1":0,"P2":0}',
        "acs_pass=true",
    )
    record(loop, "signal", "--slice", "S1", "scope=repo", "text=a")
    record(loop, "followup", "--slice", "S12", "finding=f", "location=x.py")
    out = fake.run("status", str(loop)).stdout
    rows = {
        line.split("|")[1].strip(): [c.strip() for c in line.split("|")[1:-1]]
        for line in out.splitlines()
        if line.startswith("| S")
    }
    assert rows["S1-first-thing"] == [
        "S1-first-thing",
        "the first thing works",
        "pr",
        "ship abc1234 r2",
        "https://github.com/o/r/pull/1",
        "yes",
        "0",
        "1",
    ]
    assert rows["S12-other-thing"][2:] == ["todo", "", "", "", "1", "0"]


def test_an_outcome_that_closes_an_unknown_record_names_the_bad_id(tmp_path):
    loop = make_loop(tmp_path)
    done = slices("record", loop, "outcome", "closes=L9999", "result=used")
    assert done.returncode == 1
    assert "L9999" in done.stderr and "--slice is required" not in done.stderr


def test_status_json_carries_the_slice_table(fake, tmp_path):
    loop = make_loop(tmp_path)
    fake.pr(1)
    record(loop, "signal", "--slice", "S1", "text=a", "scope=repo")
    record(loop, "followup", "--slice", "S1", "finding=f", "location=x.py")
    record(
        loop,
        "verdict",
        "--slice",
        "S1",
        "verdict=ship",
        "sha=abc1234def",
        "round=2",
        'findings={"P0":0,"P1":0,"P2":1}',
        "acs_pass=true",
    )
    data = fake.status(str(loop))
    first, second = data["slices"]
    assert first == {
        "id": "S1-first-thing",
        "goal": "the first thing works",
        "status": "pr",
        "verdict": {"verdict": "ship", "sha": "abc1234def", "round": 2},
        "prs": ["https://github.com/o/r/pull/1"],
        "followups_open": 1,
        "signals_open": 1,
    }
    assert second["verdict"] is None and second["prs"] == []
    assert validate(data, load_schema("status")) == []
