"""
Shared Mempool.space API client.

Centralizes all HTTP communication with the Mempool.space REST API.
Every subcommand uses this module instead of duplicating connection logic.

Transient failures (HTTP 429, 500, 502, 503, 504, network errors) are
retried up to 3 attempts with exponential backoff. Definitive client errors (400, 404)
are never retried.

No external dependencies — standard library only.
"""

import contextlib
import http.client
import json
import math
import socket
import threading
import time
from typing import Any
import urllib.request
import urllib.error
from urllib.parse import urlsplit

from . import __version__

# Mempool.space API base URLs
MEMPOOL_API = "https://mempool.space/api"
MEMPOOL_TESTNET_API = "https://mempool.space/testnet/api"
MEMPOOL_SIGNET_API = "https://mempool.space/signet/api"

SUPPORTED_NETWORKS = ("mainnet", "testnet", "signet")

# Optional user-supplied API base (--api-url). When set, it wins over
# the network presets — sovereignty first: point at your own instance.
_custom_api_base: str | None = None

_USER_AGENT = f"btc-toolkit/{__version__}"
MAX_RESPONSE_BYTES = 32 * 1024 * 1024  # far above any real response; stops a hostile endpoint from filling memory
DEFAULT_TIMEOUT = 15
MAX_TIMEOUT = 86_400  # one day; the socket layer overflows near 1e10 seconds
_TIMEOUT: float = DEFAULT_TIMEOUT

# Retry policy — transient failures only
_MAX_ATTEMPTS = 3
_BACKOFF_BASE = 0.5  # seconds between attempts: 0.5, then 1.0
_RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class MempoolAPIError(Exception):
    """Raised when the Mempool.space API returns an error."""


class BadRequestError(MempoolAPIError):
    """The API refused the request as invalid (HTTP 400)."""


class NotFoundError(MempoolAPIError):
    """Raised when a requested resource (tx, address, block) is not found."""


def set_timeout(seconds: float | None) -> None:
    """Override the per-request timeout (seconds). None resets the default."""
    global _TIMEOUT
    if seconds is None:
        _TIMEOUT = DEFAULT_TIMEOUT
        return
    if not math.isfinite(seconds) or not 0 < seconds <= MAX_TIMEOUT:
        raise ValueError(f"timeout must be more than 0 and at most {MAX_TIMEOUT} seconds")
    _TIMEOUT = float(seconds)


def get_timeout() -> float:
    """Current per-request timeout in seconds."""
    return _TIMEOUT


def set_api_base(url: str | None) -> None:
    """
    Override the API base with a custom Mempool instance URL.

    Pass the full API root, e.g. http://umbrel.local:3006/api or
    https://my-node.example/api. A trailing slash is stripped.
    Pass None to reset to the public presets.

    Raises:
        ValueError: If the URL is not an http(s) URL naming a host.
    """
    global _custom_api_base
    if url:
        _check_api_url(url)
    _custom_api_base = url.rstrip("/") if url else None


def _check_api_url(url: str) -> None:
    """Reject a malformed API URL up front: it is user input (exit code 2), not a network failure."""
    example = "e.g. http://umbrel.local:3006/api"
    if not url.isascii() or not url.isprintable() or any(ch.isspace() for ch in url):
        raise ValueError(f"invalid API URL {url!r}: use printable ASCII without spaces, {example}")
    try:
        parts = urlsplit(url)
        _ = parts.port  # reading the port validates it (raises ValueError)
    except ValueError as e:
        raise ValueError(f"invalid API URL {url!r}: {e}") from None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"invalid API URL {url!r}: it must start with http:// or https:// and name a host, {example}")
    if parts.username is not None or parts.password is not None or "\\" in url:
        raise ValueError(f"invalid API URL {url!r}: user names, passwords and backslashes are not supported")
    if parts.query or parts.fragment or url.endswith(("?", "#")):
        raise ValueError(f"invalid API URL {url!r}: give the API root only, without ?query or #fragment")
    if not _valid_hostname(parts.hostname):
        raise ValueError(f"invalid API URL {url!r}: {parts.hostname!r} is not a valid host name")


