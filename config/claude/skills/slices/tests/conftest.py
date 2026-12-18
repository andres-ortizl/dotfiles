"""Fixtures: the real `slices` script runs as a subprocess; `gh` is a fake executable that replays canned JSON."""

import json
import os
import stat
import subprocess
from pathlib import Path

import pytest

SLICES = Path(__file__).resolve().parent.parent / "slices"

FAKE_GH = """#!/usr/bin/env python3
import json, os, sys
line = " ".join(sys.argv[1:])
fixtures = json.load(open(os.environ["FAKE_GH_FIXTURES"]))
for entry in fixtures:
    if all(part in line for part in entry["match"]):
        sys.stdout.write(json.dumps(entry["out"]))
        sys.exit(entry.get("rc", 0))
sys.stderr.write("fake gh: no fixture for " + line + "\\n")
sys.exit(1)
"""

HEAD = "a" * 40


class Fake:
    """Canned gh answers for one test; the earliest matching fixture wins."""

    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.bin = tmp / "bin"
        self.bin.mkdir()
        gh = self.bin / "gh"
        gh.write_text(FAKE_GH)
        gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
        self.fixtures: list[dict] = []
        self.path = tmp / "fixtures.json"

    def add(self, *match: str, out, rc: int = 0) -> None:
        self.fixtures.append({"match": list(match), "out": out, "rc": rc})

    def pr(
        self,
        number: int,
        *,
        repo: str = "o/r",
        state: str = "OPEN",
        base: str = "dev",
        ref: str | None = None,
        head: str = HEAD,
        draft: bool = False,
        mergeable: str = "MERGEABLE",
        checks: list[dict] | None = None,
        score: int | None = 5,
        reviewed: str | None = HEAD,
        threads: int = 0,
        behind: int = 0,
        merge_commit: str | None = None,
        mergeable_retry: str | None = None,
        merge_base: str = "m" * 40,
        moved: dict | None = None,
        pr_files: list[str] | None = None,
        parent_prs: list[dict] | None = None,
        default_branch: str = "dev",
        thread_page2: int = 0,
        base_protected: bool = False,
    ) -> None:
        ref = ref or f"branch-{number}"
        if thread_page2:
            more = [
                {
                    "isResolved": False,
                    "comments": {"nodes": [{"author": {"login": "greptile-apps"}}]},
                }
                for _ in range(thread_page2)
            ]
            self.add(
                f"n={number} -f",
                "after=c1",
                out={
                    "data": {
                        "repository": {
                            "pullRequest": {
                                "reviewThreads": {
                                    "pageInfo": {
                                        "hasNextPage": False,
                                        "endCursor": None,
                                    },
                                    "nodes": more,
                                }
                            }
                        }
                    }
                },
            )
        if checks is None:
            checks = [{"name": "test", "status": "COMPLETED", "conclusion": "SUCCESS"}]
        self.add(
            f"repo view {repo} --json defaultBranchRef",
            out={"defaultBranchRef": {"name": default_branch}},
        )
        self.add(f"repos/{repo}/branches/{base}", out={"protected": base_protected})
        self.add(f"pr list --repo {repo} --head {base}", out=parent_prs or [])
        self.add(
            f"pr view {number} --repo {repo} --json mergeable",
            out={"mergeable": mergeable_retry or mergeable},
        )
        self.add(
            f"pr view {number} --repo {repo} --json state",
            out={
                "state": state,
                "isDraft": draft,
                "baseRefName": base,
                "headRefName": ref,
                "headRefOid": head,
                "mergeable": mergeable,
                "mergeCommit": {"oid": merge_commit} if merge_commit else None,
                "statusCheckRollup": checks,
            },
        )
        comments = []
        if score is not None:
            body = f"Confidence Score: {score}/5"
            if reviewed:
                body += f"\nLast reviewed commit: [x](https://github.com/{repo}/commit/{reviewed})"
            comments = [{"user": {"login": "greptile-apps[bot]"}, "body": body}]
        self.add(f"repos/{repo}/issues/{number}/comments", out=[comments])
        nodes = [
            {
                "isResolved": False,
                "comments": {"nodes": [{"author": {"login": "greptile-apps"}}]},
            }
            for _ in range(threads)
        ]
        nodes.append(
            {
                "isResolved": False,
                "comments": {"nodes": [{"author": {"login": "a-human"}}]},
            }
        )
        nodes.append(
            {
                "isResolved": True,
                "comments": {"nodes": [{"author": {"login": "greptile-apps"}}]},
            }
        )
        self.add(
            f"n={number} -f",
            "graphql",
            out={
                "data": {
                    "repository": {
                        "pullRequest": {
                            "reviewThreads": {
                                "pageInfo": {
                                    "hasNextPage": bool(thread_page2),
                                    "endCursor": "c1",
                                },
                                "nodes": nodes,
                            }
                        }
                    }
                }
            },
        )
        self.add(
            f"repos/{repo}/compare/{base}...{head}",
            out={"behind_by": behind, "merge_base_commit": {"sha": merge_base}},
        )
        self.add(
            f"repos/{repo}/compare/{merge_base}...{base}",
            out=moved or {"ahead_by": 0, "files": []},
        )
        self.add(
            f"repos/{repo}/pulls/{number}/files",
            out=[[{"filename": name} for name in pr_files or []]],
        )

    def run(
        self, *args: str, extra_env: dict | None = None
    ) -> subprocess.CompletedProcess:
        self.path.write_text(json.dumps(self.fixtures))
        env = {
            **os.environ,
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "FAKE_GH_FIXTURES": str(self.path),
        }
        env.pop("NO_COLOR", None)
        env["SLICES_RETRY_SLEEP"] = "0"
        env.update(extra_env or {})
        return subprocess.run(
            [str(SLICES), *args], capture_output=True, text=True, env=env
        )

    def status(self, *args: str) -> dict:
        done = self.run("status", "--json", *args)
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout)


