---
name: slices
description: Plan, run, track and close a multi-slice change (an epic) with explicit goals and acceptance criteria per slice, a loop folder that survives sessions, parallel waves through the slices-wave workflow, and a retro that turns signals into rule changes. Use when work spans more than one slice, when the user says "slices", "plan this", "retoma", "cómo va", "qué falta", "mergeado", or asks to run slices in parallel.
---

# Slices

One epic = one loop folder: `~/.artifacts/<repo>/loops/<epic>/`. `<repo>` is the repository directory name; `<epic>` is a short kebab-case name.

| File | Holds | Changes |
|---|---|---|
| `plan.md` | goal, out of scope, locked decisions, code map, slices with acceptance criteria and waves; each slice heading is `### S<n>-<slug>: <name>` | rarely; the user approves it |
| `loop.md` | one table: each slice's status, PR link, workflow run id | at every step |
| `log.jsonl` | typed records: events, decisions, verdicts, follow-ups, signals, outcomes, rehearsals; each has an id `L<n>` | append only, through `slices record`, `slices ingest` and `slices submit`; [`schemas/log.json`](schemas/log.json) |
| `reports/` | the whole report of each agent round handed in with `slices submit` | written once per slice, role and round |

A slice id is `S<n>-<slug>`, the slug two or three kebab-case words of its name. Every command takes the full id or the bare `S<n>` when it is unambiguous (`S1` never matches `S12`).

Only the main agent writes these files; the hook, `slices ingest` and `slices submit` write records for it. Set a table cell with [`slices row`](slices) `<file> <section> <row key> <column> <value>`. Write a record with `slices record <loop dir> <kind> --slice <id> field=value ...`, and read them with `slices log <loop dir> [--kind K] [--slice S] [--open] [--id L<n>] [--json]`. A record refers to another by its id, never by a line number or a quote.

Templates: [`templates/`](templates/). Copy them; do not invent another shape.

## Packs

This file holds only what every slice needs. Everything else is a pack: a short file loaded only for the slices its trigger matches. Generic packs live in [`packs/`](packs/); packs for one repository live in its profile, `~/code/dotfiles/config/claude/profiles/<repo>/packs/`, indexed in that profile's `main.md`. Lessons about a repository's code live in the repository itself (its memory or rule files), never here.

| Pack | Trigger |
|---|---|
| [`contract-change`](packs/contract-change.md) | a slice changes a route, schema, tool, wire key, file format, or user-visible behaviour |
| [`rename`](packs/rename.md) | a slice removes or renames a name or value across the tree |
| [`generated-files`](packs/generated-files.md) | a slice regenerates a committed file |
| [`dependency-upgrade`](packs/dependency-upgrade.md) | a slice changes a lock file |
| [`stacked-prs`](packs/stacked-prs.md) | the delivery is `stack` and two or more slices end in a PR |
| [`worktrees`](packs/worktrees.md) | the session is isolated in a worktree, or two slices commit at once |
| [`live-probe`](packs/live-probe.md) | a criterion or brief calls a live API, or a finding claims what a class accepts |
| [`measurement`](packs/measurement.md) | a criterion compares a number, or a slice adds telemetry |
| [`ci-failure`](packs/ci-failure.md) | a check fails on a slice's PR |

When you write a slice, match it against both indexes. Turn each matched pack into acceptance criteria and brief lines of that slice, and list the packs in its `Packs:` line. A brief carries only its slice's packs.

## Decide or stop

Approval of the plan is a standing approval to decide inside it. When a decision is reversible and stays inside the plan's goal, out-of-scope list and locked decisions, take the recommended option and continue. Record it with `slices record <loop dir> decided --slice <id> chosen=... over=... why=... revert=...`. The user can veto any decision: record `outcome` with `closes=L<n> result=vetoed`; a veto becomes a fix slice. `slices log <loop dir> --kind decided --since <date>` lists what to show the user.

Add a slice the same way when it serves the approved goal and crosses no gate below. Give its plan heading `(added <date>)`.

