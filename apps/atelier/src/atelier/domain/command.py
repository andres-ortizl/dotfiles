from dataclasses import dataclass


@dataclass(frozen=True)
class CommandRun:
    """A shell command of an agent, whatever harness ran it.

    `agent` is any name that stays the same while it works. `exit` is None when nobody knows how it
    ended. `task` is the harness's name for a command in the background, and `output_file` is where
    that command writes.
    """

    agent: str
    command: str
    cwd: str
    exit: int | None = None
    seconds: float | None = None
    output: str = ""
    task: str | None = None
    output_file: str | None = None
    running: bool = False
