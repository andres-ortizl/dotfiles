"""`slices submit` validates a typed report, stores it whole and writes the records `ingest` writes."""

import json
import subprocess

import pytest
from conftest import SLICES
from test_ingest import CODER, FINDING, REVIEWER, ingest
from test_log import make_loop, records, slices

NEW_FILE = "cli/tests/test_new.py"
PROOF = {
    "file": NEW_FILE,
    "test": "test_new.py::test_it",
    "command": "pytest -q tests/test_new.py",
    "output": "E   assert 0 == 1",
}
SUBMITTED = {**CODER, "new_test_files": [NEW_FILE], "red_run": [PROOF]}


def submit(loop, payload, role="coder", round_number=1, slice_id="S1"):
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return subprocess.run(
        [
            str(SLICES),
            "submit",
            str(loop),
            slice_id,
            "--role",
            role,
            "--round",
            str(round_number),
            "-",
        ],
        input=text,
        capture_output=True,
        text=True,
        check=False,
    )


def refused(loop, done, *names):
    assert done.returncode == 2, (done.returncode, done.stderr)
    for name in names:
        assert name in done.stderr, done.stderr
    assert not (loop / "log.jsonl").exists()
    assert not (loop / "reports").exists()


def test_a_submitted_report_is_stored_whole_and_recorded(tmp_path):
    loop = make_loop(tmp_path)
    done = submit(loop, SUBMITTED)
    assert done.returncode == 0, done.stderr
    stored = loop / "reports" / "S1-first-thing-coder-r1.json"
    assert json.loads(stored.read_text()) == SUBMITTED
    assert [r["kind"] for r in records(loop)] == ["decided", "signal", "signal"]


def test_the_same_report_twice_writes_nothing_the_second_time(tmp_path):
    loop = make_loop(tmp_path)
    submit(loop, SUBMITTED)
    before = (loop / "log.jsonl").read_bytes()
    again = submit(loop, json.dumps(SUBMITTED, indent=2))
    assert again.returncode == 0, again.stderr
    assert (loop / "log.jsonl").read_bytes() == before


def test_a_different_report_for_a_round_handed_in_is_refused(tmp_path):
    loop = make_loop(tmp_path)
    submit(loop, SUBMITTED)
    before = (loop / "log.jsonl").read_bytes()
    done = submit(loop, {**SUBMITTED, "not_checked": "other"})
    assert done.returncode == 2 and "already" in done.stderr, done.stderr
    assert (loop / "log.jsonl").read_bytes() == before
    stored = loop / "reports" / "S1-first-thing-coder-r1.json"
    assert json.loads(stored.read_text()) == SUBMITTED
    assert (
        submit(loop, {**SUBMITTED, "not_checked": "other"}, round_number=2).returncode
        == 0
    )


def test_every_wrong_field_is_named_with_what_was_expected(tmp_path):
    loop = make_loop(tmp_path)
    bad = {
        **SUBMITTED,
        "acceptance": [{"id": "AC1", "command": "c", "output": "o", "pass": "yes"}],
        "red_run": [{k: v for k, v in PROOF.items() if k != "file"}],
    }
    del bad["not_checked"]
    refused(
        loop,
        submit(loop, bad),
        "acceptance[0].pass",
        "boolean",
        "red_run[0].file",
        "not_checked",
        "string",
    )


def test_a_new_test_file_is_proven_by_its_file_not_by_a_text_that_names_it(tmp_path):
    loop = make_loop(tmp_path)
    other = {**PROOF, "file": "cli/tests/test_other.py", "test": NEW_FILE}
    refused(
        loop,
        submit(loop, {**SUBMITTED, "red_run": [other]}),
        "new_test_files[0]",
        NEW_FILE,
    )


def test_a_characterization_item_proves_a_new_test_file(tmp_path):
    loop = make_loop(tmp_path)
    pinned = {"file": NEW_FILE, "test": "t", "mutant": "m", "output": "o"}
    done = submit(loop, {**SUBMITTED, "red_run": [], "characterization": [pinned]})
    assert done.returncode == 0, done.stderr


