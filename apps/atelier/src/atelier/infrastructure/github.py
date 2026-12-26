"""Pull requests read through the `gh` CLI, with Greptile as the review bot."""

import json
import re
import subprocess
import time
from collections.abc import Callable, Iterable
from typing import Any, NotRequired, TypedDict

from atelier.domain.errors import AtelierError
from atelier.domain.pull_request import (
    BaseMovement,
    BotReview,
    Check,
    CheckOutcome,
    Mergeable,
    ParentPullRequest,
    PullRequest,
    PullRequestRef,
    State,
    UnknownMovement,
)
from atelier.ports import HostError

# GitHub cuts the file list of a comparison at this length and does not say so.
COMPARE_FILE_CAP = 300
MERGEABLE_RETRY_SECONDS = 3
GH_TIMEOUT = 60
GREEN_CONCLUSIONS = {"SUCCESS", "NEUTRAL", "SKIPPED"}
FAILED_STATUS_STATES = {"FAILURE", "ERROR"}
PR_FIELDS = "state,isDraft,baseRefName,headRefName,headRefOid,mergeable,mergeCommit,statusCheckRollup"
SCORE = re.compile(r"Confidence Score: (\d)/5")
REVIEWED_COMMIT = re.compile(r"Last reviewed commit:.*/commit/([0-9a-f]{7,40})")
THREADS_QUERY = """
query($owner:String!,$name:String!,$n:Int!,$after:String){ repository(owner:$owner,name:$name){ pullRequest(number:$n){
  reviewThreads(first:100, after:$after){ pageInfo{ hasNextPage endCursor }
    nodes{ isResolved comments(first:1){ nodes{ author{login} } } } } } } }
"""


class Author(TypedDict):
    login: str


class CheckEntry(TypedDict, total=False):
    """A check run has `name`, `status` and `conclusion`; an old commit status has `context` and `state`."""

    name: str
    status: str
    conclusion: str
    context: str
    state: str


class MergeCommit(TypedDict):
    oid: str


class PullRequestView(TypedDict):
    state: str
    isDraft: bool
    baseRefName: str
    headRefName: str
    headRefOid: str
    mergeable: str
    mergeCommit: MergeCommit | None
    statusCheckRollup: list[CheckEntry] | None


class Listed(TypedDict):
    number: int
    state: str


class Comment(TypedDict):
    body: str | None
    user: Author | None


class ChangedFile(TypedDict):
    filename: str


class Commit(TypedDict):
    sha: str


class Comparison(TypedDict):
    merge_base_commit: Commit
    behind_by: NotRequired[int]
    ahead_by: NotRequired[int]
    files: NotRequired[list[ChangedFile]]


class ThreadComment(TypedDict):
    author: Author | None


class ThreadComments(TypedDict):
    nodes: list[ThreadComment]


class Thread(TypedDict):
    isResolved: bool
    comments: ThreadComments


class PageInfo(TypedDict):
    hasNextPage: bool
    endCursor: str | None


class Threads(TypedDict):
    pageInfo: PageInfo
    nodes: list[Thread]


