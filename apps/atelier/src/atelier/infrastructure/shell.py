import os
import signal
import subprocess
import time
from contextlib import suppress
from pathlib import Path
from threading import Lock

from atelier.domain.checks import Outcome
from atelier.domain.errors import AtelierError
from atelier.domain.redaction import Redactor

# An agent waits 10 minutes for a command, so what we start must end before.
TIMEOUT = 540


class Bash:
    """Runs a command as a person would type it; `cmd | tail` fails when `cmd` does.

    The agent reads parts of the output, so the secrets are taken out here.
    """

    def __init__(self, redactor: Redactor, timeout: float = TIMEOUT) -> None:
        self.redactor = redactor
        self.timeout = timeout
        self.running: set[int] = set()
        self.stopped = False
        self.lock = Lock()

    def run(self, command: str, folder: Path) -> Outcome:
        start = time.monotonic()
        # Its own group, because it can start others and leave them behind.
        with self.lock:
            self.check_stopped()
            started = subprocess.Popen(
                ["bash", "-o", "pipefail", "-c", command],
                cwd=folder,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            self.running.add(started.pid)
        with started as process:
            try:
                output, _ = process.communicate(timeout=self.timeout)
                exit = process.returncode
            except subprocess.TimeoutExpired:
                stop_group(process.pid)
                output, _ = process.communicate()
                exit = None
            finally:
                with self.lock:
                    self.running.discard(process.pid)
                stop_group(process.pid)
        self.check_stopped()
        seconds = time.monotonic() - start
        text = self.redactor.text(output.decode(errors="replace"))
        return Outcome(exit, text, seconds)

    def stop(self) -> None:
        """End what the other threads run, and start nothing more."""
        with self.lock:
            self.stopped = True
            for leader in self.running:
                stop_group(leader)

    def check_stopped(self) -> None:
        if self.stopped:
            raise AtelierError("the run was stopped")


def stop_group(leader: int) -> None:
    # macOS answers "not permitted" when only the dead leader is left.
    with suppress(ProcessLookupError, PermissionError):
        os.killpg(leader, signal.SIGKILL)
