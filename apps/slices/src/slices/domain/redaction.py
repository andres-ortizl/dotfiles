"""Takes keys and passwords out of a text before anybody stores it.

Every repetition before a secret has a limit, and no pattern looks for the start of a longer name:
without that, one long line takes minutes.
"""

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass, fields, replace

from slices.domain.events import EventData

REDACTED = "[redacted]"
SHORTEST_KNOWN = 8
LONGEST_PLAIN_WORD = 11

COLOUR = re.compile(r"\x1b\[[0-9;]{0,30}[A-Za-z]")
SECRET_NAME = (
    r"(?:pass(?:word|wd|phrase)|(?<![A-Za-z])pass(?![a-z])"
    r"|secrets?|tokens?(?!i[sz])|credentials?|authorization"
    r"|(?:api|access|private|secret|auth|encryption|signing|master)[_-]?keys?)"
)
UPPER_NAME = (
    r"(?:PASS(?:WORD|WD|PHRASE)?|SECRETS?|TOKENS?|CREDENTIALS?"
    r"|(?:API|ACCESS|PRIVATE|SECRET|AUTH|ENCRYPTION|SIGNING|MASTER)_?KEYS?)"
)
# The start of a word, also after a line break or a colour that is written as text.
START = r"(?:(?<![A-Za-z0-9_-])|(?<=\\[nrt])|(?<=[0-9\[;]m))"
KEY_FORMS = re.compile(
    r"-----BEGIN [A-Z ]{0,20}PRIVATE KEY-----"
    r"(?:(?s:.){1,10000}?-----END [A-Z ]{0,20}PRIVATE KEY-----"
    r"|(?:(?:\s|\\n){1,9}[A-Za-z0-9+/=]{16,})+)"
    rf"|{START}(?:"
    r"(?:AKIA|ASIA)[A-Z0-9]{16}\b"
    r"|gh[pousr]_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|glpat-[A-Za-z0-9_-]{16,}"
    r"|[sr]k[-_][A-Za-z0-9_-]{16,}"
    r"|xox[a-z]-[A-Za-z0-9-]{10,}"
    r"|AIza[A-Za-z0-9_-]{30,}"
    r"|npm_[A-Za-z0-9]{30,}"
    r"|pypi-[A-Za-z0-9_-]{30,}"
    r"|hf_[A-Za-z0-9]{30,}"
    r"|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*)"
)
AFTER_A_NAME = r"[ \t]{0,9}[:=][ \t]{0,9}"
MIXED = r"(?=[^\s0-9]{0,200}[0-9])(?=[^\sA-Za-z]{0,200}[A-Za-z])"
CODE = re.compile(r"[A-Za-z_]+(?:\.[A-Za-z_]+)+")

# In each of these the first group stays and the rest is the secret.
IN_CONTEXT = [
    re.compile(pattern)
    for pattern in (
        (
            r"((?i:authorization)\\?[\"']?[ \t]?[:=][ \t]?\\?[\"']?"
            r"(?i:bearer|basic|token|digest|apikey)[ \t]+)[^\s\"'\\]{6,}"
        ),
        r"((?i:\bbearer|\bbasic)[ \t]+)(?=[a-z._~+/=-]{0,200}[0-9A-Z])[A-Za-z0-9._~+/=-]{12,}",
        r"(://[^\s/:@]{0,100}:)[^\s/@]+(?=@)",
        r"(\bcurl\b[^\n]{0,500}?\s(?:-u|--user)[ =]?[\"']?[^\s:\"']{1,100}:)[^\s\"']{6,}",
        # API_KEY=value and API_KEY="some words", as a shell or a .env file writes them
        rf"({UPPER_NAME}[A-Z0-9_]{{0,40}}=\")[^\"$\n][^\"\n]{{5,}}",
        rf"({UPPER_NAME}[A-Z0-9_]{{0,40}}=')[^'\n]{{6,}}",
        rf"({UPPER_NAME}[A-Z0-9_]{{0,40}}=)[^\s\"'$<(][^\s\"']{{5,}}",
        rf"(_(?:KEY|PAT)=[\"']?){MIXED}[A-Za-z0-9_.+/=-]{{16,}}",
        # "name": "value" and name = 'value', also with the quotes escaped
        (
            rf"((?i:{SECRET_NAME})[\w-]{{0,40}}\\?[\"']?{AFTER_A_NAME}(\\?[\"']))"
            r"(?!\$|<)[^\"'\s\\]{6,}(?=\2)"
        ),
        # name: value, only when the value mixes digits and letters
        (
            rf"((?i:{SECRET_NAME})[\w-]{{0,40}}{AFTER_A_NAME}){MIXED}"
            r"(?>[\w.~+/=-]{12,2000})(?![(\[])"
        ),
        rf"((?i:pass(?:word|wd|phrase)): ){MIXED}[^\s\"',()\[\]{{}}]{{6,}}",
        rf"(--(?i:[a-z-]{{0,30}}{SECRET_NAME})(?:=|[ \t]+)[\"']?)(?![-$<])[^\s\"']{{6,}}",
    )
]
# name=value; in code, a comma or a call follows the value
NAME_AND_VALUE = re.compile(
    rf"((?i:{SECRET_NAME})[\w-]{{0,40}})=(?>([^\s\"'&;,()\[\]{{}}<>$|`\\]{{6,2000}}))(?![,(\[)])"
)


def without_value(found: re.Match[str]) -> str:
    """A count of tokens, `password=password` and `key=settings.key` are not secrets."""
    name, value = found[1], found[2]
    is_count = value.isdigit() and "token" in name.lower()
    if is_count or value == name or CODE.fullmatch(value):
        return found[0]
    return f"{name}={REDACTED}"


@dataclass(frozen=True)
class Redactor:
    """Knows the usual forms of a secret, and the exact ones that somebody gives it."""

    known: Collection[str] = ()

    def text(self, text: str) -> str:
        """The text without secrets, and without the colours that could part a name from its value."""
        text = COLOUR.sub("", text)
        for secret in sorted(self.known, key=len, reverse=True):
            text = text.replace(secret, REDACTED)
        text = KEY_FORMS.sub(REDACTED, text)
        text = NAME_AND_VALUE.sub(without_value, text)
        for pattern in IN_CONTEXT:
            text = pattern.sub(rf"\1{REDACTED}", text)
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
    secret_name = re.compile(rf"{SECRET_NAME}|_(?:KEY|PAT)$", re.IGNORECASE)
    return frozenset(
        value
        for name, value in environment.items()
        if secret_name.search(name)
        and len(value) >= SHORTEST_KNOWN
        and not is_ordinary(value)
    )


def is_ordinary(value: str) -> bool:
    """A path, a number or a short plain word would take useful text out of every output."""
    is_path = value.startswith(("/", "~")) and not re.search(r"[+=]", value)
    is_word = value.isalpha() and value.islower() and len(value) <= LONGEST_PLAIN_WORD
    return (is_path and value.count("/") > 1) or value.isdigit() or is_word
