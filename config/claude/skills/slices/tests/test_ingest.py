"""`slices ingest` turns an agent report or a wave result into log records; the hook calls it."""

import json
import os
import subprocess
from pathlib import Path

import pytest
from conftest import SLICES
from test_log import make_loop, records, slices

HOOK = Path(__file__).resolve().parents[3] / "hooks" / "signals-append.py"

CODER = {
    "acceptance": [{"id": "AC1", "command": "c", "output": "o", "pass": True}],
    "files_changed": ["a.py"],
    "red_run": [],
    "characterization": [],
    "new_test_files": [],
    "head": "abc1234def",
    "decisions": [
        {"chosen": "routes", "over": "types", "why": "simpler", "revert": "git revert"}
    ],
    "not_checked": "nothing",
    "signals": ["[tooling] the guard refused a write -> allow it", "no scope here"],
}

FINDING = {
    "n": 1,
    "severity": "P2",
    "title": "late nit",
    "location": "a.py:3",
    "problem": "p",
    "fix": "f",
}
REVIEWER = {
    "acceptance": [{"id": "AC1", "pass": True, "evidence": "e"}],
    "findings": [FINDING],
    "rules_read": [],
    "probes": [],
    "verdict": "ship",
    "verdict_line": "Verdict: ship",
    "not_checked": "n",
    "signals": ["[repo] a rule was missing"],
    "sha": "abc1234def",
    "round": 2,
}


def report(payload, tail=""):
    return "prose before\n\n```json\n" + json.dumps(payload) + "\n```\n" + tail


def ingest(loop, text, *args):
    return subprocess.run(
        [str(SLICES), "ingest", str(loop), "-", *args],
        input=text,
        capture_output=True,
        text=True,
    )


def test_a_coder_report_gives_decisions_and_signals(tmp_path):
    loop = make_loop(tmp_path)
    done = ingest(loop, report(CODER), "--slice", "S1", "--role", "coder")
    assert done.returncode == 0, done.stderr
    kinds = [(r["kind"], r["by"], r["slice"]) for r in records(loop)]
    assert kinds == [
        ("decided", "coder", "S1-first-thing"),
        ("signal", "coder", "S1-first-thing"),
        ("signal", "coder", "S1-first-thing"),
    ]
    decided, scoped, unscoped = records(loop)
    assert (
        decided["chosen"] == "routes"
        and scoped["scope"] == "tooling"
        and scoped["fix"] == "allow it"
    )
    assert unscoped["legacy"] is True and "scope" not in unscoped


def test_a_shipping_review_gives_a_verdict_and_its_p2_follow_ups(tmp_path):
    loop = make_loop(tmp_path)
    assert (
        ingest(loop, report(REVIEWER), "--slice", "S1", "--role", "reviewer").returncode
        == 0
    )
    verdict, followup, signal = records(loop)
    assert (
        verdict["kind"] == "verdict"
        and verdict["sha"] == "abc1234def"
        and verdict["round"] == 2
    )
    assert (
        verdict["findings"] == {"P0": 0, "P1": 0, "P2": 1}
        and verdict["acs_pass"] is True
    )
    assert followup["finding"] == "late nit" and followup["from"] == "reviewer"
    assert signal["scope"] == "repo"


def test_a_fix_review_keeps_its_p2_out_of_the_follow_ups(tmp_path):
    loop = make_loop(tmp_path)
    fix = {
        **REVIEWER,
        "verdict": "fix",
        "findings": [{**FINDING, "severity": "P1"}, FINDING],
    }
    ingest(loop, report(fix), "--slice", "S1", "--role", "reviewer")
    assert [r["kind"] for r in records(loop)] == ["verdict", "signal"]


def test_a_report_that_breaks_its_schema_writes_nothing(tmp_path):
    loop = make_loop(tmp_path)
    bad = {k: v for k, v in CODER.items() if k != "decisions"}
    done = ingest(loop, report(bad), "--slice", "S1", "--role", "coder")
    assert done.returncode == 1 and "decisions" in done.stderr
    assert not records(loop) if (loop / "log.jsonl").exists() else True


