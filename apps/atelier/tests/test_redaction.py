"""Every secret here is invented, and split so that no scanner takes it for a real one."""

from time import perf_counter

import pytest

from atelier.domain.events import Actor, Draft, NoteAdded, NoticeRaised, Scope
from atelier.domain.redaction import REDACTED, Redactor, known_secrets
from atelier.usecases.record_events import record_events

LETTERS = "aB3dE5gH7jK9mN1pQ3sT5vW7yZ9bC2dF4"
PRIVATE = "PRIVATE" + " KEY-----"
KEY_LINES = "MIIEow" + LETTERS + "\n" + LETTERS + "="


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ("AK" + "IAABCDEFGHIJKLMNOP", None),
        ("gh" + "p_" + LETTERS, None),
        ("github" + "_pat_" + LETTERS, None),
        ("sk" + "-ant-api03-" + LETTERS, None),
        ("sk" + "-lf-" + LETTERS, None),
        ("xox" + "b-1234567890-abc", None),
        ("AI" + "za" + LETTERS, None),
        (f"eyJ{LETTERS}.eyJ{LETTERS}.{LETTERS}", None),
        (f"-----BEGIN RSA {PRIVATE}\n{KEY_LINES}\n-----END RSA {PRIVATE}", None),
        (f"-----BEGIN {PRIVATE}\n{KEY_LINES}\n", None),
        ("curl -H 'Authorization: Bearer abcdefghijklmnop'", "abcdefghijklmnop"),
        ("Authorization: Basic dXNlcjpwYXNz", "dXNlcjpwYXNz"),
        ("postgres://app:hunter22@db/app", "hunter22"),
        ("redis://:hunter22@cache", "hunter22"),
        ("export DB_PASSWORD=hunterhunter", "hunterhunter"),
        ("DB_PASS='hunter22' ./run", "hunter22"),
        ('{"client_secret": "hunterhunter"}', "hunterhunter"),
        ("'api_key' = 'hunterhunter'", "hunterhunter"),
        ("curl 'https://x.test/?access_token=hunterhunter&a=1'", "hunterhunter"),
        ("token: abc123def456ghi", "abc123def456ghi"),
        ("mysql --password hunter22 db", "hunter22"),
        ("tool --api-key=hunter22", "hunter22"),
        ("\x1b[32mgh" + "p_" + LETTERS + "\x1b[0m", "p_" + LETTERS),
        ("\\u001b[32mgh" + "p_" + LETTERS, "p_" + LETTERS),
        ('{"log": "line\\ngh' + "p_" + LETTERS + '"}', "p_" + LETTERS),
        ('\x1b[34m"password"\x1b[0m: \x1b[32m"hunterhunter"\x1b[0m', "hunterhunter"),
        ('curl -d "{\\"password\\":\\"hunterhunter\\"}"', "hunterhunter"),
        ('DB_PASSWORD="correct horse battery"', "horse"),
        ("DB_PASSWORD=hunter22&horse", "horse"),
        ("DB_PASSWORD=ab$cdefghi123", "cdefghi"),
        ("password=p@ssw0rd!hunter", "ssw0rd"),
        ("password: hunter22", "hunter22"),
        ("Authorization: token 0123456789abcdef", "0123456789abcdef"),
        ("OPENAI_KEY=0123456789abcdef", "0123456789abcdef"),
        ("GITHUB_PAT=0123456789abcdef", "0123456789abcdef"),
        ("-gh" + "p_" + LETTERS, "p_" + LETTERS),
        ("key-gh" + "p_" + LETTERS, "p_" + LETTERS),
        (f"\n-eyJ{LETTERS}.eyJ{LETTERS}.x", LETTERS),
        ("curl -sS \\\n  -u admin:hunterhunter", "hunterhunter"),
        ("curl -u 'admin:correct horse battery'", "horse"),
        ("DD_APP_KEY: 0123456789abcdef", "0123456789abcdef"),
        ('{"OPENAI_KEY": "0123456789abcdef"}', "0123456789abcdef"),
        ("APP_KEY=01234567-89ab-cdef-0123-456789abcdef", "0123-456789abcdef"),
        ('{"password": "correct horse battery"}', "horse"),
        ("password=ab$cdefghi123", "cdefghi"),
        ("OPENAI_KEY=aB3dE5-gH7jK9_mN1pQ3sT5", "gH7jK9"),
        ("\\u001b[0;32mgh" + "p_" + LETTERS, "p_" + LETTERS),
        ('curl -u "admin:correct horse battery"', "horse"),
        ("password=hunter22$horse", "horse"),
        ("AWS_SECRET_ACCESS_KEY=/abc/defGHI123", "defGHI123"),
        ("curl -sS -u admin:hunterhunter https://x.test", "hunterhunter"),
    ],
)  # fmt: skip
def test_a_secret_goes_away(text, secret):
    clean = Redactor().text(f"before {text} after")
    assert REDACTED in clean
    assert (secret or text) not in clean
    assert clean.startswith("before ") and "after" in clean


