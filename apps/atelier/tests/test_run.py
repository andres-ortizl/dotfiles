"""Agents in turn, with the desk of test_work and agents that hand in what the test says."""

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest
from test_work import DONE, FINDING, PLAN, SHIP, Desk

from atelier.domain.agents import AgentChoice, choose_agent, parse_agents
from atelier.domain.assignment import Assignment
from atelier.domain.checks import Outcome
from atelier.domain.errors import AtelierError
from atelier.domain.events import Actor, AssignmentIssued, DecisionMade, LoopStarted
from atelier.domain.redaction import Redactor
from atelier.domain.report import CoderReport, Stop, Verdict
from atelier.infrastructure.agent_runner import ProgramRunner
from atelier.infrastructure.shell import Bash
from atelier.usecases.run import Run, run_slices

FIX = replace(SHIP, verdict=Verdict.FIX, findings=(FINDING,))


@dataclass
class MemoryRunner:
    """Each agent hands in the next report; None is an agent that ends without one."""

    desk: Desk
    reports: list
    ran: list[str] = field(default_factory=list)

    def run(self, choice: AgentChoice, assignment: Assignment, folder: Path) -> Outcome:
        self.ran.append(f"{assignment.role} {assignment.round} {choice} {folder}")
        if report := self.reports.pop(0):
            self.desk.repository.heads[str(folder)] = "h1"
            self.desk.submit(report, slice=assignment.slice)
        return Outcome(0, "bye", 1)

    def check(self, role: Actor, choice: AgentChoice) -> None:
        if choice.harness == "missing":
            raise AtelierError("no harness missing")

    def stop(self) -> None:
        self.reports.clear()


@pytest.fixture
def desk(loop_path, now) -> Desk:
    desk = Desk(loop_path, now)
    agents = "**Agents:** coder = `pi:openai/gpt:high`\n\n"
    (loop_path / "plan.md").write_text(agents + PLAN)
    desk.record(LoopStarted("yes"))
    desk.rehearse("S1")
    desk.rehearse("S2")
    return desk


def run(desk: Desk, reports: list, *names: str):
    runner = MemoryRunner(desk, reports)
    said: list[str] = []
    problems = run_slices(
        names,
        Run(
            Path("/tree"),
            desk.loops,
            desk.repository,
            runner,
            desk.clock,
            said.append,
            {Actor.CODER: "opencode", Actor.REVIEWER: "claude:opus"},
        ),
    )
    return runner.ran, said[-1] if said else "", problems


def test_the_agents_take_turns_until_the_slice_passes(desk):
    ran, last, problems = run(desk, [DONE, FIX, DONE, SHIP])
    assert ran == [
        "coder 1 pi:openai/gpt:high /tree",
        "reviewer 1 claude:opus /tree",
        "coder 2 pi:openai/gpt:high /tree",
        "reviewer 2 claude:opus /tree",
    ]
    assert (last, problems) == ("S1-first: record slice.finished", [])
    assert (desk.loops.path / "scratch/S1-first/coder-r1.log").read_text() == "bye"


def test_a_stop_ends_the_run_and_the_answer_lets_it_go_on(desk):
    ran, last, _ = run(desk, [CoderReport("Half", "all", stop=Stop("a", "b"))])
    assert len(ran) == 1 and "stopped for the user" in last
    with pytest.raises(AtelierError, match="no slice can start now"):
        run(desk, [])
    desk.record(DecisionMade("go on"), slice="S1")
    assert len(run(desk, [DONE, SHIP])[0]) == 2


def test_an_agent_that_hands_nothing_in_ends_the_run_and_can_be_started_again(desk):
    ran, _, (problem,) = run(desk, [None], "S1")
    assert len(ran) == 1
    assert "the coder of round 1 ended without a report (exit 0)" in problem
    with pytest.raises(AtelierError, match="Name a slice to start its agent again"):
        run(desk, [])
    run(desk, [DONE, SHIP], "S1")
    assert len(desk.events(AssignmentIssued)) == 2


def test_two_runs_do_not_take_the_same_slice(desk):
    with desk.loops.one_run("S1-first"):
        ran, _, problems = run(desk, [], "S1")
    assert (ran, problems) == ([], ["S1-first: another `atelier run` works on it"])


def test_an_agent_that_cannot_start_stops_the_run_before_any_work(desk):
    plan = desk.loops.path / "plan.md"
    plan.write_text(plan.read_text().replace("`pi:openai/gpt:high`", "missing"))
    with pytest.raises(AtelierError, match="no harness missing"):
        run(desk, [], "S1")
    assert desk.events(AssignmentIssued) == []


def test_a_slice_that_cannot_start_does_not_stop_the_others(desk):
    plan = desk.loops.path / "plan.md"
    plan.write_text(plan.read_text().replace("check three", "check four"))
    ran, _, problems = run(desk, [DONE, SHIP], "S1", "S2")
    assert [line[-5:] for line in ran] == ["/made", "/made"]
    (problem,) = problems
    assert problem.startswith("S2-second: the checks of S2-second are not rehearsed")


def test_the_plan_comes_before_the_repository_and_that_before_claude():
    plan, repository = parse_agents("coder = pi"), parse_agents("coder=x, reviewer=y:z")
    assert choose_agent(Actor.CODER, plan, repository) == AgentChoice("pi")
    assert choose_agent(Actor.REVIEWER, plan, repository) == AgentChoice("y", "z")
    assert choose_agent(Actor.CODER, {}, {}) == AgentChoice("claude")
    with pytest.raises(AtelierError, match="'explorer = pi' is not an agent"):
        parse_agents("explorer = pi")


def test_the_program_of_a_harness_starts_in_the_shell_of_the_user(
    tmp_path, monkeypatch
):
    program = tmp_path / "claude"
    program.write_text('#!/bin/sh\npwd\nfor a in "$@"; do echo "<$a>"; done\n')
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    monkeypatch.setenv("HOME", str(tmp_path))
    runner = ProgramRunner(Bash(Redactor()), "bash")
    work = Assignment("/a loop", "S1-a", Actor.CODER, 1)
    output = runner.run(AgentChoice("claude", "opus"), work, tmp_path).output
    assert "<Run `atelier assignment '/a loop' S1-a --role coder` and do" in output
    assert str(tmp_path) in output and "<--agent>\n<coder>\n<--model>\n<opus>" in output
    with pytest.raises(AtelierError, match="no harness other; there are claude"):
        runner.check(Actor.CODER, AgentChoice("other"))
    with pytest.raises(AtelierError, match="pi has no role coder"):
        runner.check(Actor.CODER, AgentChoice("pi"))


def test_after_a_stop_no_agent_runs_and_no_other_starts(tmp_path):
    shell = Bash(Redactor())
    with ThreadPoolExecutor() as pool:
        first = pool.submit(shell.run, "sleep 30", tmp_path)
        while not shell.running:
            time.sleep(0.005)
        shell.stop()
        with pytest.raises(AtelierError, match="was stopped"):
            first.result(timeout=5)
    with pytest.raises(AtelierError, match="was stopped"):
        shell.run("touch started", tmp_path)
    assert not (tmp_path / "started").exists()
