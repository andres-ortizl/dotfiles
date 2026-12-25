import os
import signal
import subprocess
import time
from contextlib import suppress
from pathlib import Path

from slices.domain.checks import Outcome
from slices.domain.redaction import Redactor

TIMEOUT = 1200


class Bash:
    """Runs a command as a person would type it; `cmd | tail` fails when `cmd` does.

    The agent reads parts of the output, so the secrets are taken out here.
    """

    def __init__(self, redactor: Redactor, timeout: float = TIMEOUT) -> None:
        self.redactor = redactor
        self.timeout = timeout
        self.running: set[int] = set()

    def run(self, command: str, folder: Path) -> Outcome:
        start = time.monotonic()
        # Its own group, because it can start others and leave them behind.
        with subprocess.Popen(
            ["bash", "-o", "pipefail", "-c", command],
            cwd=folder,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        ) as process:
            self.running.add(process.pid)
            try:
                output, _ = process.communicate(timeout=self.timeout)
                exit = process.returncode
            except subprocess.TimeoutExpired:
                stop_group(process.pid)
                output, _ = process.communicate()
                exit = None
            finally:
                self.running.discard(process.pid)
                stop_group(process.pid)
        seconds = time.monotonic() - start
        text = self.redactor.text(output.decode(errors="replace"))
        return Outcome(exit, text, seconds)

    def stop(self) -> None:
        """End what the other threads run."""
        for leader in list(self.running):
            stop_group(leader)


def stop_group(leader: int) -> None:
    # macOS answers "not permitted" when only the dead leader is left.
    with suppress(ProcessLookupError, PermissionError):
        os.killpg(leader, signal.SIGKILL)
