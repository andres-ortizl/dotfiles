"""`slices status --html`: a self-contained page built from the same data as `--json`."""

from test_log import record
from test_loop_status import LOOP, loop_dir


def html_page(fake, tmp_path, text=LOOP):
    out = tmp_path / "page" / "status.html"
    done = fake.run("status", loop_dir(tmp_path, text), "--html", str(out))
    assert done.returncode == 0, done.stderr
    assert str(out) in done.stdout
    return out.read_text()


def test_page_lists_every_slice_every_open_pr_and_each_blocker_kind(fake, tmp_path):
    fake.pr(1, threads=2)
    page = html_page(fake, tmp_path)
    for slice_id in ("S1-first-thing", "S12-other-thing", "S13-third-thing"):
        assert slice_id in page
    assert 'href="https://github.com/o/r/pull/1"' in page
    assert "open_threads" in page
    assert "pr_missing" in page


def test_goal_markup_is_escaped(fake, tmp_path):
    fake.pr(1)
    page = html_page(
        fake, tmp_path, LOOP.replace("| one |", "| <script>alert(1)</script> |")
    )
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_html_and_json_together_are_refused(fake, tmp_path):
    fake.pr(1)
    done = fake.run(
        "status", "--json", "--html", str(tmp_path / "x.html"), loop_dir(tmp_path)
    )
    assert done.returncode != 0
    assert "--html" in done.stderr and "--json" in done.stderr
    assert not (tmp_path / "x.html").exists()


def test_summary_counts_the_loop_follow_ups_and_hides_absent_counts(fake, tmp_path):
    fake.pr(1)
    loop = loop_dir(tmp_path)
    record(loop, "followup", "--slice", "S1", "finding=f", "location=x.py")
    out = tmp_path / "loop.html"
    assert fake.run("status", loop, "--html", str(out)).returncode == 0
    assert "Follow-ups open: 1." in out.read_text()
    out = tmp_path / "prs.html"
    done = fake.run("status", "https://github.com/o/r/pull/1", "--html", str(out))
    assert done.returncode == 0, done.stderr
    assert "None" not in out.read_text()