def test_a_coder_report_needs_its_commit_unless_it_stopped(tmp_path):
    loop = make_loop(tmp_path)
    no_head = {k: v for k, v in SUBMITTED.items() if k != "head"}
    refused(loop, submit(loop, no_head), "head")
    stopped = {**no_head, "stop": {"gate": "dependency", "reason": "needs one"}}
    assert submit(loop, stopped).returncode == 0


def test_a_reviewer_report_without_a_sha_or_with_an_unknown_severity_is_refused(
    tmp_path,
):
    loop = make_loop(tmp_path)
    no_sha = {k: v for k, v in REVIEWER.items() if k != "sha"}
    refused(loop, submit(loop, no_sha, "reviewer", 2), "sha")
    finding = {**FINDING, "severity": "P3"}
    refused(
        loop,
        submit(loop, {**REVIEWER, "findings": [finding]}, "reviewer", 2),
        "findings[0].severity",
        "'P0'",
    )


def test_a_reviewer_report_for_another_round_is_refused(tmp_path):
    loop = make_loop(tmp_path)
    refused(loop, submit(loop, REVIEWER, "reviewer", 1), "round")


def test_a_review_needs_the_round_that_ingest_needs_from_the_same_json(tmp_path):
    loop = make_loop(tmp_path)
    no_round = {k: v for k, v in REVIEWER.items() if k != "round"}
    refused(loop, submit(loop, no_round, "reviewer", 2), "round: Field required")
    assert submit(loop, REVIEWER, "reviewer", 2).returncode == 0
    fenced = "```json\n" + json.dumps(REVIEWER) + "\n```\n"
    again = ingest(loop, fenced, "--slice", "S1", "--role", "reviewer")
    assert again.returncode == 0, again.stderr


@pytest.mark.parametrize("stop", [{"reason": "r"}, "x", None])
def test_a_wrong_stop_is_named_by_submit_and_ingest(tmp_path, stop):
    loop = make_loop(tmp_path)
    bad = {**SUBMITTED, "stop": stop}
    name = "stop.gate" if isinstance(stop, dict) else "stop:"
    refused(loop, submit(loop, bad), name)
    done = ingest(
        loop,
        "```json\n" + json.dumps(bad) + "\n```\n",
        "--slice",
        "S1",
        "--role",
        "coder",
    )
    assert done.returncode == 1 and name in done.stderr, done.stderr
    assert "KeyError" not in done.stderr


DECISION = {"chosen": "a", "over": "b", "why": "c", "revert": "d"}


@pytest.mark.parametrize(
    ("role", "change", "name"),
    [
        ("coder", {"signals": ["[repo] fine", ""]}, "signals[1]"),
        ("coder", {"signals": ["[tooling]"]}, "signals[0]"),
        (
            "coder",
            {"decisions": [DECISION, {**DECISION, "chosen": ""}]},
            "decisions[1].chosen",
        ),
        ("reviewer", {"findings": [{**FINDING, "title": ""}]}, "findings[0].title"),
        ("reviewer", {"signals": [" "]}, "signals[0]"),
    ],
)
def test_text_the_log_would_refuse_is_named_and_leaves_no_file(
    tmp_path, role, change, name
):
    loop = make_loop(tmp_path)
    base, round_number = (SUBMITTED, 1) if role == "coder" else (REVIEWER, 2)
    refused(loop, submit(loop, {**base, **change}, role, round_number), name)


@pytest.mark.parametrize(
    ("field", "item"),
    [
        *[("red_run", key) for key in ("test", "command", "output")],
        *[("characterization", key) for key in ("test", "mutant", "output")],
    ],
)
def test_an_empty_part_of_a_proof_is_refused(tmp_path, field, item):
    loop = make_loop(tmp_path)
    proof = (
        PROOF
        if field == "red_run"
        else {"file": NEW_FILE, "test": "t", "mutant": "m", "output": "o"}
    )
    bad = {**SUBMITTED, "red_run": [], field: [{**proof, item: ""}]}
    refused(loop, submit(loop, bad), f"{field}[0].{item}")


