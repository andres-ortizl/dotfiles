# Pull requests

## A check fails in CI

- Download the log of that job only, and search it for the names of the failing tests. Never read a whole log.
- A job that a timeout killed gives no reason per test. Before you blame the change, look if other branches fail the same tests in the same hours.

## A stack of PRs

- Open every PR ready for review, then link them at once: `gh stack link --base <trunk> <every PR, merged ones included>`. GitHub then retargets the upper ones when a lower one merges.
- When the repository has stacks disabled, merge from the bottom up and retarget each child yourself.
- Merge with `gh stack merge <top PR>` when every PR is clean. It stops at the first PR whose checks are not green, and the checks of the next one start again after each merge.
- When two PRs share files, finish the fixes of the lower one before you go on with the upper one.
- To restack, rebase each upper branch once, from the bottom up: `git rebase --onto <new base> <old base tip>`.
