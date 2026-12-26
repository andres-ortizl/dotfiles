"""Every harness we know; a new one is its own module and its lines here."""

from atelier.infrastructure.harnesses.claude import Claude
from atelier.infrastructure.harnesses.opencode import OpenCode
from atelier.infrastructure.harnesses.pi import Pi
from atelier.ports import Harness, HookReader

HARNESSES: dict[str, Harness] = {
    "claude": Claude(),
    "opencode": OpenCode(),
    "pi": Pi(),
}
HOOK_READERS: dict[str, HookReader] = {"claude": Claude(), "pi": Pi()}
