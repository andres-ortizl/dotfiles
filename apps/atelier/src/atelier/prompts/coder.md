$line

# $title

$facts

## Steps

$steps

At a red flag of the general rules, or when a check of the plan is wrong, stop: hand in the report with `stop` and without `head`.

## Hand in

Write the report as JSON to `$report`, then run this command alone:

```sh
$submit
```

`submit` runs the checks above on your commit and prints what is wrong. It can take minutes, so give it a timeout of 10 minutes. Each check may take 9 minutes. When all of them together need more than 10, run it in the background and wait for it. After a refusal, fix the cause, commit, and submit again.

The report has these fields. Lists can be empty.

```json
{
  "summary": "What changed, in one or two sentences.",
  "head": "the full SHA of your last commit",
  "tests": [
    {
      "file": "tests/test_new.py",
      "change": null,
      "output": "How this new test failed before your change. For behaviour that already existed, put in `change` how you broke the code to see it fail."
    }
  ],
  "paid_checks": [],
  "decisions": [
    {
      "chosen": "what you chose",
      "over": "the other options",
      "why": "the reason",
      "revert": "how to go back"
    }
  ],
  "notices": [
    {
      "text": "Friction that cost you time.",
      "scope": "repo",
      "fix": "what would prevent it, or null"
    }
  ],
  "not_checked": "What you did not run or verify, and the risk."
}
```

- `tests` has one entry for each test file that you added.
- `paid_checks` has one entry for each check marked `(paid)`: `{"id": "AC2", "passed": true, "evidence": "the output"}`. Run each one once.
- `scope` is `slice`, `repo`, `tooling` or `product`.
- `stop` is `{"gate": "the decision that is needed", "reason": "why you cannot go on"}`.

Your last message: the line that `submit` printed.
