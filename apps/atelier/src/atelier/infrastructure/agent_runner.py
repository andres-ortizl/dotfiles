import shlex
from pathlib import Path

from atelier.domain.agents import AgentChoice
from atelier.domain.assignment import Assignment
from atelier.domain.checks import Outcome
from atelier.domain.errors import AtelierError
from atelier.domain.events import Actor
from atelier.infrastructure.harnesses import HARNESSES
from atelier.infrastructure.shell import Bash
from atelier.ports import Harness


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
            raise AtelierError(
                f"{choice.harness} has no role {role}: {path} is not there; run `atelier install`"
            )

    def run(self, choice: AgentChoice, assignment: Assignment, folder: Path) -> Outcome:
        ask = ["atelier", "assignment", assignment.loop, assignment.slice]
        prompt = f"Run `{shlex.join([*ask, '--role', assignment.role])}` and do what it prints."
        command = harness_of(choice).command(assignment.role, choice.model, prompt)
        typed = [self.login, "-ic", shlex.join(command)]
        return self.shell.run(shlex.join(typed), folder)

    def stop(self) -> None:
        self.shell.stop()


def harness_of(choice: AgentChoice) -> Harness:
    if harness := HARNESSES.get(choice.harness):
        return harness
    raise AtelierError(f"no harness {choice.harness}; there are {', '.join(HARNESSES)}")