def test_without_a_json_block_only_the_signals_lines_are_read(tmp_path):
    loop = make_loop(tmp_path)
    text = "A map.\n\nNot checked: x\nSignals: [repo] a thing -> fix it\n- [tooling] second\n"
    assert ingest(loop, text, "--slice", "S12", "--role", "explorer").returncode == 0
    first, second = records(loop)
    assert (first["by"], first["scope"], first["fix"], second["scope"]) == (
        "explorer",
        "repo",
        "fix it",
        "tooling",
    )
    assert (
        ingest(
            loop, "Signals: none\n", "--slice", "S1", "--role", "explorer"
        ).returncode
        == 0
    )
    assert len(records(loop)) == 2


WAVE = {
    "epic": "e",
    "wave": 1,
    "slices": [
        {
            "id": "S1-first-thing",
            "status": "done",
            "rounds": 2,
            "coded": CODER,
            "review": REVIEWER,
            "follow_ups": [FINDING],
            "decisions": [{**CODER["decisions"][0], "round": 1}],
            "signals": [
                "[coder] [repo] from the coder -> fix",
                "[reviewer] [tooling] from the reviewer",
            ],
        },
        {
            "id": "S12-other-thing",
            "status": "stopped",
            "gate": "dependency",
            "reason": "needs a new package",
            "rounds": 1,
            "decisions": [],
            "signals": [],
        },
    ],
}


def test_a_wave_result_gives_every_record_in_one_call(tmp_path):
    loop = make_loop(tmp_path)
    result = tmp_path / "wave.json"
    result.write_text(json.dumps(WAVE))
    done = slices("ingest", loop, "--wave", result)
    assert done.returncode == 0, done.stderr
    got = [(r["kind"], r["by"], r["slice"]) for r in records(loop)]
    assert got == [
        ("decided", "coder", "S1-first-thing"),
        ("signal", "coder", "S1-first-thing"),
        ("signal", "reviewer", "S1-first-thing"),
        ("verdict", "reviewer", "S1-first-thing"),
        ("followup", "reviewer", "S1-first-thing"),
        ("event", "main", "S12-other-thing"),
    ]
    verdict = records(loop)[3]
    assert verdict["sha"] == "abc1234def" and verdict["round"] == 2


def hook(tmp_path, prompt, text, agent="explorer"):
    event = {
        "tool_input": {"prompt": prompt, "subagent_type": agent},
        "tool_response": {
            "status": "completed",
            "agentType": agent,
            "content": [{"type": "text", "text": text}],
        },
    }
    return subprocess.run(
        [str(HOOK)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "HOME": str(tmp_path),
            "SLICES_LOOP_ROOT": str(tmp_path / ".artifacts"),
        },
    )


def test_the_hook_ingests_into_the_loop_its_brief_names(tmp_path):
    loop = make_loop(tmp_path / ".artifacts" / "repo" / "loops" / "epic")
    prompt = 'Slice S12 of epic "epic"\nLoop folder: ~/.artifacts/repo/loops/epic\n'
    done = hook(tmp_path, prompt, "Signals: [repo] hook signal -> fix\n")
    assert done.returncode == 0, done.stderr
    (rec,) = records(loop)
    assert (rec["slice"], rec["by"], rec["text"]) == (
        "S12-other-thing",
        "explorer",
        "hook signal",
    )


def test_the_hook_files_a_brief_without_a_slice_under_plan(tmp_path):
    loop = make_loop(tmp_path / ".artifacts" / "repo" / "loops" / "epic")
    hook(tmp_path, "Map it. ~/.artifacts/repo/loops/epic", "Signals: [repo] x\n")
    assert records(loop)[0]["slice"] == "plan"


def test_the_same_report_ingested_twice_writes_its_records_once(tmp_path):
    loop = make_loop(tmp_path)
    args = ("--slice", "S1", "--role", "reviewer")
    ingest(loop, report(REVIEWER), *args)
    again = ingest(loop, report(REVIEWER), *args)
    assert again.returncode == 0, again.stderr
    assert [r["kind"] for r in records(loop)] == ["verdict", "followup", "signal"]
    assert "skipped 3" in again.stdout
    ingest(loop, report({**REVIEWER, "round": 3}), *args)
    assert [r["kind"] for r in records(loop)].count("verdict") == 2


def test_a_wave_with_a_bad_second_slice_writes_nothing_and_a_rerun_is_clean(tmp_path):
    loop = make_loop(tmp_path)
    bad = json.loads(json.dumps(WAVE))
    bad["slices"][1]["decisions"] = [
        {"chosen": "", "over": "a", "why": "b", "revert": "c"}
    ]
    result = tmp_path / "wave.json"
    result.write_text(json.dumps(bad))
    assert slices("ingest", loop, "--wave", result).returncode == 1
    assert not (loop / "log.jsonl").exists() or not records(loop)
    result.write_text(json.dumps(WAVE))
    assert slices("ingest", loop, "--wave", result).returncode == 0
    count = len(records(loop))
    assert slices("ingest", loop, "--wave", result).returncode == 0
    assert len(records(loop)) == count


