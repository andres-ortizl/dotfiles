"""What a command printed, as text that a file can hold."""

from pathlib import Path

LONGEST_OUTPUT = 2_000_000
LONGEST_LINE = 10_000


def read_output(path: Path) -> str:
    """The end of a very long output, from the start of a line; the end says why a command failed."""
    try:
        with path.open("rb") as file:
            size = file.seek(0, 2)
            left_out = max(0, size - LONGEST_OUTPUT)
            file.seek(left_out)
            if left_out:
                left_out += len(file.readline(LONGEST_LINE))
            content = file.read()
    except OSError as error:
        return f"[the output is lost: {error.strerror}]\n"
    text = content.decode(errors="replace")
    return f"[the first {left_out} bytes are left out]\n{text}" if left_out else text


def clean(text: str) -> str:
    """JSON can carry halves of characters that no file can hold."""
    return text.encode(errors="replace").decode()
