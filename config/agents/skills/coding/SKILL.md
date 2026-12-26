---
name: coding
description: The known traps of specific kinds of change - a contract change, a rename or removal, a dependency upgrade, generated files, a live API, a measurement, a failing CI check, stacked PRs. Read the file of the kind before you plan, write or review such a change. Not for general coding rules.
---

# Coding

One short file per kind of change. Each file holds only what went wrong before with that kind.

| File | Read it when the change |
|---|---|
| [`contract-change.md`](contract-change.md) | changes something that others consume: a route, a schema, a tool, a wire key, a file format, behavior that users see; or regenerates a committed file |
| [`rename.md`](rename.md) | removes or renames a name or a value across the tree |
| [`dependency-upgrade.md`](dependency-upgrade.md) | changes a lock file |
| [`live-api.md`](live-api.md) | calls a live API, depends on what one accepts, or tests against a fake of a real binary or page |
| [`measurement.md`](measurement.md) | compares a number, adds telemetry, or changes a query on a large table |
| [`pull-requests.md`](pull-requests.md) | has a failing CI check on its PR, or ships as a stack of PRs |

## How to use a file

- Read only the files whose row matches. A change can match several.
- Who writes the change follows the file. Who reviews it checks the diff against the file.
- A plan of a loop cites the file in its slice (`coding/rename.md`), and turns its rules into checks and constraints of that slice.
- A repository can have kinds of its own. They are in its own rules or its personal profile, never here.

To add, change or remove a rule here, use the `retro` skill.
