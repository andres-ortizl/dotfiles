"""What a coder and a reviewer hand in. The results of the checks are not here: `submit` runs them."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import ClassVar

from atelier.domain.events import Scope, Text

TEST_FILE = re.compile(
    r"(^|/)test_[^/]+\.py$|_test\.(py|go|rs)$|\.(test|spec)\.[cm]?[jt]sx?$"
)


class Verdict(StrEnum):
    SHIP = "ship"
    FIX = "fix"


class Severity(StrEnum):
    BLOCKS = "P0"
    MUST_FIX = "P1"
    SHOULD_FIX = "P2"


@dataclass(frozen=True)
class Strict(Text):
    """A field that we do not know is an error, not something to ignore."""

    __pydantic_config__: ClassVar = {"extra": "forbid"}


@dataclass(frozen=True)
class Decision(Strict):
    chosen: str
    over: str
    why: str
    revert: str


@dataclass(frozen=True)
class Notice(Strict):
    text: str
    scope: Scope
    fix: str | None = None


@dataclass(frozen=True)
class Stop(Strict):
    gate: str
    reason: str


@dataclass(frozen=True)
class Proof(Strict):
    """How a new test failed: before the change (`change` is null), or with that change to the code."""

    file: str
    output: str
    change: str | None = None


@dataclass(frozen=True)
class HandCheck(Strict):
    """The result of a paid check, which `submit` does not run again."""

    id: str
    passed: bool
    evidence: str


@dataclass(frozen=True)
class CoderReport(Strict):
    summary: str
    not_checked: str
    head: str | None = None
    stop: Stop | None = None
    tests: tuple[Proof, ...] = ()
    paid_checks: tuple[HandCheck, ...] = ()
    decisions: tuple[Decision, ...] = ()
    notices: tuple[Notice, ...] = ()


@dataclass(frozen=True)
class Finding(Strict):
    severity: Severity
    title: str
    location: str
    what: str
    problem: str
    consequence: str
    fix: str


@dataclass(frozen=True)
class Probe(Strict):
    """An input that the reviewer tried on something the change touches."""

    target: str
    input: str
    result: str


@dataclass(frozen=True)
class Rules(Strict):
    """A file of rules that the reviewer read, and what came out of it."""

    file: str
    result: str


@dataclass(frozen=True)
class ReviewerReport(Strict):
    head: str
    verdict: Verdict
    not_checked: str
    findings: tuple[Finding, ...] = ()
    probes: tuple[Probe, ...] = ()
    rules: tuple[Rules, ...] = ()
    notices: tuple[Notice, ...] = ()

    def count(self, severity: Severity) -> int:
        return sum(finding.severity is severity for finding in self.findings)


Report = CoderReport | ReviewerReport


def coder_problems(report: CoderReport, paid: Sequence[str]) -> list[str]:
    if report.stop:
        return []
    problems = [] if report.head else ["head: name the commit, or fill `stop`"]
    given = {check.id: check.passed for check in report.paid_checks}
    for check_id in paid:
        if check_id not in given:
            problems.append(
                f"paid_checks: {check_id} is paid; run it once and give its result"
            )
        elif not given[check_id]:
            problems.append(
                f"paid_checks: {check_id} did not pass; fix it, or fill `stop`"
            )
    return problems


def unproven_tests(reports: Sequence[CoderReport], added: Sequence[str]) -> list[str]:
    """Each new test needs its proof once, in any round."""
    proven = {
        proof.file.partition("::")[0].removeprefix("./")
        for report in reports
        for proof in report.tests
    }
    return [
        f"tests: {path} is new; show how it failed before the change, or with a change to the code"
        for path in added
        if TEST_FILE.search(path) and path not in proven
    ]


def reviewer_problems(report: ReviewerReport, round: int) -> list[str]:
    must_fix = report.count(Severity.BLOCKS) + report.count(Severity.MUST_FIX)
    problems = []
    if report.verdict is Verdict.SHIP and must_fix:
        problems.append("verdict: `ship` leaves no P0 or P1 open; say `fix`")
    if report.verdict is Verdict.FIX and not must_fix:
        problems.append("verdict: `fix` needs a P0 or P1; with only P2, say `ship`")
    if round == 1 and not report.probes:
        problems.append("probes: name at least one input that you tried yourself")
    return problems
