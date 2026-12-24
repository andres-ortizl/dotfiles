# Pack: stacked PRs

Trigger: the delivery is `stack` and two or more slices end in a PR.
Last used: page-owns-its-blocks

- A dependent slice starts from the lower slice's local branch. After `ship` opens the PRs, run `gh stack link --base <trunk> <every PR, merged ones included>`. GitHub then rebases and retargets the upper PRs when a lower one merges. If the repository has stacks disabled, merge bottom-up and retarget each child yourself.
- Open every PR ready for review, never as a draft, and link the stack as soon as the PRs exist.
- Merge with `gh stack merge <top-pr>` once every PR is clean. A merge stops at the first PR whose checks are not green; after a lower PR merges, the next one's checks restart on its rebased head.
- A fix round on a lower slice lands before the upper one starts or resumes when they share files. To restack, rebase each upper branch once, from the bottom up (`git rebase --onto <new-base> <old-base-tip>`).
