# Pack: worktrees

Trigger: the session is isolated in a worktree, or two slices commit while both are active.
Last used: deps-stack-refresh-2026-11

- A slice's `Constraints` line says that the repo's setup step is done in its worktree, and that a test wrapper takes the worktree path as an argument.
- MCP tools a subagent inherits point at the server the session started with, never at its worktree's stack. A brief that needs a local server names the worktree's own way to reach it (a CLI call over the worktree's port).
- Slices that run at once each have their own worktree: in one checkout they clash on the index, the pre-commit stashes and whole-tree hooks. `slices assignment` refuses to share one.
- From a session isolated in a worktree, do not launch `slices-wave`: the guard refuses git to the agents of the later rounds. Run the slices one after another in the session's worktree.
- To commit to a lower branch while a coder works in the same worktree, build the commit from blobs with a temporary `GIT_INDEX_FILE` and `git commit-tree`, so the coder's index is never touched.