def test_a_none_in_the_json_signals_is_not_a_signal(tmp_path):
    loop = make_loop(tmp_path)
    quiet = {**REVIEWER, "signals": ["none"], "findings": []}
    ingest(loop, report(quiet), "--slice", "S1", "--role", "reviewer")
    assert [r["kind"] for r in records(loop)] == ["verdict"]


BRIEF = 'Slice S12 of epic "epic"\nLoop folder: ~/.artifacts/repo/loops/epic\n'


def epic(tmp_path):
    return make_loop(tmp_path / ".artifacts" / "repo" / "loops" / "epic")


def test_the_hook_appends_to_signals_md_in_a_loop_not_yet_migrated(tmp_path):
    loop = epic(tmp_path)
    (loop / "signals.md").write_text("# epic - signals\n")
    text = "Signals: [repo] kept as before -> fix\n- [tooling] second\n"
    done = hook(tmp_path, BRIEF, text)
    assert done.returncode == 0, done.stderr
    lines = (loop / "signals.md").read_text().splitlines()[1:]
    assert [line.split("] ", 1)[1] for line in lines] == [
        "[repo] kept as before -> fix",
        "[tooling] second",
    ]
    assert all(line.startswith("- 20") and "[explorer]" in line for line in lines)
    assert not (loop / "log.jsonl").exists()


def test_a_refused_report_still_saves_its_signals_and_exits_2(tmp_path):
    loop = epic(tmp_path)
    no_sha = {k: v for k, v in REVIEWER.items() if k not in ("sha", "round")}
    text = report(no_sha, "Signals: [slice] plan slice S2 too big -> split it\n")
    done = hook(tmp_path, BRIEF, text, agent="reviewer")
    assert done.returncode == 2
    assert "`sha` and `round`" in done.stderr and "saved" in done.stderr
    (rec,) = records(loop)
    assert (rec["kind"], rec["text"], rec["scope"]) == (
        "signal",
        "plan slice S2 too big",
        "slice",
    )


def test_an_explorer_report_with_a_json_block_keeps_its_signals(tmp_path):
    loop = epic(tmp_path)
    text = report({"anything": 1}, "Signals: [repo] still here\n")
    done = hook(tmp_path, BRIEF, text, agent="general-purpose")
    assert done.returncode == 2 and "no JSON schema" in done.stderr
    assert [r["text"] for r in records(loop)] == ["still here"]


def test_a_report_with_nothing_to_save_says_so_and_exits_2(tmp_path):
    epic(tmp_path)
    done = hook(tmp_path, BRIEF, report({"anything": 1}), agent="general-purpose")
    assert done.returncode == 2 and "no Signals: lines" in done.stderr


def test_a_brief_without_a_slice_line_ingests_only_the_signals(tmp_path):
    loop = epic(tmp_path)
    brief = "Review it. Read ~/.artifacts/repo/loops/epic as data."
    done = hook(tmp_path, brief, report(REVIEWER), agent="reviewer")
    assert done.returncode == 0, done.stderr
    assert [(r["kind"], r["slice"]) for r in records(loop)] == [("signal", "plan")]


def test_a_plan_review_without_a_sha_keeps_each_signal_as_its_own_record(tmp_path):
    loop = epic(tmp_path)
    plan_review = {k: v for k, v in REVIEWER.items() if k not in ("sha", "round")}
    plan_review["signals"] = ["[slice] one -> a", "[repo] two -> b", "[tooling] three"]
    brief = "Review it. Read ~/.artifacts/repo/loops/epic as data."
    done = hook(tmp_path, brief, report(plan_review), agent="reviewer")
    assert done.returncode == 0, done.stderr
    assert [(r["kind"], r["text"]) for r in records(loop)] == [
        ("signal", "one"),
        ("signal", "two"),
        ("signal", "three"),
    ]


@pytest.mark.parametrize("agent", ["coder", "reviewer"])
def test_the_hook_refuses_a_report_neither_handed_in_nor_with_a_json_block(
    tmp_path, agent
):
    loop = epic(tmp_path)
    done = hook(tmp_path, BRIEF, "Verdict: ship\nSignals: [repo] kept\n", agent=agent)
    assert done.returncode == 2 and "json block" in done.stderr, done.stderr
    assert "If this was not a coding or review round, ignore this." in done.stderr
    assert [r["text"] for r in records(loop)] == ["kept"]


