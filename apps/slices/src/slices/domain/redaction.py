"""Takes keys and passwords out of a text before anybody stores it.

Every repetition before a secret has a limit, and no pattern looks for the start of a longer name:
without that, one long line takes minutes.
"""

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass, fields, is_dataclass, replace
from enum import Enum
from typing import Any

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
    r"(?:PASS(?:WORD|WD|PHRASE)?|SECRETS?|TOKENS?(?!I[SZ])|CREDENTIALS?"
    r"|(?:API|ACCESS|PRIVATE|SECRET|AUTH|ENCRYPTION|SIGNING|MASTER)_?KEYS?)"
)
# The start of a word, also after a line break or a colour that is written as text.
START = r"(?:(?<![A-Za-z0-9_])|(?<=\\[nrt])|(?<=[0-9\[;]m))"
# A JWT has hyphens and "m" inside, so what may come before it is more exact, or a long line is slow.
JWT_START = (
    r"(?:(?<![A-Za-z0-9_-])|(?<=\n-)|(?<=\\[nrt])"
    r"|(?<=\[[0-9]m)|(?<=[\[;][0-9][0-9]m))"
)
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
    r"|hf_[A-Za-z0-9]{30,})"
    rf"|{JWT_START}eyJ[A-Za-z0-9_-]{{8,}}\.[A-Za-z0-9_-]{{8,}}\.[A-Za-z0-9_-]*"
)
AFTER_A_NAME = r"[ \t]{0,9}[:=][ \t]{0,9}"
MIXED = r"(?=[^\s0-9]{0,200}[0-9])(?=[^\sA-Za-z]{0,200}[A-Za-z])"
UUID = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
NOT_A_VARIABLE = r"(?![$<])"
CURL_USER = r"\bcurl\b(?:\\\n|[^\n]){0,500}?\s(?:-u|--user)[ =]?"

# In each of these the first group stays and the second is the value, unless `is_harmless` knows it.
NAMED_VALUES = [
    re.compile(pattern)
    for pattern in (
        (
            r"((?i:authorization)\\?[\"']?[ \t]?[:=][ \t]?\\?[\"']?"
            rf"(?i:bearer|basic|token|digest|apikey)[ \t]+){NOT_A_VARIABLE}([^\s\"'\\]{{6,}})"
        ),
        (
            r"((?i:\bbearer|\bbasic)[ \t]+)(?=[A-Za-z0-9][a-z._~+/=-]{0,200}[0-9A-Z])"
            r"([A-Za-z0-9._~+/=-]{12,})"
        ),
        rf"(://[^\s/:@]{{0,100}}:){NOT_A_VARIABLE}([^\s/@]+)(?=@)",
        # The two empty groups remember which quote is open.
        (
            rf"({CURL_USER}(?:\"(?P<double>)|'(?P<single>)|)[^\s:\"']{{1,100}}:){NOT_A_VARIABLE}"
            r"(?P<value>(?(double)[^\"\n]|(?(single)[^'\n]|[^\s\"'])){6,})"
        ),
        # API_KEY=value and API_KEY="some words", as a shell or a .env file writes them
        rf"({UPPER_NAME}[A-Z0-9_]{{0,40}}=\"){NOT_A_VARIABLE}([^\"\n]{{6,}})",
        rf"({UPPER_NAME}[A-Z0-9_]{{0,40}}=')([^'\n]{{6,}})",
        rf"({UPPER_NAME}[A-Z0-9_]{{0,40}}=)([^\s\"'$<(][^\s\"']{{5,}})",
        # OPENAI_KEY=value: other keys have such names, so the value must look like a secret
        (
            rf"(_(?:KEY|PAT)\\?[\"']?{AFTER_A_NAME}\\?[\"']?)"
            rf"({UUID}|{MIXED}(?>[A-Za-z0-9_.+/=]{{16,}})(?![\w-])"
            rf"|(?=[^\sA-Z]{{0,200}}[A-Z]){MIXED}[\w.+/=-]{{16,}})"
        ),
        # "password": "some words"
        (
            rf"((?i:pass(?:word|wd|phrase))\\?[\"']?{AFTER_A_NAME}(?P<open>\\?[\"']))"
            rf"{NOT_A_VARIABLE}(?P<value>(?:(?!(?P=open))[^\n]){{6,500}})(?=(?P=open))"
        ),
        # "name": "value" and name = 'value', also with the quotes escaped
        (
            rf"((?i:{SECRET_NAME})[\w-]{{0,40}}\\?[\"']?{AFTER_A_NAME}(?P<open>\\?[\"']))"
            rf"{NOT_A_VARIABLE}(?P<value>[^\"'\s\\]{{6,}})(?=(?P=open))"
        ),
        # name=value; in code, a comma or a call follows the value
        (
            rf"((?i:{SECRET_NAME})[\w-]{{0,40}}=){NOT_A_VARIABLE}"
            r"((?>[^\s\"'&;,()\[\]{}<>|`\\]{6,2000}))(?![,(\[)])"
        ),
        # name: value, only when the value mixes digits and letters
        (
            rf"((?i:{SECRET_NAME})[\w-]{{0,40}}{AFTER_A_NAME}){MIXED}"
            r"((?>[\w.~+/=-]{12,2000}))(?![(\[])"
        ),
        rf"((?i:pass(?:word|wd|phrase)): ){MIXED}([^\s\"',()\[\]{{}}]{{6,}})",
        (
            rf"(--(?i:[a-z-]{{0,30}}{SECRET_NAME})(?:=|[ \t]+)[\"']?)(?!-)"
            rf"{NOT_A_VARIABLE}([^\s\"']{{6,}})"
        ),
    )
]
NAME = re.compile(r"([\w-]+)\W*$")
CODE = re.compile(r"[A-Za-z_]+(?:\.[A-Za-z_]+)+")
PATH = re.compile(r"[~.]?/[\w.-]+/[\w./-]*")


