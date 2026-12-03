"""
btc-toolkit's test suite. It runs offline: every API call is mocked, and a request to anything but this machine
fails the test loudly instead of reaching mempool.space unnoticed.
"""

from typing import Any
from urllib.parse import urlsplit

from btc_toolkit import api

_real_urlopen = api._urlopen


def _offline_urlopen(req: Any, timeout: float) -> Any:
    host = urlsplit(req.full_url).hostname or ""
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise AssertionError(f"the test suite tried to reach the network: {req.full_url}")
    return _real_urlopen(req, timeout)


api._urlopen = _offline_urlopen
