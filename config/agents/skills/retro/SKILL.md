---
name: retro
description: Turns what went wrong or worked in a session or a loop into changes to the rules - AGENTS.md, the roles, the coding skill, a profile, a repository's CLAUDE.md. Use when the user asks for a retro, says "remember this for next time" about how agents work, or wants to add, change or remove a rule; and as the last step of a loop.
---

# Retro

A retro changes the system so that the same problem does not come back. Most retros change little, and "nothing to change" is a good result.

## 1. Collect

- A session: the corrections of the user, the work that was done twice, the checks that missed a defect, the questions that did not need the user.
- A loop: the evidence that the `atelier` skill names.

Quote the evidence of each one: a message, a command, a finding. Ignore what has none.

## 2. Decide if it deserves a change

It does when it happened twice, when one case was expensive, or when the user asks for it. Otherwise drop it.

Then search every text for a line that already says it. When there is one, the rule failed. Rewrite it, or replace it with code. Never add a second line.

## 3. Find its one place

Take the first row that fits:

| The change | Its place |
|---|---|
| A program can check or prevent it | code: a linter, a hook, a test, `atelier` |
| It is true in one repository only | that repository: its `CLAUDE.md` by PR, or its personal profile |
| It belongs to one kind of change | a file of the `coding` skill |
| It belongs to one role that works alone | that role |
| It belongs to one process | the skill of that process |
| It is true in every task and every repository | `AGENTS.md` |

The opening of `AGENTS.md`, its principles and its red flags change only when the user asks, or when several cases show that one is wrong. Propose that change alone, not inside a list.

## 4. Write it

- State the behavior and, when it is not obvious, the reason. No history, no names of projects, tickets or people.
- Generalize the case: the rule must help in a repository that never had this problem. When it would not, it belongs to that repository.
- Prefer to rewrite or remove a line. A new line in `AGENTS.md` names the line that it replaces, or why none can go.
- Remove a rule when code now enforces it, when the model does it without the rule, or when it fights the task again and again.

## 5. Propose, then apply

Show the user one table: the evidence | the place | the text before and after | what it prevents. Apply only what the user accepts.

- Try a change to a role or to `AGENTS.md` with a real agent on a small task that failed before.
- Follow the instructions of the repository that holds the text to install and commit it.
- Read the notepad of the repository, `~/.artifacts/<repo>/notepad.md`. Remove the lines that are done, and ask the user about the ones that look stale.
- In a loop, close each notice with its result, as the `atelier` skill says.
