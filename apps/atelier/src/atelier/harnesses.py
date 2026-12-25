"""Every harness we can read; a new one is its own module and one line here."""

from atelier.claude import Claude
from atelier.harness import Harness
from atelier.pi import Pi

HARNESSES: dict[str, Harness] = {"claude": Claude(), "pi": Pi()}
