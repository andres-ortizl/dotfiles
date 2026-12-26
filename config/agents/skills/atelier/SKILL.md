---
name: atelier
description: Plan, run, track and close a change made of several slices - a loop with a plan the user approves, a coder and a reviewer per slice, and every fact in one event log. Use only when the user asks for a loop, says "atelier" or "slices", or asks about an existing one ("retoma", "cómo va", "qué falta", "mergeado"). Work that nobody asked to run as a loop does not need it.
---

# Loops with atelier

A loop is one folder, `~/.artifacts/<repo>/loops/<name>/`. `<repo>` is the name of the repository's folder.

| In the folder | What it is | Who writes it |
|---|---|---|
| `plan.md` | the goal, the locked decisions and the slices with their checks | you; the user approves it |
| `events.jsonl` | every fact of the loop, one event per line | only the `atelier` program |
| `reports/`, `evidence/` | the reports of the agents, and what the checks printed | only the `atelier` program |
| `scratch/` | files that nobody keeps | the agents |

Never edit the files of the program. The state of a slice is worked out from the events, so nobody writes it down.

## Commands

| To | Run |
|---|---|
| see where each slice is and what it waits for | `atelier status <loop>` (`--json`, `--html <file>`) |
| see how the repository delivers and what blocks each PR | `atelier pr <loop>`, or `atelier pr <PR>...` (`--wait`, `--check`, `--html <file>`) |
| try the checks of the plan before the work | `atelier rehearse <loop> [SLICE...]` |
| get the next round of a slice, as the agent that does it | `atelier assignment <loop> <slice> --role coder\|reviewer` |
| start the agents of some slices, in any harness | `atelier run <loop> [SLICE...]` |
| hand in a report | the command that the assignment prints |
| write a fact by hand | `atelier record <loop> <type> --slice <id> field=value...`; `--help` has the types |
| read the facts | `atelier log <loop>` (`--type`, `--slice`, `--open`, `--since`, `--id L12`) |
| close the slices whose PRs merged | `atelier land <loop>` |
| show that a new test fails on older code | `atelier run-at-sha <worktree> <sha> -- <pytest arguments>` |

A slice answers to its id or its number: `S3-routes` or `S3`. When a command refuses, its message says what to do; do that and do not go around it.

## Decide or stop

The approval of the plan is an approval to decide inside it. When a decision can be undone and stays inside the goal, the scope and the locked decisions, take the best option and go on. Record it: `atelier record <loop> decision.made --slice <id> chosen=... over=... why=... revert=...`. The user can veto it: `item.closed closes=L12 result=vetoed --by user`. A veto becomes a new slice.

Stop only at a red flag of the general rules. In a loop:

- For a long or costly run, or one that holds up other slices, give the time, the cost, what it unblocks and a smaller option.
- A change to the goal, the scope, a locked decision or a choice of the user is recorded with `revises=<id>`. No new work starts until the user's own `decision.made`, with `revises=<id of the change>`, is there.

Record each answer of the user as a `decision.made --by user` on its slice. A slice that stopped, or that used its three rounds, waits for that event.

## Plan

1. Read the notepad of the repository, `~/.artifacts/<repo>/notepad.md`, for ideas that belong here. Make the folder and copy [`templates/plan.md`](templates/plan.md) into it as `plan.md`.
2. Send `explorer` to map the code. Put its map under "Code map", with files by symbol and not by line.
3. Write the slices. Each one is a behaviour that somebody can check, small enough for one review. Put first the one that can prove the plan wrong.
   - When a slice is of a kind that the `coding` skill or the profile of the repository lists, cite the file in it and turn its rules into checks and constraints.
4. Write the checks. A check is a command that the program runs from the root of the repository:
   - `-> pass` means exit code 0, and `-> no output` means that a search finds nothing. `-> pending user` is for what only the user can judge.
   - It runs the real thing where it will run, not a constant of the code.
   - It ends in 9 minutes: the program stops a longer one, because an agent waits only 10 for a command.
   - It names the test files of what the slice changes. The whole suite runs once, before the PR, and never as the check of a slice. When a slice does need it, write `-> pass: whole suite because ...`.
   - `(paid)` marks a check that costs money. The coder runs it once by hand.
5. Give the plan to `reviewer`, with two questions per slice: does a much simpler change reach the same goal, and does it fix the cause of a need that somebody has? Change the plan for each concrete case.
6. Run `atelier rehearse <loop>` in a checkout of the base. A check may fail there; it may not fail to start. When every check of a slice already passes, none proves the change: add one that fails today, or say that the slice keeps behaviour. A search does not cover the `immutable_paths` of the repository: `rehearse` refuses it. Fix the plan until every slice is rehearsed.
7. Send `explorer` for a pre-mortem: what in the code would make the coder of each slice stop? Settle each point in the plan, or make it a question.
8. Check the plan against every earlier answer of the user. Show the user the slices and their order, with the page of `atelier status <loop> --html <file>`, and every open question, each with a recommendation. Wait for the approval, and record it: `atelier record <loop> loop.started --slice plan --by user approval="..."`.

The approval allows in advance to run the slices, in a workflow too, to push them, to open their PRs and to decide as above. The merge stays with the user. After a change to a check, rehearse that slice again.

## Run

