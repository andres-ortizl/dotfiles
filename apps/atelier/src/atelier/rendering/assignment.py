"""The text that an agent gets for one round of a slice."""

import shlex
from collections.abc import Iterable
from importlib.resources import files
from string import Template

from atelier.domain.assignment import assignment_line
from atelier.domain.events import Actor, DecisionMade
from atelier.domain.report import CoderReport, Finding, ReviewerReport, Verdict
from atelier.usecases.assign import Work

# `Merge`, `Ends in` and `Ticket` are for who runs the loop; the others have their own section.
NOT_NOTES = {"Goal", "Constraints", "Acceptance", "Merge", "Ends in", "Ticket"}


def assignment_text(work: Work) -> str:
    role = work.assignment.role
    template = files("atelier.prompts").joinpath(f"{role}.md").read_text("utf-8")
    report = work.scratch / f"{role}-r{work.assignment.round}.json"
    submit = ["atelier", "submit", work.assignment.loop, work.slice.id, str(report)]
    return Template(template).substitute(
        line=assignment_line(work.assignment),
        title=f"{work.slice.id}: {work.slice.name}",
        facts="\n\n".join(facts(work)),
        steps="\n".join(
            f"{number}. {step}" for number, step in enumerate(steps(work), 1)
        ),
        report=report,
        submit=shlex.join(submit),
    )


def facts(work: Work) -> Iterable[str]:
    yield section("Goal", work.slice.text("Goal"))
    rules = [work.slice.text("Constraints"), "- Do not push."]
    yield section("Constraints", "\n".join(filter(None, rules)))
    if work.locked:
        yield section("Locked decisions", work.locked)
    if work.choices:
        said = (choice(mine, other) for mine, other in work.choices)
        yield section("Decisions of the user", bullets(said))
    if work.stopped and (stop := work.stopped.stop):
        why = [f"The decision: {stop.gate}", f"Why: {stop.reason}"]
        why.append(f"Done until then: {work.stopped.summary}")
        yield section("Where an earlier coder stopped", bullets(why))
    if work.review and work.review.findings and not is_passed(work.review):
        to = "fix" if work.assignment.role is Actor.CODER else "see fixed"
        found = "\n\n".join(
            finding(number, item) for number, item in enumerate(work.review.findings, 1)
        )
        yield section(f"Findings to {to}", found)
    if work.coder:
        yield section("What the coder says", coder(work.coder))
    notes = [
        f"- {name}: {indent(work.slice.text(name))}"
        for name in work.slice.fields
        if name not in NOT_NOTES and work.slice.text(name)
    ]
    if notes:
        yield section("Notes of the plan", "\n".join(notes))
    yield section("Checks", bullets(map(str, work.slice.checks)))
    yield section("Place", "\n".join(place(work)))


def steps(work: Work) -> Iterable[str]:
    base, head = work.issued.base, work.issued.head
    if work.assignment.role is Actor.REVIEWER:
        yield f"Read the diff: `git diff {base} {head}`. Read the code that it touches too."
        if work.review and not is_passed(work.review):
            yield (
                "Make sure that each finding above is fixed, with the case that showed it."
                " When the coder could not reproduce one, prove it with a case or drop it."
            )
            yield (
                f"Then review what changed since that review: `git diff {work.review.head} {head}`."
                " Name a late finding in `notices`."
            )
        else:
            yield "Look for inputs and situations that give a wrong result, and try them."
        yield "Do not change the worktree. To break the code on purpose, make your own copy with `git worktree add --detach` and remove it."
        return
    if work.stopped:
        yield "The user has answered since the stop. Look at the commits that are there and go on from them."
    if work.review and is_passed(work.review):
        yield "The last review passed. Fix only what the message that came with this assignment asks."
    elif work.review:
        yield (
            "Reproduce each finding above, then fix it, the P2 ones too when the fix is small."
            " When you cannot reproduce one, change nothing for it and say in `not_checked`"
            " what you ran."
        )
    else:
        yield "Do the goal, and only that. For each new behaviour, write the test first and keep how it failed."
    yield "Run only the tests of what you change; `submit` runs the checks."
    yield (
        "Commit the files by name, with a command of its own, after you saw those tests pass."
        " The worktree must be clean, and `head` is that commit."
    )


def place(work: Work) -> Iterable[str]:
    where = (
        " (you are in it, so do not `cd`)"
        if work.is_here
        else " (you are not in it: run your commands there and edit its files)"
    )
    yield f"- Worktree: {work.issued.worktree}{where}"
    if work.issued.branch:
        yield f"- Branch: {work.issued.branch}"
    yield f"- Base: {work.issued.base}"
    if work.issued.head:
        yield f"- Head: {work.issued.head}"
    yield f"- Scratch files: {work.scratch}"


def coder(report: CoderReport) -> str:
    lines = [f"- Summary: {report.summary}", f"- Not checked: {report.not_checked}"]
    lines += [
        f"- Decision: {item.chosen}, over {item.over}, because {item.why}"
        for item in report.decisions
    ]
    lines += [
        f"- New test {proof.file}: seen to fail "
        + (f"with this change: {proof.change}" if proof.change else "before the work")
        for proof in report.tests
    ]
    lines += [
        f"- Paid check {check.id}: {check.evidence}" for check in report.paid_checks
    ]
    return "\n".join(map(indent, lines))


def finding(number: int, item: Finding) -> str:
    return "\n".join(
        (
            f"### {number}. [{item.severity}] {one_line(item.title)}",
            "",
            f"- Where: {one_line(item.location)}",
            f"- What it is: {indent(item.what)}",
            f"- Problem: {indent(item.problem)}",
            f"- If we leave it: {indent(item.consequence)}",
            f"- Proposed fix: {indent(item.fix)}",
        )
    )


def choice(data: DecisionMade, other: DecisionMade | None) -> str:
    text = decision(data)
    return f"{text} (about this proposal: {decision(other)})" if other else text


def decision(data: DecisionMade) -> str:
    return f"{data.chosen}, because {data.why}" if data.why else data.chosen


def is_passed(review: ReviewerReport) -> bool:
    return review.verdict is Verdict.SHIP


def section(title: str, text: str) -> str:
    return f"## {title}\n\n{text}"


def bullets(items: Iterable[str]) -> str:
    return "\n".join(f"- {indent(item)}" for item in items)


def one_line(text: str) -> str:
    return " ".join(text.split())


def indent(text: str) -> str:
    return text.replace("\n", "\n  ")
