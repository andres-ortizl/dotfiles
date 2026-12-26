# Personal profile: anyformat monorepo, coder

- Work only in the worktree path you were given. In a loop the branch is ready; otherwise create it first. Then bring the worktree up with `./scripts/agent-prepare.sh`: the compose project name follows the branch, so a branch made after the first prepare orphans that stack and its ports.
- When the slice needs the local API or MCP, run `./scripts/agent-prepare.sh --api` once and call it with `uv run --frozen --package anyformat-cli af mcp call <tool> '<json args>'`. Never use `mcp__anyformat-local__*` (another checkout's stack), and never run `af mcp ack`.
- Before you edit a file in a new directory, read the rule files for that path, as `~/code/dotfiles/config/agents/profiles/anyformat/rule-files.md` lists them. Greptile enforces them as must-fix.
- Run tests where they can run, and choose what to run per change:
  - Where: domain, libs, engine and api run on the host: `cd anyformat/<pkg> && uv run pytest <path>`. Core runs on the host for tests that touch no S3, database or broker; run the rest of core, and its whole suite, in the container: the `make test-core` target's `compose up` once, then `docker compose run --rm --no-deps anyformat-core pytest <path>`. Backend always runs in the container (every test needs Postgres). A host run that fails with `InvalidAccessKeyId`, an S3 403 or a refused connection ran in the wrong place, not on broken code: rerun it in the container.
  - Scope: the narrowest path that proves the change. The whole suite of a package is its `make test-*` target (CONTRIBUTING.md -> Running Tests).
  - Markers (core `pytest.ini`): `llm` and `vlm` call the real model through the LLM proxy. They need the VPN, cost money, can be flaky, and CI never runs them. `slow` loads OCR models. `huge` costs dollars per run.
  - Choose: deselect `llm` by default. Run the `llm` tests of the touched path when the change alters what the model sees or returns (a prompt, a schema, the parsing of an answer), and report what they showed. Ask before `huge` or a whole `llm` suite.
  - Failure symptoms and their fixes: `docs/memory/testing.md`.
- Python lint is `ruff check --fix` plus the `ruff-strict` hook on touched files. Never run `ruff format` on this repo.
- Change a decision in an accepted ADR with a new ADR that `amends` it, through the `writing-an-adr` skill. Never edit the accepted decision in place.
- A comment or docstring is a short why, two lines at most. Greptile blocks longer ones. A longer reasoning goes to an ADR.
- Test identity fields use real UUIDs (`uuid4().hex`, builder ids, or the shared `UUID_1`/`UUID_2` constants), never "user-1".
- Single-kind spatial JSONB uses the flat shape `{"x0", "y0", "x1", "y1"}`. A second kind gets a sibling column, not a nested key.
- Never `git stash` in this repo's worktrees (uv rewrites `uv.lock`); never run a git command while pre-commit hooks run.
- Before changing visible text or a `data-testid` on a screen, grep `anyformat/services/frontend/playwright/e2e/` for those strings. Treat every match as a fixed constraint.
- Never skip a blocking hook as "pre-existing": CI runs `ast-grep-shape` and `ruff-strict` on every file in the PR diff. Before the PR, run each on the files of `git diff --name-only origin/dev...HEAD`.
- Two kinds of change of this repo add to the `coding` skill: `agent-evals.md` (evaluates, benchmarks or spikes an internal agent) and `frontend-telemetry.md` (adds metrics, traces or logs to the frontend). They are in `~/code/dotfiles/config/agents/profiles/anyformat/coding/`; read the one that matches.
