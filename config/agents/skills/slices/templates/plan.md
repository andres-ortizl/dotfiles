# <loop> - plan

**Goal:** <one sentence: what the user can do or see when the loop is done>

**Out of scope:** <list>

**Locked decisions:** <each decision that the user made; nobody reopens one without asking>

## Code map

<from the explorer: subsystems, key files by symbol, invariants that the slices must respect>

## Slices

### S1-<two-or-three-words>: <name>
- **Goal:** <one sentence of at most 40 words: a behaviour, not a task>
- **Constraints:** <the rules of this slice only, with those of its `coding` files; or none>
- **Out of scope:** <list, or none>
- **Touches:** <files or areas; each file that the slice adds as `path` (new)>
- **Depends on:** <slice ids, or none>
- **Coding:** <files that match, such as `coding/rename.md`, or none>
- **Claims:** <each fact that the design needs, with its source: `file:symbol`, a test or the output of a probe>
- **Acceptance:**
  - AC1: `<command that names its test files>` -> pass
  - AC2: `<search>` -> no output: <why>
  - AC3 (paid): `<command that costs money>` -> pass
  - AC4: <what only the user can judge> -> pending user
- **Ends in:** <a PR against <base> | a branch | no code>
- **Ticket:** <ticket, or none>
- **Merge:** <manual | auto, only when the user says so>
