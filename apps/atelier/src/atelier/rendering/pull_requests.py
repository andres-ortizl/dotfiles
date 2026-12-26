"""How an assessment looks as JSON, as plain lines, as a terminal table and as a page."""

import os
import sys
from collections.abc import Sequence
from html import escape
from typing import Any

from rich.console import Console
from rich.table import Table

from atelier.domain.pull_request import Assessment, CheckOutcome, Finding, State
from atelier.rendering.kit import document, empty, named, paragraph, section, table

COLUMNS = (
    "PR",
    "State",
    "Base",
    "Head",
    "CI",
    "Greptile",
    "Threads",
    "Mergeable",
    "Behind",
    "Ready",
)


def finding_json(finding: Finding) -> dict[str, Any]:
    return {"kind": finding.kind, "detail": finding.detail, **finding.data}


def assessment_json(assessment: Assessment) -> dict[str, Any]:
    pr = assessment.pull_request
    return {
        "pr": pr.ref.number,
        "repo": pr.ref.repo,
        "url": pr.ref.url,
        "state": pr.state,
        "base": pr.base,
        "head": pr.head,
        "head_ref": pr.head_branch,
        "merge_commit": pr.merge_commit,
        "ci": {
            "state": pr.ci,
            "failed": pr.check_names(CheckOutcome.FAILED),
            "pending": pr.check_names(CheckOutcome.PENDING),
        },
        "bot": {
            "score": pr.review.score if pr.review else None,
            "reviewed_sha": pr.review.reviewed_sha if pr.review else None,
            "stale": pr.review_is_stale,
        },
        "open_threads": pr.open_threads,
        "mergeable": pr.mergeable,
        "behind": pr.behind,
        "ready": assessment.ready,
        "blockers": [finding_json(blocker) for blocker in assessment.blockers],
        "notes": [finding_json(note) for note in assessment.notes],
    }


def uses_colour() -> bool:
    return sys.stdout.isatty() and "NO_COLOR" not in os.environ


def print_assessments(assessments: Sequence[Assessment]) -> None:
    if uses_colour():
        Console().print(assessment_table(assessments))
        return
    for assessment in assessments:
        print(assessment_line(assessment))


def assessment_line(assessment: Assessment) -> str:
    pr = assessment.pull_request
    if not pr.is_open:
        return f"#{pr.ref.number} {pr.state} {merged_as(assessment)}".rstrip()
    score = f"{pr.review.score}/5" if pr.review else "-"
    if pr.review and pr.review_is_stale:
        score += f" stale@{(pr.review.reviewed_sha or '')[:8]}"
    if assessment.ready:
        ready = "yes" + "".join(f" ({note.detail})" for note in assessment.notes)
    else:
        ready = "no: " + blocker_details(assessment)
    return (
        f"#{pr.ref.number} {pr.state} ->{pr.base} {pr.head[:8]} CI {pr.ci} Greptile {score} "
        f"{pr.open_threads} open {pr.mergeable} {behind(assessment)} behind READY {ready}"
    )


def assessment_table(assessments: Sequence[Assessment]) -> Table:
    table = Table(*COLUMNS)
    for assessment in assessments:
        pr = assessment.pull_request
        if not pr.is_open:
            table.add_row(f"#{pr.ref.number}", pr.state, "", merged_as(assessment))
            continue
        score = f"{pr.review.score}/5" if pr.review else "-"
        table.add_row(
            f"#{pr.ref.number}",
            pr.state,
            pr.base,
            pr.head[:8],
            pr.ci,
            score + (" (stale)" if pr.review_is_stale else ""),
            str(pr.open_threads),
            pr.mergeable,
            behind(assessment),
            "[green]yes[/green]"
            if assessment.ready
            else "[red]no[/red] " + blocker_details(assessment),
        )
    return table


def merged_as(assessment: Assessment) -> str:
    pr = assessment.pull_request
    return (pr.merge_commit or "")[:8] if pr.state is State.MERGED else ""


def behind(assessment: Assessment) -> str:
    commits = assessment.pull_request.behind
    return "?" if commits is None else str(commits)


def blocker_details(assessment: Assessment) -> str:
    return "; ".join(blocker.detail for blocker in assessment.blockers)


def pull_requests_page(assessments: Sequence[Assessment], when: str) -> str:
    columns = ("Pull request", "CI", "Review", "Threads", "Blockers")
    body = (
        table("at-pulls", columns, map(pull_request_row, assessments))
        if assessments
        else empty("No open PR.")
    )
    return document("Pull requests", [section("Pull requests", paragraph(when), body)])


def pull_request_row(assessment: Assessment) -> str:
    pr = assessment.pull_request
    target = f"On {pr.base}" if pr.is_open else pr.state.capitalize()
    blockers = blocker_details(assessment) or "None"
    score = f"{pr.review.score}/5" if pr.review else "-"
    link = f'<a href="{escape(pr.ref.url)}"><code>#{pr.ref.number}</code></a>'
    cells = (
        f"{link} {escape(pr.head_branch)}<small>{escape(target)}</small>",
        named("CI", (pr.ci or "-").capitalize()),
        named("Review", score),
        named("Threads", str(pr.open_threads)),
        named("Blockers:", escape(blockers)),
    )
    return "<tr>" + "".join(f"<td>{cell}</td>" for cell in cells) + "</tr>"
