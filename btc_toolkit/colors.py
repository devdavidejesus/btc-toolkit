"""
Shared terminal color helpers.

ANSI colors auto-disable when output is not a TTY (e.g. piped or redirected),
so JSON and --raw output stay clean. Setting NO_COLOR to any non-empty value
disables them everywhere (https://no-color.org).
"""

import os
import sys

_USE_COLOR = sys.stdout is not None and sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def _c(code: str, text: str) -> str:
    if not _USE_COLOR:
        return text
    return f"\033[{code}m{text}\033[0m"


def green(t: str) -> str:
    return _c("32", t)


def yellow(t: str) -> str:
    return _c("33", t)


def red(t: str) -> str:
    return _c("31", t)


def cyan(t: str) -> str:
    return _c("36", t)


def orange(t: str) -> str:
    """Bitcoin orange, from the 256-colour palette (#ff8700): the banner."""
    return _c("38;5;208", t)


def dim(t: str) -> str:
    return _c("2", t)


def bold(t: str) -> str:
    return _c("1", t)
