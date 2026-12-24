# <epic> - plan

**Goal:** <one sentence: what the user can do or see when the epic is done>

**Out of scope:** <list>

**Locked decisions:** <each decision the user made, with its date; these are not reopened without asking>

## Code map

<written from the explorer's map: subsystems, key files by symbol, invariants the slices must respect>

## Slices

<!-- A slice id is S<n>-<slug>: the slug is two or three kebab-case words of the name, as in a branch name. Commands take the full id or the bare S<n>. -->

### S1-<slug>: <name>
- **Goal:** <one sentence of at most 40 words, user-visible or behavioural>
- **Constraints:** <one sentence for each rule the agents must keep, with the pack lines; or none>
- **Out of scope:** <list>
- **Touches:** <files or areas; mark each file the slice adds as `path` (new)>
- **Depends on:** <slice ids, or none>
- **Packs:** <matched packs from slices and the repo profile, or none>
- **Claims:** <each design claim the slice relies on, with its source: `file:symbol`, a test, or a probe's output. A claim about every reader, caller or copy lists them, with the grep that found them; one AC test per item.>
- **Acceptance:**
  - AC1: `<command>` -> <expected result>
  - AC2: `<command>` -> <expected result>
  - AC3: <what only the user can judge> -> pending user
- **Ends in:** <a PR against <base> | a local change | no code>
- **Linear:** <ticket ID | none>
- **Merge:** manual | auto (only with a PR; manual unless the user says auto)

## Waves

| Wave | Slices | Isolation |
|---|---|---|
| 1 | S1, S2 | none |
| 2 | S3 | none |
