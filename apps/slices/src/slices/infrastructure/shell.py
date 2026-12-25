import os
import signal
import subprocess
import time
from pathlib import Path

from slices.domain.checks import Outcome

TIMEOUT = 1200


class Bash:
    """Runs a command as a person would type it; `cmd | tail` fails when `cmd` does."""

    def __init__(self, timeout: float = TIMEOUT) -> None:
        self.timeout = timeout

    def run(self, command: str, folder: Path) -> Outcome:
        start = time.monotonic()
        # Its own group: a command that takes too long can have started others.
        with subprocess.Popen(
            ["bash", "-o", "pipefail", "-c", command],
            cwd=folder,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        ) as process:
            try:
                output, _ = process.communicate(timeout=self.timeout)
                exit = process.returncode
            except BaseException as error:
                os.killpg(process.pid, signal.SIGKILL)
                output, _ = process.communicate()
                if not isinstance(error, subprocess.TimeoutExpired):
                    raise
                exit = None
        seconds = time.monotonic() - start
        return Outcome(exit, output.decode(errors="replace"), seconds)
