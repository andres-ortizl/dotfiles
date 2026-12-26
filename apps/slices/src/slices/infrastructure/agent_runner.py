import shlex
from pathlib import Path

from atelier.harnesses import HARNESSES
from atelier.ports import Harness

from slices.domain.agents import AgentChoice
from slices.domain.assignment import Assignment
from slices.domain.checks import Outcome
from slices.domain.errors import SlicesError
from slices.domain.events import Actor
from slices.infrastructure.shell import Bash


class ProgramRunner:
    """Starts the program of a harness, which works alone until it ends.

    `login` is the shell of the user: their functions there give each program its keys.
    """

    def __init__(self, shell: Bash, login: str) -> None:
        self.shell = shell
        self.login = login

    def check(self, role: Actor, choice: AgentChoice) -> None:
        harness = harness_of(choice)
        path = Path.home() / harness.roles / f"{role}.md"
        if not path.is_file():
            raise SlicesError(
                f"{choice.harness} has no role {role}: {path} is not there; run `atelier install`"
            )

    def run(self, choice: AgentChoice, assignment: Assignment, folder: Path) -> Outcome:
        ask = ["slices", "assignment", assignment.loop, assignment.slice]
        prompt = f"Run `{shlex.join([*ask, '--role', assignment.role])}` and do what it prints."
        command = harness_of(choice).command(assignment.role, choice.model, prompt)
        typed = [self.login, "-ic", shlex.join(command)]
        return self.shell.run(shlex.join(typed), folder)

    def stop(self) -> None:
        self.shell.stop()


def harness_of(choice: AgentChoice) -> Harness:
    if harness := HARNESSES.get(choice.harness):
        return harness
    raise SlicesError(f"no harness {choice.harness}; there are {', '.join(HARNESSES)}")
