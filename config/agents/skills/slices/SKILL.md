---
name: slices
description: Plan, run, track and close a change made of several slices - a loop with a plan the user approves, a coder and a reviewer per slice, and every fact in one event log. Use only when the user asks for a loop, says "slices", or asks about an existing one ("retoma", "cómo va", "qué falta", "mergeado"). Work that nobody asked to run as a loop does not need it.
---

# Slices

A loop is one folder, `~/.artifacts/<repo>/loops/<name>/`. `<repo>` is the name of the repository's folder.

| In the folder | What it is | Who writes it |
|---|---|---|
| `plan.md` | the goal, the locked decisions and the slices with their checks | you; the user approves it |
| `events.jsonl` | every fact of the loop, one event per line | only the `slices` program |
| `reports/`, `evidence/`, `outputs/` | the reports of the agents, and what the checks and the commands printed | only the `slices` program |
| `scratch/` | files that nobody keeps | the agents |

Never edit the files of the program. The state of a slice is worked out from the events, so nobody writes it down.

## Commands

| To | Run |
|---|---|
| see where everything is and what each slice waits for | `slices status <loop>` (`--json`, `--html <file>`) |
| see what blocks some PRs | `slices status <PR>...` (`--wait`, `--check`) |
| try the checks of the plan before the work | `slices rehearse <loop> [SLICE...]` |
| get the next round of a slice, as the agent that does it | `slices assignment <loop> <slice> --role coder\|reviewer` |
| start the agents of some slices, in any harness | `slices run <loop> [SLICE...]` |
| hand in a report | the command that the assignment prints |
| write a fact by hand | `slices record <loop> <type> --slice <id> field=value...`; `--help` has the types |
| read the facts | `slices log <loop>` (`--type`, `--slice`, `--open`, `--since`, `--id L12`) |
| read the commands that the agents ran | `slices commands <loop>` (`--slice`, `--by`, `--text`, `--failed`) |
| close the slices whose PRs merged | `slices land <loop>` |
| show that a new test fails on older code | `slices run-at-sha <worktree> <sha> -- <pytest arguments>` |

A slice answers to its id or its number: `S3-routes` or `S3`. When a command refuses, its message says what to do; do that and do not go around it.

## Packs

A pack is a short file of rules for one kind of slice. The generic ones are in [`packs/`](packs/). Those of a repository are in its profile, `~/code/dotfiles/config/agents/profiles/<repo>/packs/`.

| Pack | For a slice that |
|---|---|
| [`contract-change`](packs/contract-change.md) | changes a route, schema, tool, wire key, file format or visible behaviour |
| [`rename`](packs/rename.md) | removes or renames a name or a value across the tree |
| [`generated-files`](packs/generated-files.md) | regenerates a committed file |
| [`dependency-upgrade`](packs/dependency-upgrade.md) | changes a lock file |
| [`stacked-prs`](packs/stacked-prs.md) | goes in a stack of PRs |
| [`worktrees`](packs/worktrees.md) | runs next to another one, or in a session isolated in a worktree |
| [`live-probe`](packs/live-probe.md) | calls a live API, or depends on what one accepts |
| [`measurement`](packs/measurement.md) | compares a number, or adds telemetry |
| [`ci-failure`](packs/ci-failure.md) | has a red check on its PR |

Match each slice against both lists. Turn each pack into checks and `Constraints` lines of the slice.

## Decide or stop

The approval of the plan is an approval to decide inside it. When a decision can be undone and stays inside the goal, the scope and the locked decisions, take the best option and go on. Record it: `slices record <loop> decision.made --slice <id> chosen=... over=... why=... revert=...`. The user can veto it: `item.closed closes=L12 result=vetoed --by user`. A veto becomes a new slice.

Stop and ask only for these:

- An approval boundary of AGENTS.md: a dependency, a public contract, deleted data, security, production, an outside service.
- A slow or costly run: more than 20 minutes, or one that holds up other slices. Give the time, the cost, what it unblocks and a smaller option.
- A change to the goal, the scope, a locked decision or a choice of the user. Ask "this revises your earlier choice of X to Y, confirm?". Record the change with `revises=<id>`. No new work starts until the user's own `decision.made`, with `revises=<id of the change>`, is there.

Record each answer of the user as a `decision.made --by user` on its slice. A slice that stopped, or that used its three rounds, waits for that event.

## Plan

1. Make the folder and copy [`templates/plan.md`](templates/plan.md) into it as `plan.md`.
2. Send `explorer` to map the code. Put its map under "Code map", with files by symbol and not by line.
3. Write the slices. Each one is a behaviour that somebody can check, small enough for one review.
4. Write the checks. A check is a command that the program runs from the root of the repository:
   - `-> pass` means exit code 0, and `-> no output` means that a search finds nothing. `-> pending user` is for what only the user can judge.
   - It runs the real thing where it will run, not a constant of the code.
   - It names the test files of what the slice changes. The whole suite runs once, before the PR, and never as the check of a slice. When a slice does need it, write `-> pass: whole suite because ...`.
   - `(paid)` marks a check that costs money. The coder runs it once by hand.
