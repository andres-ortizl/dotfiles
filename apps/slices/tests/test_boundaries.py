import ast
import sys
from pathlib import Path

import pytest

import slices

PACKAGE = Path(slices.__file__).parent
OUTSIDE = {"fcntl", "os", "shutil", "socket", "subprocess", "time"}


def imports(layer: str) -> set[str]:
    """Every module that a layer (a folder or one file) imports."""
    folder = PACKAGE / layer
    files = list(folder.rglob("*.py")) if folder.is_dir() else [PACKAGE / f"{layer}.py"]
    assert files, f"no files in {layer}"
    found: set[str] = set()
    for file in files:
        for node in ast.walk(ast.parse(file.read_text())):
            if isinstance(node, ast.Import):
                found |= {alias.name for alias in node.names}
            elif isinstance(node, ast.ImportFrom):
                assert not node.level, f"{file}: relative import"
                found.add(node.module or "")
    return found


@pytest.mark.parametrize(
    ("layer", "allowed"),
    [
        ("domain", {"domain"}),
        ("ports", {"domain"}),
        ("usecases", {"domain", "ports"}),
        ("infrastructure", {"domain", "ports"}),
        ("rendering", {"domain"}),
    ],
)
def test_a_layer_imports_only_the_layers_below_it(layer, allowed):
    own = {name for name in imports(layer) if name.split(".")[0] == "slices"}
    assert {name.split(".")[1] for name in own} <= allowed


def test_the_domain_has_no_libraries_and_touches_nothing_outside():
    roots = {name.split(".")[0] for name in imports("domain")} - {"slices"}
    assert roots <= sys.stdlib_module_names - OUTSIDE


def test_use_cases_reach_the_outside_only_through_ports():
    # A use case may wait, but it takes the clock as an argument.
    roots = {name.split(".")[0] for name in imports("usecases")} - {"slices"}
    assert roots <= sys.stdlib_module_names - (OUTSIDE - {"time"})
