import ast
from pathlib import Path

import pytest

import slices

PACKAGE = Path(slices.__file__).parent

# A new entry is a decision: the domain is pure, and only adapters reach files, processes or the network.
ALLOWED = {
    "domain": {
        "collections.abc",
        "dataclasses",
        "datetime",
        "enum",
        "hashlib",
        "re",
        "shlex",
        "typing",
        "slices.domain",
    },
    "ports": {
        "collections.abc",
        "contextlib",
        "pathlib",
        "typing",
        "atelier.harness",
        "slices.domain",
    },
    "usecases": {
        "atelier.harness",
        "collections.abc",
        "concurrent.futures",
        "dataclasses",
        "datetime",
        "pathlib",
        "time",
        "slices.domain",
        "slices.ports",
        "slices.usecases",
    },
    "rendering": {
        "collections.abc",
        "html",
        "importlib.resources",
        "os",
        "shlex",
        "string",
        "sys",
        "typing",
        "rich",
        "slices.domain",
        "slices.usecases.assign",
        "slices.rendering",
        "slices.usecases.queries",
        "slices.usecases.track",
    },
}
FILE_ACCESS = {
    "chmod",
    "cwd",
    "exists",
    "glob",
    "hardlink_to",
    "home",
    "is_dir",
    "is_file",
    "is_symlink",
    "iterdir",
    "lstat",
    "mkdir",
    "open",
    "read_bytes",
    "read_text",
    "rename",
    "resolve",
    "rglob",
    "rmdir",
    "stat",
    "symlink_to",
    "touch",
    "unlink",
    "walk",
    "write_bytes",
    "write_text",
}


def nodes(layer: str) -> list[ast.AST]:
    """The syntax tree of a layer, which is a folder or one file."""
    folder = PACKAGE / layer
    files = list(folder.rglob("*.py")) if folder.is_dir() else [PACKAGE / f"{layer}.py"]
    assert files, f"no files in {layer}"
    return [node for file in files for node in ast.walk(ast.parse(file.read_text()))]


def imports(layer: str) -> set[str]:
    found: set[str] = set()
    for node in nodes(layer):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            found.add("." * node.level + (node.module or ""))
    return found


@pytest.mark.parametrize("layer", ALLOWED)
def test_a_layer_imports_only_what_it_may(layer):
    outside = {
        name
        for name in imports(layer)
        if not any(f"{name}.".startswith(f"{module}.") for module in ALLOWED[layer])
    }
    assert outside == set()


def test_adapters_do_not_know_the_use_cases():
    own = {name for name in imports("infrastructure") if name.startswith("slices")}
    assert {name.split(".")[1] for name in own} <= {"domain", "ports", "infrastructure"}


@pytest.mark.parametrize("layer", ["domain", "ports", "usecases"])
def test_only_adapters_touch_files(layer):
    called = {
        node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id
        for node in nodes(layer)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute | ast.Name)
    }
    assert called & FILE_ACCESS == set()
