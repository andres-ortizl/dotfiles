import pytest
from conftest import FAILED, RUNNING, MemoryHost, pull_request, ref

from atelier.domain.errors import AtelierError
from atelier.domain.pull_request import Mergeable, State
from atelier.ports import HostError
from atelier.usecases.check_pull_requests import (
    check_pull_requests,
    wait_for_pull_requests,
)

OUTAGE: list = []


def details(host: MemoryHost, *numbers: int) -> list[list[str]]:
    """The blockers of each PR asked for, in the order asked."""
    refs = [ref(number) for number in numbers]
    found = check_pull_requests(refs, host)
    assert [a.pull_request.ref for a in found] == refs
    return [[blocker.detail for blocker in a.blockers] for a in found]


def test_a_child_waits_for_the_nearest_blocked_pr_below_it():
    host = MemoryHost(
        [
            pull_request(1, checks=(FAILED,)),
            pull_request(2, base="branch-1"),
            pull_request(3, base="branch-2"),
        ]
    )
    failed, waits = ["CI failed: lint"], ["base #1 not ready"]
    assert details(host, 3, 1, 2) == [waits, failed, waits]
    # The same answer when nobody listed the PRs below.
    assert details(host, 3) == [waits]


def test_a_child_of_a_ready_pr_is_ready():
    host = MemoryHost([pull_request(1), pull_request(2, base="branch-1")])
    assert details(host, 1, 2) == [[], []]
    assert details(host, 2) == [[]]


def test_a_parent_that_nobody_listed_is_fetched_once():
    children = [pull_request(n, base="branch-1") for n in (2, 3)]
    host = MemoryHost([pull_request(1), *children])
    assert details(host, 2, 3) == [[], []]
    assert sorted(host.fetched) == [1, 2, 3]


@pytest.mark.parametrize("state", [State.MERGED, State.CLOSED])
def test_a_child_of_a_pr_that_is_gone_must_retarget(state):
    host = MemoryHost([pull_request(1, state=state), pull_request(2, base="branch-1")])
    expected = [f"base branch belongs to {state} #1; retarget"]
    assert details(host, 2) == [expected]
    assert details(host, 1, 2) == [[], expected]


def test_an_old_pr_from_a_long_lived_branch_is_not_a_parent():
    prs = [
        pull_request(1, head_branch="release/1", state=State.CLOSED),
        pull_request(2, base="release/1"),
    ]
    assert details(MemoryHost(prs, protected=frozenset({"release/1"})), 2) == [[]]


def test_a_base_without_a_pr_does_not_block():
    assert details(MemoryHost([pull_request(2, base="somewhere")]), 2) == [[]]


def test_a_parent_that_the_host_cannot_look_up_blocks():
    host = MemoryHost([pull_request(2, base="somewhere")], parent_error="HTTP 502")
    assert details(host, 2) == [["unknown: HTTP 502"]]


def test_a_branch_of_the_same_name_in_another_repository_is_not_a_parent():
    fork = pull_request(1, repo="other/r", head_branch="shared", checks=(FAILED,))
    child = pull_request(2, base="shared")
    found = check_pull_requests([fork.ref, child.ref], MemoryHost([fork, child]))
    assert found[1].ready


def test_prs_that_stack_on_each_other_do_not_loop_forever():
    host = MemoryHost(
        [pull_request(1, base="branch-2"), pull_request(2, base="branch-1")]
    )
    assert details(host, 1, 2) == [[], []]


def test_a_pr_listed_twice_is_answered_twice():
    host = MemoryHost([pull_request(1, checks=(FAILED,))])
    assert details(host, 1, 1) == [["CI failed: lint"]] * 2


class Clock:
    """Time that passes only when somebody sleeps, and changes the host as it does."""

    def __init__(self, host: MemoryHost) -> None:
        self.host = host
        self.now = 0.0

    def read(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds
        if self.host.then:
            self.host.pull_requests = self.host.then.pop(0)


def wait(host: MemoryHost, clock: Clock):
    return wait_for_pull_requests(
        [ref(1)],
        host,
        timeout=100,
        interval=40,
        clock=clock.read,
        sleep=clock.sleep,
    )


@pytest.mark.parametrize(
    "unanswered",
    [{"checks": (RUNNING,)}, {"review": None}, {"mergeable": Mergeable.UNKNOWN}],
)
def test_waiting_ends_when_every_answer_is_in(unanswered):
    pending = [pull_request(**unanswered)]
    host = MemoryHost(pending, then=[pending, [pull_request()]])
    clock = Clock(host)
    assert wait(host, clock)[0].ready
    assert clock.now == 80


def test_waiting_outlives_a_moment_without_the_host():
    pending = [pull_request(checks=(RUNNING,))]
    host = MemoryHost(pending, then=[OUTAGE, [pull_request()]])
    assert wait(host, Clock(host))[0].ready


def test_a_host_that_never_answered_ends_the_wait_at_once():
    clock = Clock(MemoryHost(OUTAGE))
    with pytest.raises(HostError):
        wait(clock.host, clock)
    assert clock.now == 0


def test_a_failure_is_an_answer_so_nothing_waits_for_it():
    host = MemoryHost([pull_request(checks=(FAILED,))])
    clock = Clock(host)
    assert not wait(host, clock)[0].ready
    assert clock.now == 0


def test_waiting_gives_up_at_the_timeout():
    host = MemoryHost([pull_request(checks=(RUNNING,))])
    clock = Clock(host)
    with pytest.raises(AtelierError, match=r"timed out after 100s .* on #1"):
        wait(host, clock)
    assert clock.now == 120
