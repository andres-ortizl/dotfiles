import ast
from pathlib import Path

import pytest

import atelier

PACKAGE = Path(atelier.__file__).parent
# `usecases` reads and writes files itself: to install the roles is nothing else.
ALLOWED = {
    "domain": {"domain"},
    "ports.py": {"domain"},
    "harnesses": {"domain", "ports", "harnesses"},
    "usecases": {"domain", "ports", "harnesses", "usecases"},
}


def own_imports(layer: str) -> set[str]:
    place = PACKAGE / layer
    files = list(place.rglob("*.py")) if place.is_dir() else [place]
    trees = [ast.parse(file.read_text()) for file in files]
    modules = {
        node.module or ""
        for tree in trees
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
    }
    return {name.split(".")[1] for name in modules if name.startswith("atelier.")}


@pytest.mark.parametrize("layer", ALLOWED)
def test_a_layer_imports_only_what_it_may(layer):
    assert own_imports(layer) <= ALLOWED[layer]


def test_the_domain_reads_no_files():
    text = "".join(path.read_text() for path in (PACKAGE / "domain").glob("*.py"))
    assert "pathlib" not in text and "open(" not in text