def run_gh(*arguments: str, timeout: float = GH_TIMEOUT) -> Any:
    """The answer as JSON; who asks says its shape."""
    try:
        done = subprocess.run(
            ["gh", *arguments],
            check=False,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        reason = f"gave no answer in {timeout:g} s"
        raise HostError(f"`gh {' '.join(arguments[:3])}` {reason}", reason) from None
    except FileNotFoundError:
        raise AtelierError(
            "gh is not installed; install the GitHub CLI and run `gh auth login`"
        ) from None
    if done.returncode:
        reason = (done.stderr.strip().splitlines() or ["no error output"])[0]
        command = " ".join(arguments[:3])
        raise HostError(
            f"`gh {command}` failed ({reason}); check `gh auth status` and the PR reference",
            reason,
        )
    return json.loads(done.stdout) if done.stdout.strip() else None


def read_check(entry: CheckEntry) -> Check:
    """Only a known-good outcome is green."""
    name = entry.get("name") or entry.get("context") or "?"
    if "context" in entry:
        state = entry.get("state")
        if state == "SUCCESS":
            return Check(name, CheckOutcome.GREEN)
        failed = state in FAILED_STATUS_STATES
        return Check(name, CheckOutcome.FAILED if failed else CheckOutcome.PENDING)
    if entry.get("status") != "COMPLETED":
        return Check(name, CheckOutcome.PENDING)
    green = entry.get("conclusion") in GREEN_CONCLUSIONS
    return Check(name, CheckOutcome.GREEN if green else CheckOutcome.FAILED)


def is_bot(author: Author | None) -> bool:
    return author is not None and "greptile" in author["login"].lower()


def flat[Item](pages: Iterable[list[Item]] | None) -> list[Item]:
    return [item for page in pages or [] for item in page]


class GitHub:
    def __init__(
        self,
        gh: Callable[..., Any] = run_gh,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.gh = gh
        self.sleep = sleep

    def fetch(self, ref: PullRequestRef) -> PullRequest:
        raw: PullRequestView = self.gh(
            "pr", "view", str(ref.number), "--repo", ref.repo, "--json", PR_FIELDS
        )
        base, head = raw["baseRefName"], raw["headRefOid"]
        state = State(raw["state"].lower())
        merged = raw.get("mergeCommit")
        merge_commit = merged["oid"] if merged else None
        if state is not State.OPEN:
            return PullRequest(
                ref, state, base, head, raw["headRefName"], merge_commit=merge_commit
            )
        behind, movement = self.base_movement(ref.repo, base, head)
        files: frozenset[str] = frozenset()
        if isinstance(movement, BaseMovement):
            try:
                files = self.changed_files(ref)
            except HostError as error:
                movement = UnknownMovement(error.reason)
        return PullRequest(
            ref,
            state,
            base,
            head,
            raw["headRefName"],
            merge_commit=merge_commit,
            draft=raw["isDraft"],
            checks=tuple(map(read_check, raw.get("statusCheckRollup") or [])),
            review=self.review(ref),
            open_threads=self.open_bot_threads(ref),
            mergeable=self.mergeable(ref, raw["mergeable"]),
            behind=behind,
            files=files,
            base_movement=movement,
        )

    def is_long_lived(self, repo: str, branch: str) -> bool:
        default = self.gh("repo", "view", repo, "--json", "defaultBranchRef")
        if branch == default["defaultBranchRef"]["name"]:
            return True
        try:
            found = self.gh("api", f"repos/{repo}/branches/{branch}")
        except HostError:
            return False
        return bool(found.get("protected"))

    def parent_from(self, repo: str, branch: str) -> ParentPullRequest | None:
        search = ("--head", branch, "--state", "all", "--json", "number,state")
        found: list[Listed] = self.gh("pr", "list", "--repo", repo, *search)
        if not found:
            return None
        parent = next((pr for pr in found if pr["state"] == "OPEN"), found[0])
        return ParentPullRequest(
            PullRequestRef(repo, parent["number"]), State(parent["state"].lower())
        )

    def mergeable(self, ref: PullRequestRef, first_answer: str) -> Mergeable:
        if first_answer != Mergeable.UNKNOWN:
            return Mergeable(first_answer)
        # GitHub answers UNKNOWN while it computes the value for the first request.
        self.sleep(MERGEABLE_RETRY_SECONDS)
        view = ("pr", "view", str(ref.number), "--repo", ref.repo)
        return Mergeable(self.gh(*view, "--json", "mergeable")["mergeable"])

    def review(self, ref: PullRequestRef) -> BotReview | None:
        path = f"repos/{ref.repo}/issues/{ref.number}/comments"
        pages: list[list[Comment]] = self.gh("api", path, "--paginate", "--slurp")
        comments = flat(pages)
        bodies = [c.get("body") or "" for c in comments if is_bot(c.get("user"))]
        if not bodies or not (score := SCORE.search(bodies[-1])):
            return None
        reviewed = REVIEWED_COMMIT.search(bodies[-1])
        return BotReview(int(score[1]), reviewed[1] if reviewed else None)

    def open_bot_threads(self, ref: PullRequestRef) -> int:
        owner, name = ref.repo.split("/")
        variables = ("-F", f"owner={owner}", "-F", f"name={name}")
        total, after = 0, ()
        while True:
            answer = self.gh(
                "api",
                "graphql",
                *variables,
                "-F",
                f"n={ref.number}",
                *after,
                "-f",
                f"query={THREADS_QUERY}",
            )
            threads: Threads = answer["data"]["repository"]["pullRequest"][
                "reviewThreads"
            ]
            for thread in threads["nodes"]:
                comments = thread["comments"]["nodes"]
                if not thread["isResolved"] and comments:
                    total += is_bot(comments[0]["author"])
            if not threads["pageInfo"]["hasNextPage"]:
                return total
            after = ("-f", f"after={threads['pageInfo']['endCursor']}")

    def base_movement(
        self, repo: str, base: str, head: str
    ) -> tuple[int | None, BaseMovement | UnknownMovement | None]:
        """How many commits the PR is behind its base, and what those commits touch."""
        behind = None
        try:
            compared: Comparison = self.gh(
                "api", f"repos/{repo}/compare/{base}...{head}"
            )
            behind = compared.get("behind_by")
            merge_base = compared["merge_base_commit"]["sha"]
            moved: Comparison = self.gh(
                "api", f"repos/{repo}/compare/{merge_base}...{base}"
            )
        except HostError as error:
            return behind, UnknownMovement(error.reason)
        commits = moved.get("ahead_by")
        if not commits:
            return behind, None
        files = moved.get("files", [])
        if len(files) >= COMPARE_FILE_CAP:
            return behind, UnknownMovement(
                f"the base changed more than {COMPARE_FILE_CAP} files since the merge base; merge the base in",
                commits,
            )
        return behind, BaseMovement(commits, frozenset(f["filename"] for f in files))

    def changed_files(self, ref: PullRequestRef) -> frozenset[str]:
        path = f"repos/{ref.repo}/pulls/{ref.number}/files"
        pages: list[list[ChangedFile]] = self.gh("api", path, "--paginate", "--slurp")
        return frozenset(file["filename"] for file in flat(pages))
