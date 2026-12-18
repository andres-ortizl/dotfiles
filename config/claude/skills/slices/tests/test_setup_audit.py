"""setup-audit counts the open signals of every loop: records for a migrated loop, bullets for an older one."""

import importlib.util
from pathlib import Path

from test_log import make_loop, record

SCAN = Path(__file__).resolve().parents[2] / "setup-audit" / "scan.py"


def load_scan(home, monkeypatch):
    monkeypatch.setenv("HOME", str(home))
    spec = importlib.util.spec_from_file_location("scan", SCAN)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_open_signals_reads_records_and_falls_back_to_signals_md(tmp_path, monkeypatch):
    loops = tmp_path / ".artifacts" / "repo" / "loops"
    new = make_loop(loops / "new")
    for text in ("a", "b", "c"):
        record(new, "signal", "--slice", "S1", f"text={text}", "scope=repo")
    record(new, "outcome", "closes=L1", "result=used")
    old = loops / "old"
    old.mkdir()
    (old / "signals.md").write_text("- one\n- two [used]\n")
    got = load_scan(tmp_path, monkeypatch).open_signals()
    assert got == [
        "repo/loops/new: 2 of 3 without outcome",
        "repo/loops/old: 1 of 2 without outcome",
    ]