One slice at a time, or slices that wait for each other: start a `coder` agent, then a `reviewer` agent, with this prompt and nothing copied from the plan:

> Run `atelier assignment <loop> <slice> --role coder` with a timeout of 10 minutes, because it can prepare a worktree, and do what it prints.

The program works out the round, picks the worktree, prints the work, runs the checks when the coder hands in, and records everything. Add to the prompt only what is not in the plan, such as the comments of a PR.

- In a linked worktree, the slice uses that worktree. In the main checkout, it gets its own one.
- `--base <commit>` starts from another commit: the head of the slice that it depends on, or the new base after a rebase.
- After `fix`, start the coder again, then the reviewer. After three rounds without a pass, the slice waits for the user.
- For a small slice you can be the coder: run the two commands yourself. The reviewer is always another agent.
- A worktree that needs preparation, as its repository says: prepare it before the coder starts, and say so in `Constraints`. In a wave the workflow makes the worktrees, so write the commands in `Constraints` and the coder runs them first. The tools of a server that a subagent inherits point at the checkout of your session, not at its worktree.
- To commit to a lower branch while a coder works in the same worktree, build the commit with a temporary `GIT_INDEX_FILE` and `git commit-tree`.

### Other harnesses

A role can run in Claude Code, OpenCode or Pi, each with its own model. When the user asks for it, write it in the plan, before the slices:

```
**Agents:** coder = pi:openai/gpt-5.6-terra:high, reviewer = claude:opus
```

A role without a model uses the one in `config/agents/models.toml`. `[agents]` in `~/.config/atelier/<repo>.toml` sets it for every loop of the repository. A role that nobody names runs in `claude`.

Such a loop runs with `atelier run <loop> [SLICE...]`, in the background. It starts the coder and the reviewer of each slice in turn until the slice passes or waits for the user, and runs several slices at once. Without names it takes every slice that can go on; name one whose agent died to start it again. `--base` is the commit that new slices start from.

### Several slices in Claude

Two or more independent slices at once run through the workflow, never as agents that you start side by side. From a session isolated in a worktree, run them one after another instead: the guard refuses git to the agents of the later rounds.

```
Workflow({ name: "atelier-wave", args: { loop: "<absolute path>", slices: [ { id: "S1", base: "<commit>" } ] } })
```

Resume a broken one with `resumeFromRunId`.

When agents end, run `atelier status <loop>` and read the last report of each slice. A summary of an agent is not evidence; the events are. When a slice ends without a PR, put its work where its **Ends in** line says and record `slice.finished result=...`.

When a slice has a ticket, move it to In Progress when its slice starts.

## Status

When the user asks how it goes, run `atelier status <loop> --html <file>` and show the page, or paste the table that it prints where no page can be shown; with open PRs, `atelier pr <loop>` too. Then give the decisions since the last time (`atelier log <loop> --type decision.made --since <date>`) and the next step. Never answer from memory.

## Ship

Every slice stays local until all those that end in a PR passed their review. Push nothing before. That pass is the review before the PR when the PR holds only the commits of the slice. `atelier pr <loop>` says how the repository delivers; the rules are in `~/.config/atelier/<repo>.toml`:

- `stack`: the usual one. One PR per slice, opened in order, so that the user reviews and merges them one by one. Slices that depend on each other, or that touch the same files, form a stack of GitHub: `coding/pull-requests.md` has the commands. Rebase the commits of each one onto the one below. An independent slice gets its PR against the base. When a conflict changes logic, that slice gets another review.
- `single`: for a repository with little CI. One PR with every slice, so CI runs once. You join the branches in order, without squashing. A reviewer reads the whole diff before the PR.

1. Run the whole test suites of the packages that changed, once.
2. Open each PR against the base that the repository names, with its `pr` skill when it has one. Record it: `atelier record <loop> pr.opened --slice <id> pr=<url>`. In `single`, record the same PR for every slice.
3. Wait with `atelier pr <loop> --wait`. Give each red check and each comment of the review bot to a new round of the slice that it belongs to: start its coder with the usual prompt and the comments. Then its reviewer.
4. After each round, restack once from the bottom and push once. After a rebase, give the next assignment its new `--base`.
5. Tell the user when `atelier pr <loop>` says that every PR is ready. The user merges, unless the slice says `Merge: auto`. Then merge with `gh pr merge <n> --repo <repo> --merge --match-head-commit <full head>`, the bottom one first.

## Land

When the user says that something merged:

1. Run `atelier land <loop>`. It asks GitHub, closes the slices that merged and removes their scratch files.
2. Remove the worktree of each one with `wx rm <branch>`, which refuses one with changes.
3. Check that its ticket is closed.
4. Say what comes next.

## Retro

The last step of every loop. Follow the `retro` skill. What a loop adds:

1. Its evidence is `atelier log <loop> --type notice.raised --open`, the decisions, the follow-ups and the reports with a check that failed (`--type report.rejected`).
2. Close each notice and follow-up: `atelier record <loop> item.closed closes=L12 result=used ref=<where>`. For one that is left for later, write it in the notepad and close it with `result=issue ref=notepad`. The other results are `fixed`, `issue` and `dup` (with `ref`), and `dropped` (with `why`).
3. Record `loop.finished --slice plan retro="..."`. The program refuses it while something is open.
