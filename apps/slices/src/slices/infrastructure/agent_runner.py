import shlex
from pathlib import Path

from atelier.programs import PROGRAMS

from slices.domain.agents import AgentChoice
from slices.domain.assignment import Assignment
from slices.domain.checks import Outcome
from slices.domain.errors import SlicesError
from slices.infrastructure.shell import Bash


class ProgramRunner:
    """Starts the program of a harness, which works alone until it ends.

    `login` is the shell of the user: their functions there give each program its keys.
    """

    def __init__(self, shell: Bash, login: str) -> None:
        self.shell = shell
        self.login = login

    def run(self, choice: AgentChoice, assignment: Assignment, folder: Path) -> Outcome:
        program = PROGRAMS.get(choice.harness)
        if not program:
            raise SlicesError(
                f"no harness {choice.harness}; there are {', '.join(PROGRAMS)}"
            )
        ask = ["slices", "assignment", assignment.loop, assignment.slice]
        prompt = f"Run `{shlex.join([*ask, '--role', assignment.role])}` and do what it prints."
        command = program.command(assignment.role, choice.model, prompt)
        typed = [self.login, "-ic", shlex.join(command)]
        return self.shell.run(shlex.join(typed), folder)

    def stop(self) -> None:
        self.shell.stop()