@pytest.mark.parametrize("head", [None, "", " ", "none"])
def test_a_coder_report_without_a_commit_is_refused_and_ingest_still_takes_it(
    tmp_path, head
):
    loop = make_loop(tmp_path)
    bad = {k: v for k, v in SUBMITTED.items() if k != "head"}
    bad |= {} if head is None else {"head": head}
    refused(loop, submit(loop, bad), "head")
    done = ingest(
        loop,
        "```json\n" + json.dumps(bad) + "\n```\n",
        "--slice",
        "S1",
        "--role",
        "coder",
    )
    assert done.returncode == 0, done.stderr


FIX = {**REVIEWER, "verdict": "fix", "findings": [{**FINDING, "severity": "P1"}]}


def verdicts(loop):
    if not (loop / "log.jsonl").exists():
        return []
    return [r["verdict"] for r in records(loop) if r["kind"] == "verdict"]


def stored_review(loop):
    return loop / "reports" / "S1-first-thing-reviewer-r2.json"


@pytest.mark.parametrize("fault", ["read-only folder", "text that cannot be written"])
def test_a_report_whose_file_cannot_be_written_leaves_no_record(tmp_path, fault):
    loop = make_loop(tmp_path)
    first = FIX
    if fault == "read-only folder":
        (loop / "reports").mkdir(mode=0o500)
    else:
        first = {**FIX, "not_checked": "\ud83d"}
    done = submit(loop, first, "reviewer", 2)
    assert done.returncode == 2, done.stderr
    assert verdicts(loop) == []
    (loop / "reports").chmod(0o755)
    assert list((loop / "reports").iterdir()) == []
    assert submit(loop, REVIEWER, "reviewer", 2).returncode == 0
    assert verdicts(loop) == ["ship"]


def test_a_leftover_tmp_is_finished_by_its_own_report_only(tmp_path):
    loop = make_loop(tmp_path)
    draft = stored_review(loop).with_suffix(".tmp")
    draft.parent.mkdir()
    draft.write_text(
        json.dumps(FIX)
    )  # a submit killed after its records, before the rename
    done = submit(loop, REVIEWER, "reviewer", 2)
    assert (
        done.returncode == 2 and str(draft) in done.stderr and "submit" in done.stderr
    ), done.stderr
    assert verdicts(loop) == [] and not stored_review(loop).exists()
    finished = submit(loop, draft.read_text(), "reviewer", 2)
    assert finished.returncode == 0, finished.stderr
    assert verdicts(loop) == ["fix"] and not draft.exists()
    assert json.loads(stored_review(loop).read_text()) == FIX


def test_a_half_written_tmp_is_replaced(tmp_path):
    loop = make_loop(tmp_path)
    draft = stored_review(loop).with_suffix(".tmp")
    draft.parent.mkdir()
    draft.write_text('{"verd')  # killed while writing: no record was appended yet
    assert submit(loop, REVIEWER, "reviewer", 2).returncode == 0
    assert verdicts(loop) == ["ship"] and not draft.exists()


