"""Takes keys and passwords out of a text before anybody stores it."""

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass, fields, replace

from slices.domain.events import EventData

REDACTED = "[redacted]"
SHORTEST_KNOWN = 8

SECRET_NAME = (
    r"(?:pass(?:word|wd|phrase)|(?<![A-Za-z])pass(?![a-z])"
    r"|secrets?|tokens?|credentials?|authorization"
    r"|(?:api|access|private|secret|auth|encryption|signing|master)[_-]?keys?)"
)
UPPER_NAME = (
    r"(?:PASS(?:WORD|WD|PHRASE)?|SECRETS?|TOKENS?|CREDENTIALS?"
    r"|(?:API|ACCESS|PRIVATE|SECRET|AUTH|ENCRYPTION|SIGNING|MASTER)_?KEYS?)"
)
KEY_FORMS = re.compile(
    r"-----BEGIN [A-Z ]{0,20}PRIVATE KEY-----"
    r"(?:(?s:.){1,10000}?-----END [A-Z ]{0,20}PRIVATE KEY-----|(?:(?:\s|\\n){1,9}[A-Za-z0-9+/=]{16,})+)"
    r"|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"
    r"|\bgh[pousr]_[A-Za-z0-9]{20,}"
    r"|\bgithub_pat_[A-Za-z0-9_]{20,}"
    r"|\bglpat-[A-Za-z0-9_-]{16,}"
    r"|\b[sr]k[-_][A-Za-z0-9_-]{16,}"
    r"|\bxox[a-z]-[A-Za-z0-9-]{10,}"
    r"|\bAIza[A-Za-z0-9_-]{30,}"
    r"|\bnpm_[A-Za-z0-9]{30,}"
    r"|\bpypi-[A-Za-z0-9_-]{30,}"
    r"|\bhf_[A-Za-z0-9]{30,}"
    r"|\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*"
)
# In each of these the first group stays and the rest is the secret. Every repetition before the
# secret has a limit, and the start of a longer name is left out: without that, one long line
# takes minutes.
IN_CONTEXT = [
    re.compile(pattern)
    for pattern in (
        r"((?i:\bbearer|\bbasic)\s+)[A-Za-z0-9._~+/=-]{12,}",
        r"(://[^\s/:@]{0,100}:)[^\s/@]+(?=@)",
        # API_KEY=value, as a shell or a .env file writes it
        rf"({UPPER_NAME}[A-Z0-9_]{{0,40}}=[\"']?)[^\s\"'$<(&;|]{{6,}}",
        # "name": "value" and name = 'value'
        rf"((?i:{SECRET_NAME})[\w-]{{0,40}}[\"']?[ \t]{{0,9}}[:=][ \t]{{0,9}}([\"']))(?!\$|<)[^\"'\s]{{6,}}(?=\2)",
        # name=value; in code, a comma, a call or an attribute follows the value
        rf"((?i:{SECRET_NAME})[\w-]{{0,40}}=)(?>[\w~+/=-]{{6,2000}})(?![.,(\[)])",
        # name: value, only when it mixes digits and letters
        (
            rf"((?i:{SECRET_NAME})[\w-]{{0,40}}[ \t]{{0,9}}[:=][ \t]{{0,9}})(?=[A-Za-z._~+/=-]{{0,200}}[0-9])"
            r"(?=[0-9._~+/=-]{0,200}[A-Za-z])(?>[\w.~+/=-]{12,2000})(?![(\[])"
        ),
        rf"(--(?i:[a-z-]{{0,30}}{SECRET_NAME})(?:=|\s+)[\"']?)(?![-$<])[^\s\"']{{6,}}",
    )
]


@dataclass(frozen=True)
class Redactor:
    """Knows the usual forms of a secret, and the exact ones that somebody gives it."""

    known: Collection[str] = ()

    def text(self, text: str) -> str:
        for secret in sorted(self.known, key=len, reverse=True):
            text = text.replace(secret, REDACTED)
        text = KEY_FORMS.sub(REDACTED, text)
        for pattern in IN_CONTEXT:
            text = pattern.sub(lambda found: found[1] + REDACTED, text)
        return text

    def data(self, data: EventData) -> EventData:
        changes = {}
        for field in fields(data):
            value = getattr(data, field.name)
            if isinstance(value, str) and (clean := self.text(value)) != value:
                changes[field.name] = clean
        return replace(data, **changes)


def known_secrets(environment: Mapping[str, str]) -> frozenset[str]:
    """The values of the variables whose name says that they are secret."""
    return frozenset(
        value
        for name, value in environment.items()
        if re.search(SECRET_NAME, name, re.IGNORECASE)
        and len(value) >= SHORTEST_KNOWN
        and not value.startswith("/")
        and not value.isdigit()
    )