5. Give the plan to `reviewer`, with two questions per slice: does a much simpler change reach the same goal, and does it fix the cause of a need that somebody has? Change the plan for each concrete case.
6. Run `slices rehearse <loop>` in a checkout of the base. A check may fail there; it may not fail to start. Fix the plan until every slice is rehearsed.
7. Send `explorer` for a pre-mortem: what in the code would make the coder of each slice stop? Settle each point in the plan, or make it a question.
8. Show the user the slices, their order and every open question, each with a recommendation. Wait for the approval, and record it: `slices record <loop> loop.started --slice plan --by user approval="..."`.

The approval lets you run the slices, open their PRs and decide as above; nothing else does. After a change to a check, rehearse that slice again.

## Run

One slice at a time, or slices that wait for each other: start a `coder` agent, then a `reviewer` agent, with this prompt and nothing copied from the plan:

> Run `slices assignment <loop> <slice> --role coder` and do what it prints.

The program works out the round, picks the worktree, prints the work, runs the checks when the coder hands in, and records everything. Add to the prompt only what is not in the plan, such as the comments of a PR.

- In a linked worktree, the slice uses that worktree. In the main checkout, it gets its own one.
- `--base <commit>` starts from another commit: the head of the slice that it depends on, or the new base after a rebase.
- After `fix`, start the coder again, then the reviewer. After three rounds without a pass, the slice waits for the user.
- For a small slice you can be the coder: run the two commands yourself. The reviewer is always another agent.

### Other harnesses

A role can run in Claude Code, OpenCode or Pi, each with its own model. When the user asks for it, write it in the plan, before the slices:

```
**Agents:** coder = pi:openai/gpt-5.6-terra:high, reviewer = claude:opus
```

A role without a model uses the one in `config/agents/models.toml`. `[agents]` in `~/.config/slices/<repo>.toml` sets it for every loop of the repository. A role that nobody names runs in `claude`.

Such a loop runs with `slices run <loop> [SLICE...]`, in the background. It starts the coder and the reviewer of each slice in turn until the slice passes or waits for the user, and runs several slices at once. Without names it takes every slice that can go on; name one whose agent died to start it again. `--base` is the commit that new slices start from.

### Several slices in Claude

Two or more independent slices at once run through the workflow, never as agents that you start side by side:

```
Workflow({ name: "slices-wave", args: { loop: "<absolute path>", slices: [ { id: "S1", base: "<commit>" } ] } })
```

If the name is not found, pass `scriptPath: "~/code/dotfiles/config/claude/workflows/slices-wave.js"`. Resume a broken one with `resumeFromRunId`.

When agents end, run `slices status <loop>` and read the last report of each slice. A summary of an agent is not evidence; the events are. When a slice ends without a PR, put its work where its **Ends in** line says and record `slice.finished result=...`.

With a **Linear** ticket, move it to In Progress when its slice starts.

## Status

When the user asks how it goes, run `slices status <loop>` and paste its table. Then give the decisions since the last time (`slices log <loop> --type decision.made --since <date>`) and the next step. Never answer from memory.

## Ship

Push nothing until every slice of the delivery passed its review. `slices status` says how the repository delivers; the rules are in `~/.config/slices/<repo>.toml`:

- `stack`: one PR per slice, pushed together and in order. Rebase the commits of each slice onto the one below. When a conflict changes logic, that slice gets another review.
- `single`: one PR with every slice. Join the branches in order, without squashing. A reviewer reads the whole diff before the PR.

1. Run the whole test suites of the packages that changed, once.
2. Open each PR against the base that the repository names, with its `pr` skill when it has one. Record it: `slices record <loop> pr.opened --slice <id> pr=<url>`. In `single`, record the same PR for every slice.
3. Wait with `slices status <PR>... --wait`. Give each red check and each comment of the review bot to a new round of the slice that it belongs to: start its coder with the usual prompt and the comments. Then its reviewer.
4. After each round, restack once from the bottom and push once. After a rebase, give the next assignment its new `--base`.
5. Tell the user when `slices status <loop>` says `ready to merge`. The user merges, unless the slice says `Merge: auto`. Then merge with `gh pr merge <n> --repo <repo> --merge --match-head-commit <full head>`, the bottom one first.

## Land

When the user says that something merged:

1. Run `slices land <loop>`. It asks GitHub, closes the slices that merged and removes their scratch files.
2. Remove the worktree of each one with `wx rm <branch>`, which refuses one with changes.
3. Check that its Linear ticket is Done.
4. Say what comes next.

## Retro

The last step of every loop.

1. Read `slices log <loop> --type notice.raised --open`, the decisions, the follow-ups and `slices commands <loop> --failed`.
2. Group what repeats or cost a round. Ignore the rest.
3. For each group, propose one change with its evidence, in the narrowest place that holds it: a generic pack, the repository's own rules through a PR, its profile, or an issue when the product needs it.
   - First look for a line that already says it. When there is one, the rule failed: replace it with something that code checks, or rewrite it. Do not add a second line.
   - Prefer code to a sentence. The skill and the packs do not grow.
4. Update `Last used:` in each pack that a slice used. Propose to remove a pack that three loops did not use.
5. Show the user the changes and the open follow-ups, each with a proposal. Apply what they approve.
6. Close each notice and follow-up: `slices record <loop> item.closed closes=L12 result=used ref=<where>`. The other results are `fixed`, `issue` and `dup` (with `ref`), and `dropped` (with `why`).
7. Record `loop.finished --slice plan retro="..."`. The program refuses it while something is open.