def without_value(found: re.Match[str]) -> str:
    value = found["value"] if "value" in found.re.groupindex else found[2]
    return found[0] if is_harmless(found[1], value) else found[1] + REDACTED


def is_harmless(before: str, value: str) -> bool:
    """A count of tokens, a path, `password=password` and `key=settings.key` are not secrets."""
    found = NAME.search(before[-100:])
    name = found[1].lower() if found else ""
    is_count = value.isdigit() and "token" in name
    return bool(
        is_count
        or value == name
        or CODE.fullmatch(value)
        or (PATH.fullmatch(value) and not name.endswith("access_key"))
    )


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
        for pattern in NAMED_VALUES:
            text = pattern.sub(without_value, text)
        return text

    def data(self, data: Any) -> Any:
        """The same value, at any depth, without the secrets of its texts."""
        match data:
            case Enum():
                return data
            case str():
                return self.text(data)
            case tuple():
                return tuple(self.data(item) for item in data)
            case dict():
                return {key: self.data(value) for key, value in data.items()}
            case _ if is_dataclass(data) and not isinstance(data, type):
                clean = {f.name: self.data(getattr(data, f.name)) for f in fields(data)}
                return replace(data, **clean)
        return data


def known_secrets(environment: Mapping[str, str]) -> frozenset[str]:
    """The values of the variables whose name says that they are secret."""
    secret_name = re.compile(rf"{SECRET_NAME}|_(?:KEY|PAT)$", re.IGNORECASE)
    return frozenset(
        value
        for name, value in environment.items()
        if secret_name.search(name)
        and len(value) >= SHORTEST_KNOWN
        and not is_ordinary(name, value)
    )


def is_ordinary(name: str, value: str) -> bool:
    """A path, a number or a short plain word would take useful text out of every output."""
    is_word = value.isalpha() and value.islower() and len(value) <= LONGEST_PLAIN_WORD
    return is_word or value.isdigit() or is_harmless(name, value)