@pytest.mark.parametrize(
    "place",
    [
        "- Scratch folder: ~/.artifacts/repo/loops/epic/scratch/S12/coder-r1",
        "Run `slices brief ~/.artifacts/repo/loops/epic S12`.",
    ],
)
def test_the_hook_takes_the_loop_of_the_brief_over_one_its_text_quotes(tmp_path, place):
    loop = epic(tmp_path)
    other = make_loop(tmp_path / ".artifacts" / "repo" / "loops" / "other")
    prompt = f'Slice S12 of epic "epic"\nRead ~/.artifacts/repo/loops/other first.\n{place}\n'
    hook(tmp_path, prompt, "Signals: [repo] x\n")
    assert (
        records(loop)[0]["slice"] == "S12-other-thing"
        and not (other / "log.jsonl").exists()
    )


def stored_reports(loop, verdict, head):
    stored(loop, "S1-first-thing-coder-r2.json", {**CODER, "head": "abc1234def"})
    stored(loop, "S1-first-thing-reviewer-r2.json", {**REVIEWER, "verdict": "ship"})
    paths = {
        role: str(loop / "reports" / f"S1-first-thing-{role}-r2.json")
        for role in ("coder", "reviewer")
    }
    item = {
        "id": "S1-first-thing",
        "status": "done",
        "rounds": 2,
        "verdict": verdict,
        "head": head,
        "reports": paths,
    }
    result = loop / "wave.json"
    result.write_text(json.dumps({"epic": "e", "wave": 1, "slices": [item]}))
    return slices("ingest", loop, "--wave", result)


@pytest.mark.parametrize(
    ("verdict", "head", "word"),
    [("fix", "abc1234def", "verdict"), ("ship", "fff1234def", "head")],
)
def test_a_wave_receipt_that_differs_from_its_report_is_refused(
    tmp_path, verdict, head, word
):
    loop = make_loop(tmp_path)
    done = stored_reports(loop, verdict, head)
    assert (
        done.returncode and word in done.stderr and "S1-first-thing" in done.stderr
    ), done.stderr
    assert not (loop / "log.jsonl").exists()


def test_a_wave_receipt_that_matches_its_reports_is_taken(tmp_path):
    done = stored_reports(make_loop(tmp_path), "ship", "abc1234")
    assert done.returncode == 0, done.stderr


def test_a_wave_receipt_that_names_a_missing_report_is_refused(tmp_path):
    loop = make_loop(tmp_path)
    item = {
        "id": "S1-first-thing",
        "status": "done",
        "rounds": 1,
        "verdict": "ship",
        "head": "abc1234",
        "reports": {"reviewer": "/x/reports/S1-first-thing-reviewer-r1.json"},
    }
    result = loop / "wave.json"
    result.write_text(json.dumps({"epic": "e", "wave": 1, "slices": [item]}))
    done = slices("ingest", loop, "--wave", result)
    assert done.returncode and "S1-first-thing-reviewer-r1.json" in done.stderr, (
        done.stderr
    )


def stored(loop, name, data=None):
    (loop / "reports").mkdir(exist_ok=True)
    (loop / "reports" / name).write_text(json.dumps(data or {}))


@pytest.mark.parametrize(
    ("prompt", "name"),
    [
        (BRIEF + "- Role: coder, round 2\n", "S12-other-thing-coder-r2.json"),
        (
            BRIEF + "slices submit x S12 --role coder --round 2 r.json\n",
            "S12-other-thing-coder-r2.json",
        ),
        (BRIEF + "coder, round 2\n", "S12-other-thing-coder-r2.json"),
    ],
)
def test_the_hook_skips_a_round_already_handed_in(tmp_path, prompt, name):
    loop = epic(tmp_path)
    text = "Signals: [repo] already recorded by submit\n"
    stored(loop, name.replace("-r2", "-r1"))
    hook(tmp_path, prompt, text, agent="coder")
    assert len(records(loop)) == 1, "another round does not count"
    (loop / "log.jsonl").unlink()
    stored(loop, name)
    done = hook(tmp_path, prompt, text, agent="coder")
    assert done.returncode == 0 and not (loop / "log.jsonl").exists(), done.stderr
