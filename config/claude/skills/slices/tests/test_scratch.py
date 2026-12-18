import subprocess

from conftest import SLICES


def scratch(*args):
    return subprocess.run(
        [str(SLICES), "scratch", *args], capture_output=True, text=True
    )


def test_creates_and_prints_the_role_round_folder(tmp_path):
    done = scratch(str(tmp_path), "S3", "--role", "coder", "--round", "2")
    folder = tmp_path / "scratch" / "S3" / "coder-r2"
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == str(folder)
    assert folder.is_dir()


def test_role_and_round_are_optional(tmp_path):
    assert scratch(str(tmp_path), "S3").stdout.strip() == str(
        tmp_path / "scratch" / "S3"
    )
    assert scratch(str(tmp_path), "S3", "--role", "reviewer").stdout.strip() == str(
        tmp_path / "scratch" / "S3" / "reviewer"
    )
    assert scratch(str(tmp_path), "S3", "--round", "1").stdout.strip() == str(
        tmp_path / "scratch" / "S3" / "r1"
    )


def test_repeat_call_keeps_existing_files(tmp_path):
    folder = scratch(
        str(tmp_path), "S3", "--role", "coder", "--round", "1"
    ).stdout.strip()
    (tmp_path / "scratch" / "S3" / "coder-r1" / "run.sh").write_text("x")
    assert (
        scratch(str(tmp_path), "S3", "--role", "coder", "--round", "1").stdout.strip()
        == folder
    )
    assert (tmp_path / "scratch" / "S3" / "coder-r1" / "run.sh").read_text() == "x"


def test_clean_removes_only_that_slice(tmp_path):
    scratch(str(tmp_path), "S3", "--role", "coder", "--round", "1")
    scratch(str(tmp_path), "S4", "--role", "coder", "--round", "1")
    done = scratch(str(tmp_path), "S3", "--clean")
    assert done.returncode == 0, done.stderr
    assert not (tmp_path / "scratch" / "S3").exists()
    assert (tmp_path / "scratch" / "S4" / "coder-r1").is_dir()


def test_clean_of_a_missing_folder_succeeds(tmp_path):
    assert scratch(str(tmp_path), "S3", "--clean").returncode == 0


def test_a_slice_id_that_escapes_the_folder_is_refused(tmp_path):
    for bad in ("../x", "a/b", ".."):
        done = scratch(str(tmp_path), bad)
        assert done.returncode == 1 and "Traceback" not in done.stderr
    assert not (tmp_path / "scratch").exists()


def test_a_missing_loop_folder_is_refused(tmp_path):
    done = scratch(str(tmp_path / "nope"), "S3")
    assert done.returncode == 1 and "no loop folder" in done.stderr
