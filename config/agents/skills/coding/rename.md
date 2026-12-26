# Rename or removal

- Search every spelling as a whole word (`rg -w`): snake, camel, kebab, Pascal, and the label with spaces. Search the name of the old owner too, for comments that point at it.
- Do not filter the result of that search with a second pattern: it hides real matches. To check imports, parse them.
- In the tests, search for subclasses, direct constructions and route paths, not only for the name.
- Keep the old name in accepted decision records, changelogs, and any line with a date or a commit. Only live documents get the new name.
- When the search covers generated files, say for each one if it is in or out.
- Run every check of the repository that indexes paths or names: inventories, link checks, path lists.
- Merge the trunk before the review and again before the push, then repeat the search. The trunk can add the old name in a file that merges without a conflict.