def test_of_two_reports_submitted_at_once_one_is_stored_and_recorded(tmp_path):
    for attempt in range(5):
        loop = make_loop(tmp_path / str(attempt))
        command = [
            str(SLICES),
            "submit",
            str(loop),
            "S1",
            "--role",
            "reviewer",
            "--round",
            "2",
        ]
        running = []
        for payload in (FIX, REVIEWER):
            path = loop / f"{payload['verdict']}.json"
            path.write_text(json.dumps(payload))
            running.append(
                subprocess.Popen(
                    [*command, str(path)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            )
        assert sorted(process.wait() for process in running) == [0, 2]
        assert verdicts(loop) == [
            json.loads(stored_review(loop).read_text())["verdict"]
        ]


@pytest.mark.parametrize("slice_id", ["../../esc", "S1 thing (a/b)", ".."])
def test_a_slice_id_that_is_not_a_file_name_is_refused(tmp_path, slice_id):
    loop = make_loop(tmp_path / "a" / "loop")
    (loop / "loop.md").write_text(
        f"## Slices\n\n| Slice | Status |\n|---|---|\n| {slice_id} | todo |\n"
    )
    (loop / "plan.md").write_text("# p\n\n- AC1: `true` -> pass\n")
    (loop / "reports").mkdir()
    done = submit(loop, SUBMITTED, slice_id=slice_id)
    assert done.returncode == 2 and "not a slice id" in done.stderr, done.stderr
    assert not (loop / "log.jsonl").exists() and not list(tmp_path.rglob("*coder-r1*"))
    briefed = slices(
        "brief", loop, slice_id, "--role", "coder", "--round", 1, "--worktree", "/w"
    )
    assert briefed.returncode == 2 and "not a slice id" in briefed.stderr, (
        briefed.stderr
    )


def test_text_that_is_not_json_and_an_unknown_slice_are_refused(tmp_path):
    loop = make_loop(tmp_path)
    refused(loop, submit(loop, "Signals: none\n"), "JSON")
    refused(loop, submit(loop, SUBMITTED, slice_id="S9"), "S9")


def test_the_schema_files_are_what_the_models_generate():
    for role in ("coder", "reviewer"):
        done = subprocess.run(
            [str(SLICES), "schema", role],
            capture_output=True,
            text=True,
            check=False,
        )
        assert done.returncode == 0, done.stderr
        assert (
            done.stdout == (SLICES.parent / "schemas" / f"{role}.json").read_text()
        ), (
            f"stale: run `slices schema {role}` and write its output to schemas/{role}.json"
        )


@pytest.mark.parametrize(
    ("field", "key"),
    [
        ("red_run", "test"),
        ("red_run", "command"),
        ("red_run", "output"),
        ("characterization", "mutant"),
        ("characterization", "output"),
    ],
)
def test_a_proof_made_only_of_spaces_is_refused(tmp_path, field, key):
    loop = make_loop(tmp_path)
    proof = {**PROOF, "mutant": "m", key: "  \n"}
    payload = {**SUBMITTED, "red_run": [], field: [proof]}
    refused(loop, submit(loop, payload), f"{field}[0].{key}")


@pytest.mark.parametrize("sha", ["HEAD", "abc123", "abc1234 ", "the last one"])
def test_a_reviewer_sha_that_is_no_commit_is_refused(tmp_path, sha):
    loop = make_loop(tmp_path)
    refused(loop, submit(loop, {**REVIEWER, "sha": sha}, "reviewer", 2), "sha")


@pytest.mark.parametrize("content", [b"{not json", b"\xff\xfe", b"[]"])
def test_a_corrupt_stored_report_is_refused_by_name(tmp_path, content):
    loop = make_loop(tmp_path)
    (loop / "plan.md").write_text(
        "### S1-first-thing: a\n- **Goal:** it works.\n- **Acceptance:**\n  - AC1: `true` -> pass\n"
    )
    stored = loop / "reports" / "S1-first-thing-reviewer-r1.json"
    stored.parent.mkdir()
    stored.write_bytes(content)
    probe = {"target": "t", "location": "l", "inputs": "i", "result": "r"}
    handed = submit(loop, {**REVIEWER, "round": 1, "probes": [probe]}, "reviewer", 1)
    briefed = slices(
        "brief", loop, "S1", "--role", "coder", "--round", 2, "--worktree", "/w"
    )
    for done in (handed, briefed):
        assert done.returncode == 2, (done.returncode, done.stderr)
        assert str(stored) in done.stderr, done.stderr
    assert not (loop / "log.jsonl").exists()