@pytest.fixture
def fake(tmp_path: Path) -> Fake:
    return Fake(tmp_path)


def blockers(data: dict, number: int) -> list[str]:
    pr = next(p for p in data["prs"] if p["pr"] == number)
    return [b["kind"] for b in pr["blockers"]]


SCHEMAS = SLICES.parent / "schemas"


def load_schema(name: str) -> dict:
    return json.loads((SCHEMAS / f"{name}.json").read_text())


def validate(
    value, schema: dict, path: str = "$", root: dict | None = None
) -> list[str]:
    """The JSON Schema subset the schemas use: type, enum, const, pattern, required, properties, items, additionalProperties."""
    import re

    root = root or schema
    if "$ref" in schema:
        target = root
        for part in schema["$ref"].removeprefix("#/").split("/"):
            target = target[part]
        return validate(value, target, path, root)
    kinds = {
        "object": dict,
        "array": list,
        "string": str,
        "integer": int,
        "boolean": bool,
        "number": (int, float),
        "null": type(None),
    }
    want = schema.get("type")
    wants = [want] if isinstance(want, str) else want or []
    if wants and not any(
        isinstance(value, kinds[w])
        and not (w in ("integer", "number") and isinstance(value, bool))
        for w in wants
    ):
        return [f"{path}: {value!r} is not {want}"]
    errors = []
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: {value!r} not in {schema['enum']}")
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: {value!r} is not {schema['const']!r}")
    if (
        "pattern" in schema
        and isinstance(value, str)
        and not re.search(schema["pattern"], value)
    ):
        errors.append(f"{path}: {value!r} does not match {schema['pattern']}")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}: missing {key}")
        props = schema.get("properties", {})
        for key, item in value.items():
            if key in props:
                errors += validate(item, props[key], f"{path}.{key}", root)
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}: unexpected {key}")
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            errors += validate(item, schema["items"], f"{path}[{i}]", root)
    return errors