def _valid_hostname(host: str) -> bool:
    """A name or IP literal the resolver accepts (no empty labels, none longer than 63 characters)."""
    try:
        host.encode("idna")
    except UnicodeError:
        return False
    return True


def custom_api_in_use() -> bool:
    """True when requests go to a user-supplied API (--api-url), not to mempool.space."""
    return _custom_api_base is not None


def get_api_base(network: str) -> str:
    """
    Return the API base URL: the custom instance when set via
    set_api_base()/--api-url, otherwise the preset for the network.

    Raises ValueError for a network that is not mainnet, testnet, signet or
    custom, and for custom when no API was set with set_api_base().
    """
    if network not in (*SUPPORTED_NETWORKS, "custom"):
        raise ValueError(f"Unsupported network: {network}. Use one of: {SUPPORTED_NETWORKS}, or 'custom' "
                         "with set_api_base()")
    if _custom_api_base:
        return _custom_api_base
    if network == "custom":
        raise ValueError("network 'custom' means your own API, whose chain is unknown: call set_api_base() first")
    if network == "testnet":
        return MEMPOOL_TESTNET_API
    if network == "signet":
        return MEMPOOL_SIGNET_API
    return MEMPOOL_API


class _Watchdog:
    """Shut down every socket of one request once its deadline passes: unblocks a read stuck on a trickling server."""

    current = threading.local()

    def __init__(self, seconds: float) -> None:
        self.socks: list[socket.socket] = []
        self.fired = False
        self._lock = threading.Lock()
        self._timer = threading.Timer(seconds, self._fire)
        self._timer.daemon = True

    def register(self, sock: socket.socket) -> None:
        with self._lock:
            self.socks.append(sock)
            if self.fired:
                self._shutdown(sock)

    def _fire(self) -> None:
        with self._lock:
            self.fired = True
            for sock in self.socks:
                self._shutdown(sock)

    @staticmethod
    def _shutdown(sock: socket.socket) -> None:
        with contextlib.suppress(OSError):  # already closed
            sock.shutdown(socket.SHUT_RDWR)

    def __enter__(self) -> "_Watchdog":
        _Watchdog.current.value = self
        self._timer.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._timer.cancel()
        _Watchdog.current.value = None


def _register_socket(sock: Any) -> None:
    wd = getattr(_Watchdog.current, "value", None)
    if wd is not None and sock is not None:
        wd.register(sock)


class _WatchedHTTPConnection(http.client.HTTPConnection):
    def connect(self) -> None:
        super().connect()
        _register_socket(self.sock)


class _WatchedHTTPSConnection(http.client.HTTPSConnection):
    def connect(self) -> None:
        super().connect()
        _register_socket(self.sock)


class _HTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req: Any) -> Any:
        return self.do_open(_WatchedHTTPConnection, req)


class _HTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req: Any) -> Any:
        # The handler keeps its TLS context (None: the default, verifying one) in a private attribute.
        return self.do_open(_WatchedHTTPSConnection, req, context=getattr(self, "_context", None))


class _SameHostRedirectHandler(urllib.request.HTTPRedirectHandler):
    """
    Follow a redirect only to the same host, over http(s), and never from https down to http. The API the user
    chose (or mempool.space) answers every request; a redirect elsewhere is refused instead of followed.
    """

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        old, new = urlsplit(req.full_url), urlsplit(newurl)  # urllib has already parsed newurl: it is well-formed
        if new.scheme not in ("http", "https") or (old.scheme, new.scheme) == ("https", "http") \
                or (new.hostname or "").lower() != (old.hostname or "").lower():
            raise MempoolAPIError(f"the API redirected to another location ({_safe_location(newurl)}): refused")
        fp.close()  # urllib would read the redirect's own body whole, without the limits of _read_bounded
        return super().redirect_request(req, fp, code, msg, headers, newurl)

    def http_error_302(self, req: Any, fp: Any, code: int, msg: str, headers: Any) -> Any:
        try:
            return super().http_error_302(req, fp, code, msg, headers)
        except ValueError as e:  # urllib parses the Location header before redirect_request sees it
            raise MempoolAPIError(f"the API redirected to a malformed location: {e}") from None

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


