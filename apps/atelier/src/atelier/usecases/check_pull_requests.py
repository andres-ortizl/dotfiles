import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor

from atelier.domain.errors import AtelierError
from atelier.domain.pull_request import (
    Assessment,
    PullRequestRef,
    State,
    assess,
    block_on_parents,
    parent_is_gone,
    unknown_parent,
)
from atelier.ports import HostError, PullRequestHost


def check_pull_requests(
    refs: Sequence[PullRequestRef], host: PullRequestHost
) -> list[Assessment]:
    """Assess each PR, and the PRs below it in its stack even when nobody listed them."""
    with ThreadPoolExecutor(max_workers=8) as pool:
        found = [assess(pr) for pr in pool.map(host.fetch, refs)]
    known = {
        (a.pull_request.ref.repo, a.pull_request.head_branch)
        for a in found
        if a.pull_request.is_open
    }
    position = 0
    while position < len(found):
        child = found[position].pull_request
        repo, base = child.ref.repo, child.base
        if (
            child.is_open
            and (repo, base) not in known
            and not host.is_long_lived(repo, base)
        ):
            try:
                parent = host.parent_from(repo, base)
            except HostError as error:
                blocker = unknown_parent(error.reason)
                found[position] = found[position].blocked_by(blocker)
            else:
                if parent and parent.state is State.OPEN:
                    found.append(assess(host.fetch(parent.ref)))
                    known.add((repo, base))
                elif parent:
                    blocker = parent_is_gone(parent)
                    found[position] = found[position].blocked_by(blocker)
        position += 1
    return block_on_parents(found)[: len(refs)]


def wait_for_pull_requests(
    refs: Sequence[PullRequestRef],
    host: PullRequestHost,
    *,
    timeout: float,
    interval: float,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> list[Assessment]:
    """Check the PRs until CI, the review bot and the host have answered for all of them.

    The host can fail for a moment in a long wait; one that fails at the first check has a real problem.
    """
    deadline = clock() + timeout
    waiting: list[PullRequestRef] = []
    while True:
        try:
            assessments = check_pull_requests(refs, host)
        except HostError:
            if not waiting or clock() >= deadline:
                raise
            sleep(interval)
            continue
        waiting = [a.pull_request.ref for a in assessments if a.is_waiting]
        if not waiting:
            return assessments
        if clock() >= deadline:
            names = ", ".join(f"#{ref.number}" for ref in waiting)
            raise AtelierError(
                f"timed out after {timeout:g}s waiting for CI or the review bot on {names}; rerun with a longer --timeout"
            )
        sleep(interval)