Stop and ask only at these gates:
- An approval boundary from CLAUDE.md: a dependency, a public API or contract, data deletion, security or permissions, production infrastructure, an external service.
- A slow or costly step: a benchmark, a full eval, a corpus rebuild, or any run expected to take more than 20 minutes or to hold up other slices. Stop before you launch it, with the estimated time, the cost, what it unblocks and a smaller alternative, such as a sample.
- A change to the goal, the out-of-scope list, a locked decision or any choice the user made in this loop (a `decided` record by `user`), or evidence that an acceptance criterion cannot be met as written. Stop and ask "this revises your earlier choice of X to Y, confirm?". Then record the new choice as `decided` with `revises=L<n>` (the user's record); `slices status` blocks the loop (`revision_unconfirmed`) until the user's answer is on record as a `decided` with `--by user` and `revises` set to that new record. Never edit `log.jsonl`.

## start `<epic>`

1. Create the folder and copy the two templates into it.
2. Send `explorer` to map the code the epic touches. Put its map in `plan.md` under "Code map": key files by symbol, never by line number.
3. Write `plan.md`: the goal, out of scope, locked decisions, and every slice with its goal, out-of-scope list, acceptance criteria (a command and its expected result), the files or areas it touches, the slices it depends on, and its packs.
   - Each acceptance criterion is the command that produces the result where it will run, against the real artifact, never against a constant from the code.
   - Before approval, every **Claims** line has a source. When a review proves a claim false, correct `plan.md` before the next brief: later slices copy the plan, not the review.
4. Group the slices into waves: a wave holds slices with no dependency between them. In a wave of two or more, give every slice `isolation: worktree`, so each coder commits on its own branch; `slices-wave` refuses a wave that misses one.
5. Send `reviewer` the plan, not a diff, with two questions per slice: does a much simpler change reach the same goal, and does the slice fix the root cause of a need users have? Change the plan for each finding with a concrete case, and show the user the findings you rejected and why.
6. Rehearse every slice of the plan, however small:
   - Run `slices rehearse <loop dir> <slice> --run` for every slice. It refuses an AC line that does not parse, a `git grep` with a range (`A..B`), a `cd -`, and a no-match grep whose pathspec covers a path listed in `immutable_paths` (plan.md or the repo profile). It runs each acceptance command of the slice from the repository root, on the base, and writes the command, exit code and output to `evidence/rehearsal/<slice>.txt`. It records a `rehearsal` with the exit code of each AC only when every command could run: an exit 126 or 127, `command not found`, or output that says it found no file refuses the record, unless every missing file is one the slice adds, listed in Touches as `` `path` (new) ``. Without `--run` it only lints and records nothing. A command that cannot run there changes the plan now, not mid-wave. `slices-wave` refuses a slice with no `rehearsal` id in its args (`slices log <loop dir> --kind rehearsal --slice <id> --json`).
   - Send `explorer` once per slice for a pre-mortem: read the code the slice touches and list what would make its coder stop, such as an ambiguous contract, an unknown caller, a missing fixture or a choice between options. Settle each item in the plan, or turn it into a question for step 7.
7. Show the user the slice table, the waves and every open question in one message, each question with its options and a recommendation, and wait for approval. Approval of the plan is approval to run its waves, open its PRs and decide inside the plan as "Decide or stop" says; nothing else is.
8. Copy the slice list into `loop.md` with status `todo`. Record the approval as an `event`.

## status (also on "retoma", "cómo va", "qué falta")

1. Read `loop.md`, then run [`slices status`](slices) `<loop dir> --json` (the `slices` script; tests: `uv run --no-project --with pytest pytest <this folder>/tests`). The output shape, every blocker kind and `loop_blockers` are in [`schemas/status.json`](schemas/status.json). `--check` exits 3 when an open PR is not ready or the loop has a blocker, and `--wait` polls until no PR has `ci_pending`, `bot_missing` or `mergeable_unknown`. `--html <file>` writes the same data as one self-contained HTML page and prints its path (not with `--json`; it combines with `--wait`). Never answer from memory, and never rebuild this with ad-hoc `gh` calls.
   - CI is green only when every expected check has completed and passed on the head SHA. A pending, queued or missing check is not green. The same bar applies before a slice is marked `ready` or `done`. After a push or a rerun, wait until the expected checks appear before reading their state.
2. Update `loop.md` with what changed.
3. Paste the slice table from the same JSON (`slices`: id, goal, status, last verdict, PRs, open follow-ups and signals) with each PR's readiness or blockers; `slices status <loop dir>` without `--json` prints the same table, but fetches every PR again. Then the decisions recorded since the last status (`slices log <loop dir> --kind decided --since <date>`), and the next step.

## run `<wave>`

Run one slice inline (coder, then reviewer) when the wave has one slice. Run a wave of two or more through the saved workflow. Every slice commits on its own branch, `slices/<epic>-<id>`, started from its `base`: the trunk head, the head of the slice it depends on, or, for several, of a branch where the supervisor first joins theirs. So a wave starts when the slices it depends on passed their local review, not at a push or a merge. For a slice run inline, create the branch and pass `brief --base`. The workflow call:

```
Workflow({ name: "slices-wave", args: { epic, repo_path, loop_dir, wave, schemas: { coder, reviewer }, slices: [ { id, goal, out_of_scope, acceptance: [{id, command, expected}], touches, isolation, rehearsal, base } ] } })
```

`schemas` is the content of [`schemas/coder.json`](schemas/coder.json) and [`schemas/reviewer.json`](schemas/reviewer.json): the workflow has no file access, and `slices-wave` refuses a call without them.

- When a slice starts, set it to `coding` in `loop.md`, and set its **Linear** ticket to In Progress with the Linear MCP.
- Every brief names the scratch folder that `slices scratch <loop dir> <slice> --role <role> --round <n>` prints, and its agent writes every script and probe there. `slices-wave` briefs its agents to run that command; for a slice run inline, run it and put the path in the brief.
- For a slice run inline, print each agent's brief with `slices brief <loop dir> <slice> --role coder|reviewer --round <n> --worktree <path> [--base <sha>] [--head <sha>]`: the plan block, the locked decisions, the commits, the scratch folder, from round 2 the findings of the round before, and the `submit` command. It refuses a slice block with no acceptance criteria.
- The agent hands in its JSON report with `slices submit <loop dir> <slice> --role <role> --round <n> <report.json | ->`. It stores the report in `reports/` and writes the records `ingest` writes. A refusal exits 2, names each wrong field and writes nothing. Each `red_run` and `characterization` item names its test `file`; a coder report gives its commit as `head`, unless it stopped; a reviewer report gives `sha` and `round`. `schemas/coder.json` and `schemas/reviewer.json` come from the script's models: regenerate them with `slices schema coder|reviewer`.
- Two slices that run in parallel always run through `slices-wave`. Never hand-spawn parallel coders, and never fold a slice's own review into the PR review.
- Pass the slice blocks from `plan.md` verbatim, with their packs' lines. Record the run id in `loop.md` next to the wave; resume a broken wave with `resumeFromRunId`. If the named workflow is not found, pass `scriptPath: "~/code/dotfiles/config/claude/workflows/slices-wave.js"`.
- When it returns, check each slice's evidence yourself before you move it on: a slice whose **Ends in** line names a PR stays `review` until `ship`, any other goes to `done`. Check the AC commands and the reviewer's verdict line. Write its records with `slices ingest <loop dir> --wave <result file>`: the verdict, decisions, follow-ups and signals of every slice, in one call. For a slice run inline, the `signals-append.py` hook runs `slices ingest` on its coder's and reviewer's reports when the brief names the loop folder and starts with the line `Slice <id> of epic "<epic>"`: name both in every brief. A slice that returned `stopped` hit a gate: report the gate and the coder's reason to the user.
- A slice that ended with `Verdict: fix ...` after 3 rounds is `blocked`. Report it to the user with the open findings; do not start a fourth round on your own.
- Every defect a brief states carries its evidence: a `file:symbol` citation of the code as it is on the base today, or the output of a probe that reproduces it.
- The coder commits its work (a WIP commit is fine) before the review starts, and names the SHA. The reviewer reviews in the coder's worktree at that SHA while the coder is stopped, and does not edit it. It creates a detached worktree (`git worktree add --detach <main checkout>/.claude/worktrees/review-<slice> <sha>`) only to mutate code to prove a finding, and removes it with `git worktree remove --force <path>` when the review ends. To show that a new test fails on the old source, run `slices run-at-sha <worktree> <sha> -- <pytest args>`: it maps every editable install of the worktree's `.venv` to the same path in a detached worktree at `<sha>`, prints each mapping, runs pytest with only those paths, and removes the detached worktree itself.

## ship (after the local reviews)

Build and review every slice locally first: push nothing until each slice of the delivery has its reviewer's pass and you checked its evidence. Then the supervisor (the consolidator: the main agent unless you name another) ships them and does the general reconciliation: it hands out comments, resolves conflicts between slices, restacks and pushes once per round. Each PR's own comments and red checks go to a subagent, the one that coded that slice; coders never push. The repository's `profiles/<repo>/profile.toml` sets the delivery, and `slices brief`, `row` and `status` apply it: `stack` (the default: one PR per slice, pushed together as a `gh stack` of at most 10 unmerged PRs; a larger epic ships in successive stacks, each reviewed locally first) or `single` (one PR with every slice of the epic). The user merges, unless the slice's **Merge** line says `auto`.

1. For `stack`, first rebase each slice's own commits (`<base>..<head>`) onto the branch below it, the bottom one onto the fresh trunk; a conflict resolution that changes logic goes to that slice's reviewer. For `single`, first join the slices' branches in order into one branch without squashing, so each slice keeps its commits. Then push once, bottom up, and open the PRs (`single`: one PR) against the base the repository's CLAUDE.md or CONTRIBUTING.md names, with the repository's `pr` skill when it has one, otherwise `gh pr create --body-file`. With a **Linear** ticket, put its ID in the branch name and the PR body. A slice reviewer's pass is the review before a PR that holds only that slice's commits; any other PR gets a reviewer pass on its whole diff first. Link each PR in its slice's row (`single`: the one PR in every row) and set the status to `pr`.
2. Wait for CI with `slices status <PR>... --wait`. Then set the status to `bot-review` and give each red check (with the repository's CI skill, such as `react-to-pipelines`) and each review-bot comment (with its skill, such as `react-to-greptile`) to the agent that coded that slice, resumed with its context, on its own branch and in its own worktree. If it cannot be resumed, a new coder gets `slices brief` plus the comments. A comment that belongs to a lower slice goes to that slice's agent; in `single`, the commit that wrote the commented line names the slice.
3. Once per round, restack from the bottom up and push the whole stack; in `single`, bring the fixes into the joined branch and push it once. Send every fix that changes logic to that slice's reviewer before that push, then go back to step 2.
4. Set the status to `ready` when `slices status` shows `ready` true, and tell the user. Otherwise fix what its `blockers` name. A 3/5 counts only when the user accepts it for that PR; record it as `decided`.
5. With `Merge: auto` and `ready` true, run `gh pr merge <n> --repo <repo> --merge --match-head-commit <full head SHA from `gh pr view <n> --json headRefOid`>`, then run `land`. In a stack, merge the bottom PR first, then run `slices status` again for the next one. With `Merge: manual`, stop at `ready`.

## land `<slice>` (also on "mergeado", "merged")

Run it when the user says a slice's PR merged.

1. Run `slices status` and check that the PR shows `merged`. If it does not, say so and stop.
2. Set every slice whose row links that PR to `merged` in `loop.md` and record the merge commit as an `event`. For each, run `slices scratch <loop dir> <slice> --clean` and check its **Linear** ticket: Linear's integration usually moves it to Done on merge; if it did not, set Done with the Linear MCP.
3. When such a slice has its own worktree, stop its stack the way the repository's profile says, then remove the worktree and its local branch. Before you remove anything, check that `git status --porcelain` in the worktree prints nothing; if it prints anything, keep the worktree and report the files.
4. Name the next stack, or say that the loop has only the retro left.

## retro

Run it as the last slice of every loop, and when the user asks.

1. Read `slices log <loop dir> --kind signal`, `--kind decided` and `--kind followup`.
2. Group the signals that repeat or that cost a round. Ignore the rest. Count the findings a reviewer reported late (on code unchanged since an earlier round) as a reviewer signal, and the decisions with an outcome `vetoed` as signals against the decision rule.
3. Route each group by the first question it answers yes to:
   - Does it make sense for a slice in another repository? A generic pack, or this file only if every slice needs it.
   - Is it about this repository's code? The repository's own memory or rule files, through a PR.
   - Is it about how the user works in this repository? A pack in its profile.
   - Is it a need of the product? An issue, never a rule.
4. For each group, propose one concrete change: the file or the issue, the exact line, and the evidence (which signals, how many times).
   - First grep this file, the packs, the agent profiles and the repository's rules for a line that already covers it. If one does, the rule failed: replace it with a mechanism (a check in a script, a field in a template) or rewrite it, never add a second line.
   - Prefer a mechanism to a sentence. A new line replaces or merges an old one: this file and each pack do not grow.
   - A generic line names no module, route or format of this epic. Write every line in English, whatever language the conversation uses.
5. Set `Last used:` to this epic in every pack a slice of this loop loaded. Propose deleting a pack, or a line in it, that no slice loaded in the last three loops.
6. Show one table per destination: what happened (count) | proposed change | file or issue. Apply what the user approves and record the retro as an `event`. Then give every signal you read an outcome: `slices record <loop dir> outcome closes=L<n> result=used ref=<group id>`, with `dup` (`ref` the duplicate's id) when another signal or an existing line already covers it, `dropped` (`why=...`) otherwise. `slices status` counts the signals left without one (`signals_open`).
7. Show the follow-ups in a last table: finding | location | proposal (open an issue, or drop it and why). Open the issues the user approves and close each follow-up with an `outcome` of `issue` (`ref=<link>`) or `dropped`.