@pytest.mark.parametrize(
    "text",
    [
        "def login(token: str, password: str | None = None) -> Token:",
        "client = Client(api_key=settings.api_key, token=get_token())",
        "    password=password,",
        "TOKEN=$(pass show x)",
        "max_tokens=128000 total_tokens=1234567 pad_token_id=128001",
        "tokenizer=AutoTokenizer tokenized=somewhere",
        "password=password",
        "api_key=settings.api_key",
        'curl -H "Authorization: Bearer $GITHUB_TOKEN" -u $USERNAME:$PASSWORD',
        "SSH_KEY=/home/dev/keys/id_ed25519 CACHE_KEY=user-list-2-of-the-page",
        "SECRET_FILE=/run/secrets/app",
        "MAX_TOKENS=128000 TOKENIZERS_PARALLELISM=disabled",
        "API_KEY=settings.API_KEY",
        "Basic Authentication",
        "postgres://app:${DB_PASSWORD}@db/app",
        "it uses basic authentication and a bearer certificate",
        "docker run -u 1000:1000 image; rsync -u host:folder/file .",
        "CACHE_KEY=user-list PRIMARY_KEY=identifier",
        "EMPTY_SECRET=\n12-another-line-of-text",
        "used 12345 tokens: 300 in, 20 out",
        "26 passed, 2 failed in 3.31s",
        "AC1 -> pass: the tests of the loop",
        "see https://example.com/a:b and git@github.com:o/r.git",
        "tests/test_tokens.py::test_secret_name PASSED",
        "commit 0e96746f1e0c2d3b4a5968778695a4b3c2d1e0f9",
        f"the header is -----BEGIN {PRIVATE} and then base64",
    ],
)
def test_other_text_stays(text):
    assert Redactor().text(text).replace(REDACTED, "") == text


def test_the_secrets_of_the_environment_are_known():
    environment = {
        "SERVICE_TOKEN": "plain words here",
        "SSH_KEY_PATH": "/keys/id",
        "PRIVATE_KEY_FILE": "/home/dev/key",
        "MAX_OUTPUT_TOKENS": "64000000",
        "SHORT_SECRET": "yes",
        "DB_PASSWORD": "postgres",
        "OPENAI_KEY": "/slash+and+more=",
        "AWS_SECRET_ACCESS_KEY": "/abc/defGHI123",
        "EDITOR": "some editor",
    }
    known = known_secrets(environment)
    assert known == {"plain words here", "/slash+and+more=", "/abc/defGHI123"}
    assert Redactor(known).text("say plain words here") == f"say {REDACTED}"


def test_a_loop_stores_no_secret(folder, now):
    folder.redactor = Redactor({"plain words here"})
    drafts = [
        Draft(NoteAdded("a", evidence="plain words here"), Actor.MAIN),
        Draft(NoticeRaised("DB_PASSWORD=hunterhunter", Scope.REPO), Actor.USER),
    ]
    events = record_events(drafts, folder, lambda: now)
    folder.keep_output("C1", folder.stage_output("plain words here\n"))
    files = [path.read_text() for path in folder.path.rglob("*") if path.is_file()]
    assert not any("plain words" in text or "hunter" in text for text in files)
    assert tuple(events) == folder.load().events


PIECES = [
    "a-",
    "-",
    "token",
    "token=a",
    "PASS_",
    "eyJa-",
    "0meyJaaaaaaaa",
    "'password': '",
    "_KEY=",
    "curl ",
    "\x1b[",
    "eyJaaaaaaaaa.",
    "x://",
    "A ",
]


@pytest.mark.parametrize("piece", PIECES)
def test_the_time_grows_with_the_length_and_not_faster(piece):
    """Output can be one line of megabytes; four times the text may not take sixteen times longer."""

    def seconds(length: int) -> float:
        text = piece * (length // len(piece))
        times = []
        for _ in range(3):
            start = perf_counter()
            Redactor().text(text)
            times.append(perf_counter() - start)
        return min(times)

    assert seconds(40_000) < 9 * seconds(10_000)
