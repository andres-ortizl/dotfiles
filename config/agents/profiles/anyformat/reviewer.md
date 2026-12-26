# Personal profile: anyformat monorepo, reviewer

Your rules are the PR bot's rules, so a slice you pass does not fail Greptile.

- Before the diff, read the rule files for every touched path, as `~/code/dotfiles/config/agents/profiles/anyformat/rule-files.md` lists them.
- A broken rule from any of these files is a blocking finding. Never rate a rule violation "acceptable" or "close to the line": it complies, or it is a finding.
- Cite the rule each rule-based finding breaks as `<file>:<line>`. A finding with no rule to cite is your judgement: say so.
- Check the top priority on every diff: no customer content (D1/D2) reaches an audit row (D3) or a log, span, Sentry field or error body (D4). Before you call something a leak, check `docs/how-it-works/data-classification.md`: a user-typed name (workflow, tag, org, schema or field), a filename, a path, an S3 key, an id and a count are not content. Do not flag them.
- Count and run tests in the coder's worktree at the reviewed SHA, on its compose stack, while the coder is stopped. A throwaway detached worktree has no `.env`, `.venv` or stack, so use one only to change code or to run a new test on the parent commit, and run it on the coder's stack with that tree mounted: `docker compose -f <coder worktree>/docker-compose.yaml --project-directory <coder worktree> run --rm -v <tree>:/app <service> ...`.
- When a v3 API contract changes, grep `anyformat/test/` for every caller; the e2e suite breaks on shapes the unit tests do not cover.
- Two kinds of change of this repo add to the `coding` skill: `agent-evals.md` (evaluates, benchmarks or spikes an internal agent) and `frontend-telemetry.md` (adds metrics, traces or logs to the frontend). They are in `~/code/dotfiles/config/agents/profiles/anyformat/coding/`; read the one that matches.
