# Pack: rename

Trigger: a slice removes or renames a name or a value across the tree.
Last used: deps-stack-refresh-2026-11

- The acceptance criterion greps every spelling (snake, camel, kebab, Pascal, the spaced product label) with `-w`, plus the old owner's name for comments that point at it. Never filter its output with a second pattern; a check of imports parses the imports.
- Accepted decision records keep the old name; `slices rehearse` refuses a search that covers the `immutable_paths` of the repository. Changelogs and any dated or commit-pinned line keep it too: only live docs get the new name.
- It also runs every repo-wide check that indexes paths or names (decision-record path lists, inventories, link checks), not only the service suites.
- Merge trunk right before the review and again right before the push, and re-run the acceptance greps on the merged tree: trunk adds old names in files that merge without a conflict.
