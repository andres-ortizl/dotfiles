"""`slices submit` validates a typed report, stores it whole and writes the records `ingest` writes."""

import json
import subprocess

from conftest import SLICES
from test_ingest import CODER, FINDING, REVIEWER
from test_log import make_loop, records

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


def test_the_round_of_a_reviewer_report_may_come_from_the_command(tmp_path):
    loop = make_loop(tmp_path)
    no_round = {k: v for k, v in REVIEWER.items() if k != "round"}
    done = submit(loop, no_round, "reviewer", 2)
    assert done.returncode == 0, done.stderr
    assert records(loop)[0]["round"] == 2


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
