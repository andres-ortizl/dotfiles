# Personal profile: anyformat monorepo, main agent

These rules add to the repo's CLAUDE.md. They are Andrew's, not the team's.

## Branches, PRs and pushes
- Branch from `origin/dev` and open PRs against `dev`. `main` is production; only `/prod-release` targets it.
- Title a PR that reshapes code without a new feature or a bug fix `improve(<scope>): ...`, never `refactor(...)`: the change makes the code better, not only different. This is Andrew's rule, not the repo's `/pr` skill.
- Before extending a branch, run `git rev-list --left-right --count origin/dev...HEAD`. More than about 50 behind: merge dev in and re-check the patterns you rely on first.
- Before every push to an open PR: `git fetch origin dev && git merge-tree --write-tree --name-only HEAD origin/dev`. merge-tree misses two number collisions, so also compare the highest migration per Django app and the highest ADR number per module against `origin/dev`. For a stacked PR, `git rebase --onto <new-base> <old-base-tip>`.
- Address Greptile with the `react-to-greptile` skill.
- Never push to `~/code/devops` main without a fresh, explicit yes on the prepared diff. An earlier deferral is not consent, and red CI is not authority.
- Create only one side of a Linear/GitHub issue pair, preferably Linear (`save_issue`). Never also run `gh issue create`: the sync mirrors it.

## Worktrees and the local stack
- Bring up every fresh worktree with `./scripts/agent-prepare.sh` before anything else. Run it again only as `./scripts/agent-prepare.sh --api`, once, when the work needs the local API or MCP, and before any `.env` edit: every run rewrites `.env`.
- Call this worktree's MCP from the shell: `uv run --frozen --package anyformat-cli af mcp call <tool> '<json args>'` (`af mcp tools` lists them). Never use the inherited `mcp__anyformat-local__*` tools: they point at the stack of the checkout the session started in.
- Calls to the real `anyformat` and `anyformat-dev` MCP servers are denied until Andrew runs `af mcp ack`. An agent never runs `af mcp ack` itself: ask for it.
- Stop a worktree's stack with `uv run af worktree teardown --stack-only`, run from that worktree, before you remove it.
- Run commands in a slice worktree with `wx <branch> <cmd>`, never in the main checkout, which runs against dev.
- Give every subagent its worktree's branch and absolute path, and have it run `wx port <branch>` (expect `ok`) before using the stack. A subagent's working directory defaults to the main checkout.
- Remove a merged slice's worktree with `wx rm <branch>`: it refuses a dirty one, fetches the base, and its `wt remove` hook stops the stack.
- Do not create a branch mid-session in a worktree: the compose project name follows the branch and the first stack is orphaned.
- Never `git stash` in a uv worktree: `uv run` rewrites `uv.lock` and the pop aborts with your edits stuck in the stash. Compare against base with `git show <base>:<path>` or a separate worktree.
- Run one pytest runner per compose stack at a time. `UndefinedTable` or "database is being accessed by other users" means contention, not a regression.
- Never run `docker compose up -d --force-recreate` without a service name while runs are in flight: it recreates rabbitmq and loses the queue. Check `rabbitmqctl list_queues name messages messages_unacknowledged` first.
- Run no git command in the worktree while pre-commit hooks run (index lock). If the TypeScript hook is OOM-killed, retry the commit.
- Compose tests bind-mount the live tree. To verify a commit, test in a throwaway worktree at that exact SHA.

## Packs
Load a pack only when its trigger matches the task; a slice lists it in its `Packs:` line. Lessons about the code go to the repo's `docs/memory`, not here.

| Pack | Trigger |
|---|---|
| [`agent-evals`](packs/agent-evals.md) | evaluating, benchmarking or spiking an internal agent |
| [`frontend-telemetry`](packs/frontend-telemetry.md) | adding metrics, traces or logs to the frontend |

## Delegation
- Send every read-only question to `explorer`, even when it covers only a few files: where X lives, who calls Y, what a diff changes, how a subsystem fits together. Keep judgments and comparisons for yourself or `reviewer`.
- Never spawn `general-purpose` without an explicit `model`: without one it inherits the main session's model.
- In a workflow script, give mechanical steps (rebase, open a PR, watch CI) `agentType: 'coder'`. An agent with no `agentType` inherits the main session's model.

## Slices
- immutable_paths: docs/adr
- Acceptance criteria use the repo's own commands (a test command chosen as the testing guide in `profiles/anyformat/coder.md` says, `npm run test:ts`), never a hand-written approximation.
