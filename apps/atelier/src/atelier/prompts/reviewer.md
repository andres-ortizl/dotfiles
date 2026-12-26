$line

# $title

$facts

## Steps

$steps

`submit` already ran the checks at the head, and they passed; do not run them again. Ask instead whether they prove the goal, and try what they leave out. Run only the tests that your own question needs.

## Hand in

Write the report as JSON to `$report`, then run this command alone:

```sh
$submit
```

After a refusal, fix the field that it names and submit again.

The report has these fields. Lists can be empty, except `probes` in round 1.

```json
{
  "head": "the full SHA that you reviewed",
  "verdict": "fix",
  "findings": [
    {
      "severity": "P1",
      "title": "A short name for the problem",
      "location": "path/file.py:12",
      "what": "What this code is, for a reader with no context.",
      "problem": "The input or the situation, and the wrong result.",
      "consequence": "What happens if we leave it.",
      "fix": "The change that you propose."
    }
  ],
  "probes": [
    {
      "target": "the reader, guard or state that you tried",
      "input": "what you gave it",
      "result": "what it did"
    }
  ],
  "rules": [
    {
      "file": "the file of rules that you read",
      "result": "which rules apply, and pass or the finding"
    }
  ],
  "notices": [
    {
      "text": "Friction that cost you time.",
      "scope": "tooling",
      "fix": null
    }
  ],
  "not_checked": "What you did not review or verify."
}
```

- `verdict` is `ship` when no P0 or P1 is open, and `fix` when one is.
- `severity` is `P0` (blocks), `P1` (must fix) or `P2` (should fix).
- `scope` is `slice`, `repo`, `tooling` or `product`.

Your last message: the line that `submit` printed.