def _safe_location(url: str) -> str:
    """A redirect target fit for an error message: printable ASCII, at most 100 characters."""
    shown = "".join(ch if ch.isascii() and ch.isprintable() else "?" for ch in url)
    return shown if len(shown) <= 100 else shown[:97] + "..."


# The handlers urllib.request.build_opener() would install, minus ftp:, file: and data: URLs.
# Proxies from the environment (HTTPS_PROXY, HTTP_PROXY; NO_PROXY is still honoured) for http(s) only: an ftp_proxy
# or file_proxy variable would otherwise add an ftp: or file: handler.
_PROXIES = {scheme: url for scheme, url in urllib.request.getproxies().items() if scheme in ("http", "https")}
_OPENER = urllib.request.OpenerDirector()
for _handler in (urllib.request.ProxyHandler(_PROXIES), urllib.request.UnknownHandler(), _HTTPHandler(),
                 _HTTPSHandler(), urllib.request.HTTPDefaultErrorHandler(), _SameHostRedirectHandler(),
                 urllib.request.HTTPErrorProcessor()):
    _OPENER.add_handler(_handler)


def _urlopen(req: Any, timeout: float) -> Any:
    return _OPENER.open(req, timeout=timeout)


def _fetch(path: str, network: str) -> bytes:
    """
    GET an API path and return the raw response body.

    Retries transient failures (429, 500, 502, 503, 504, connection
    errors) up to _MAX_ATTEMPTS with exponential backoff. 400/404 fail
    immediately.
    """
    url = f"{get_api_base(network)}{path}"

    for attempt in range(_MAX_ATTEMPTS):
        last_attempt = attempt == _MAX_ATTEMPTS - 1
        try:
            req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
            with _Watchdog(2 * _TIMEOUT) as wd:
                late = MempoolAPIError(f"response not received within {2 * _TIMEOUT:g} seconds")
                try:
                    with _urlopen(req, timeout=_TIMEOUT) as resp:
                        body = _read_bounded(resp)
                except (OSError, http.client.HTTPException) as e:
                    if wd.fired:  # the deadline cut the connection: not transient, do not retry
                        raise late from e
                    raise
                if wd.fired:  # cut short by the deadline, the body may be truncated
                    raise late
                return body
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise NotFoundError(f"Not found: {path}") from e
            if e.code == 400:
                raise BadRequestError(f"API error 400: {e.reason}") from e
            if e.code in _RETRYABLE_STATUS and not last_attempt:
                time.sleep(_BACKOFF_BASE * (2 ** attempt))
                continue
            raise MempoolAPIError(f"API error {e.code}: {e.reason}") from e
        except UnicodeError as e:  # the resolver rejected the host name (empty label, label over 63 characters)
            where = f"{_safe_location(url)} or a proxy setting"
            raise MempoolAPIError(f"Connection error: invalid host name (in {where})") from e
        except urllib.error.URLError as e:
            if not last_attempt:
                time.sleep(_BACKOFF_BASE * (2 ** attempt))
                continue
            raise MempoolAPIError(f"Connection error: {e.reason}") from e
        except (http.client.HTTPException, OSError) as e:
            # Low-level failures urllib does not wrap in URLError: the server
            # closing the connection without a response, a read timeout, a
            # truncated body. Transient by nature, so they are retried too.
            if not last_attempt:
                time.sleep(_BACKOFF_BASE * (2 ** attempt))
                continue
            raise MempoolAPIError(f"Connection error: {type(e).__name__}: {e}") from e

    raise MempoolAPIError(f"Request failed after {_MAX_ATTEMPTS} attempts")


def _read_bounded(resp: Any) -> bytes:
    """
    Read a response body in chunks, refusing one larger than MAX_RESPONSE_BYTES or slower than the timeout
    allows: a server sending a byte at a time would otherwise reset the socket timeout forever.
    """
    deadline = time.monotonic() + 2 * _TIMEOUT
    chunks: list[bytes] = []
    size = 0
    while chunk := _read_chunk(resp):
        size += len(chunk)
        if size > MAX_RESPONSE_BYTES:
            raise MempoolAPIError(f"response larger than {MAX_RESPONSE_BYTES // (1024 * 1024)} MB")
        if time.monotonic() > deadline:
            raise MempoolAPIError(f"response not received within {2 * _TIMEOUT:g} seconds")
        chunks.append(chunk)
    left = getattr(resp, "length", None)  # http.client counts down the announced Content-Length (None if absent)
    if isinstance(left, int) and left > 0:  # the server closed the connection before sending all of it
        raise http.client.IncompleteRead(b"".join(chunks), left)
    return b"".join(chunks)


def _read_chunk(resp: Any) -> bytes:
    try:
        return bytes(resp.read(65536))
    except ValueError as e:
        # http.client on a negative chunk size (newer Python releases raise IncompleteRead themselves).
        # The CLI reports a ValueError as invalid user input.
        raise http.client.HTTPException("malformed chunked response") from e


def get_json(path: str, network: str = "mainnet") -> Any:
    """
    GET a Mempool.space API endpoint and return parsed JSON.

    Raises:
        NotFoundError: On HTTP 404 (never retried).
        MempoolAPIError: On other HTTP/connection errors after retries.
    """
    body = _fetch(path, network)
    try:
        return json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError) as e:  # JSONDecodeError and UnicodeDecodeError are both ValueError;
        # RecursionError: JSON nested deeper than the parser can follow.
        # Upstream returned something that is not JSON (e.g. an HTML error page).
        # A bare ValueError would be reported by the CLI as invalid *user input*.
        raise MempoolAPIError(f"Invalid JSON response from {path}") from e


def get_text(path: str, network: str = "mainnet") -> str:
    """
    GET a Mempool.space API endpoint that returns plain text (not JSON).

    Used for endpoints like /blocks/tip/height that return a bare number.
    """
    body = _fetch(path, network)
    try:
        return body.decode("utf-8").strip()
    except UnicodeDecodeError as e:
        raise MempoolAPIError(f"Invalid text response from {path}") from e


def as_object(data: Any, path: str) -> dict[str, Any]:
    """
    Return ``data`` if it is a JSON object. Otherwise raise MempoolAPIError:
    an unexpected shape means the upstream API changed, and callers should see
    a clean error instead of an AttributeError traceback.
    """
    if not isinstance(data, dict):
        raise MempoolAPIError(f"Unexpected response from {path}: expected a JSON object, got {type(data).__name__}")
    return data


def as_array(data: Any, path: str) -> list[Any]:
    """Return ``data`` if it is a JSON array; otherwise raise MempoolAPIError."""
    if not isinstance(data, list):
        raise MempoolAPIError(f"Unexpected response from {path}: expected a JSON array, got {type(data).__name__}")
    return data


# ── Field accessors for API objects ─────────────────────────────────────
# The API is untrusted input. Every field a module reads goes through one of
# these, so a wrong type anywhere in a response (null, a string instead of a
# number, a list of strings instead of objects) is a clean MempoolAPIError —
# exit code 1 — instead of a traceback. A field is required: a missing one is
# a MempoolAPIError too, never a silent 0 or "" (an empty or incompatible
# response must not look like real data). Only fields the API may leave out
# take a default, passed explicitly by the caller. Integers and numbers must not
# be negative (amounts, sizes, counts, heights, fee rates), unless the caller
# passes negative=True (a transaction or block version is a signed integer).

# Every integer in a Bitcoin API response (satoshis, sizes, heights, counts)
# fits in 64 bits; anything larger is garbage and would overflow float math.
_INT_LIMIT = 2**63


def _unexpected(path: str, key: str, expected: str) -> MempoolAPIError:
    return MempoolAPIError(f"Unexpected response from {path}: '{key}' is not {expected}")


class _Required:
    """The default of a field that has none: reading it when it is missing is an error."""

    def __repr__(self) -> str:
        return "REQUIRED"


REQUIRED: Any = _Required()


def _get(obj: dict[str, Any], key: str, path: str, default: Any) -> Any:
    if key in obj:
        return obj[key]
    if default is REQUIRED:
        raise MempoolAPIError(f"Unexpected response from {path}: '{key}' is missing")
    return default


def _check_int(value: Any, key: str, path: str, negative: bool) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or abs(value) >= _INT_LIMIT:
        raise _unexpected(path, key, "an integer")
    if value < 0 and not negative:
        raise _unexpected(path, key, "a non-negative integer")
    return value


def field_object(obj: dict[str, Any], key: str, path: str) -> dict[str, Any]:
    value = _get(obj, key, path, REQUIRED)
    if not isinstance(value, dict):
        raise _unexpected(path, key, "an object")
    return value


def field_objects(obj: dict[str, Any], key: str, path: str) -> list[dict[str, Any]]:
    value = _get(obj, key, path, REQUIRED)
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        raise _unexpected(path, key, "a list of objects")
    return value


def field_int(obj: dict[str, Any], key: str, path: str, default: int = REQUIRED, *, negative: bool = False) -> int:
    return _check_int(_get(obj, key, path, default), key, path, negative)


def field_opt_int(obj: dict[str, Any], key: str, path: str) -> int | None:
    """Like field_int, but null or missing is None (e.g. the block height of an unconfirmed transaction)."""
    value = obj.get(key)
    return None if value is None else _check_int(value, key, path, False)


def field_number(obj: dict[str, Any], key: str, path: str, default: float = REQUIRED) -> float:
    value = _get(obj, key, path, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _unexpected(path, key, "a number")
    if isinstance(value, int) and abs(value) >= _INT_LIMIT or isinstance(value, float) and not math.isfinite(value):
        raise _unexpected(path, key, "a number")
    if value < 0:
        raise _unexpected(path, key, "a non-negative number")
    return value


def field_bool(obj: dict[str, Any], key: str, path: str, default: bool = REQUIRED) -> bool:
    value = _get(obj, key, path, default)
    if not isinstance(value, bool):
        raise _unexpected(path, key, "a boolean")
    return value


def field_str(obj: dict[str, Any], key: str, path: str, default: str = REQUIRED) -> str:
    value = _get(obj, key, path, default)
    if not isinstance(value, str):
        raise _unexpected(path, key, "a string")
    return value


def field_opt_str(obj: dict[str, Any], key: str, path: str) -> str | None:
    value = obj.get(key)
    if value is not None and not isinstance(value, str):
        raise _unexpected(path, key, "a string")
    return value


def _is_hash(value: str) -> bool:
    """A block hash, txid or merkle root: 64 hex digits."""
    return len(value) == 64 and all(ch in "0123456789abcdefABCDEF" for ch in value)


def field_hash(obj: dict[str, Any], key: str, path: str, default: str = REQUIRED) -> str:
    """
    A 64-hex-digit hash (block hash, txid, merkle root), lowercased.

    Hashes are printed to the terminal, so anything else — including escape
    sequences from a hostile or broken API — is rejected. A missing field is an
    error unless the caller gives a default; a value equal to the default is
    returned as it is.
    """
    value = field_str(obj, key, path, default)
    if value == default:
        return value
    if not _is_hash(value):
        raise _unexpected(path, key, "a 64-character hex hash")
    return value.lower()


def field_opt_hash(obj: dict[str, Any], key: str, path: str) -> str | None:
    """Like field_hash, but null or missing is None (e.g. the genesis block's previous hash)."""
    value = field_opt_str(obj, key, path)
    if value is None:
        return None
    if not _is_hash(value):
        raise _unexpected(path, key, "a 64-character hex hash")
    return value.lower()


def _check_timestamp(value: int, key: str, path: str) -> int:
    # A Unix time in a Bitcoin block header or tx status is an unsigned 32-bit integer.
    if not 0 <= value <= 0xFFFFFFFF:
        raise _unexpected(path, key, "a valid timestamp")
    return value


def field_timestamp(obj: dict[str, Any], key: str, path: str) -> int:
    return _check_timestamp(field_int(obj, key, path), key, path)


def field_opt_timestamp(obj: dict[str, Any], key: str, path: str) -> int | None:
    value = field_opt_int(obj, key, path)
    return None if value is None else _check_timestamp(value, key, path)
