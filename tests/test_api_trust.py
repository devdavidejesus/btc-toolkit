"""The API is untrusted: a broken, incompatible or hostile one must never pass for real data, nor crash the CLI."""

import http.server
import json
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from btc_toolkit import api
from btc_toolkit.api import MempoolAPIError
from btc_toolkit.balance import get_balance
from btc_toolkit.block import get_block
from btc_toolkit.fees import get_fees
from btc_toolkit.tx import get_tx
from btc_toolkit.utxo import get_utxos

_ROOT = Path(__file__).resolve().parent.parent  # subprocesses import the package from the source tree
ADDR = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
TXID = "a" * 64
GENESIS = "000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f"
FEES = {"fastestFee": 5, "halfHourFee": 4, "hourFee": 3, "economyFee": 2, "minimumFee": 1}
STATS = {"funded_txo_sum": 10, "spent_txo_sum": 0, "tx_count": 1}
BLOCK = {"id": GENESIS, "height": 0, "timestamp": 1231006505, "tx_count": 1, "size": 285, "weight": 1140,
         "version": 1, "merkle_root": "4a5e1e4baab89f3a32518a88c31bc87f618f76673e2cc77ab2127b7afdeda33b",
         "previousblockhash": None, "nonce": 2083236893, "bits": 486604799, "difficulty": 1,
         "mediantime": 1231006505}
TX = {"txid": TXID, "version": 2, "locktime": 0, "size": 200, "weight": 800, "fee": 500,
      "vin": [{"is_coinbase": False, "sequence": 0xFFFFFFFF, "prevout": {"value": 2500}}],
      "vout": [{"value": 2000}], "status": {"confirmed": False}}


class _Server(http.server.BaseHTTPRequestHandler):
    """Answers by path prefix: /ok/ serves fee data, the others redirect or misbehave."""

    port = 0

    def log_message(self, *args: object) -> None:
        pass

    def _send(self, code: int, body: bytes = b"", headers: tuple[tuple[str, str], ...] = ()) -> None:
        self.send_response(code)
        for key, value in headers:
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 (http.server's name)
        here = f"http://127.0.0.1:{self.port}"
        rest = self.path.split("/", 2)[2]
        redirects = {
            "same": f"{here}/ok/{rest}",
            "otherhost": f"http://localhost:{self.port}/ok/{rest}",
            "ftp": "ftp://127.0.0.1:1/x",
            "malformed": "http://[::1",
            **{f"malformed{code}": "http://[::1" for code in (301, 303, 307, 308)},
        }
        prefix = self.path.split("/")[1]
        if prefix == "ok":
            self._send(200, json.dumps(FEES).encode())
        elif prefix in redirects:
            code = int(prefix[-3:]) if prefix[-3:].isdigit() else 302
            self._send(code, headers=(("Location", redirects[prefix]),))
        elif prefix == "bigredirect":  # a redirect announcing a body far above the limit, never sent
            self.send_response(302)
            self.send_header("Location", f"{here}/ok/{rest}")
            self.send_header("Content-Length", str(10**12))
            self.end_headers()
        elif prefix == "negativechunk":
            self.send_response(200)
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            self.wfile.write(b"-5\r\n{}")
        elif prefix == "truncated":  # announces 500 bytes, sends 14, closes
            self.send_response(200)
            self.send_header("Content-Length", "500")
            self.end_headers()
            self.wfile.write(b'{"fastestFee":')
        else:
            self._send(404)


class TestTransport(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Server)
        _Server.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self) -> None:
        self.addCleanup(api.set_api_base, None)
        self.addCleanup(api.set_timeout, None)
        api.set_timeout(2)
        patcher = patch("btc_toolkit.api.time.sleep")  # no backoff waits
        patcher.start()
        self.addCleanup(patcher.stop)

    def _fees_via(self, prefix: str) -> object:
        api.set_api_base(f"http://127.0.0.1:{_Server.port}/{prefix}/api")
        return get_json_fees()

    def test_a_redirect_to_the_same_host_is_followed(self):
        self.assertEqual(self._fees_via("same"), FEES)

    def test_the_body_of_a_redirect_is_not_read(self):
        # urllib reads it whole, with no size limit: here that would fail, as the announced bytes never come.
        self.assertEqual(self._fees_via("bigredirect"), FEES)

    def test_a_malformed_chunk_is_an_api_error_not_bad_input(self):
        # Newer Python releases refuse a negative chunk size themselves, as an incomplete read.
        with self.assertRaisesRegex(MempoolAPIError, "malformed chunked response|IncompleteRead"):
            self._fees_via("negativechunk")

    def test_a_redirect_elsewhere_is_refused(self):
        for prefix in ("otherhost", "ftp"):
            with self.subTest(prefix=prefix), self.assertRaisesRegex(MempoolAPIError, "redirected to another"):
                self._fees_via(prefix)

    def test_a_malformed_redirect_is_an_api_error_not_bad_input(self):
        # 302, then 301, 303, 307 and 308: each redirect code has its own handler method in urllib
        for prefix in ("malformed", "malformed301", "malformed303", "malformed307", "malformed308"):
            with self.subTest(prefix=prefix), self.assertRaisesRegex(MempoolAPIError, "malformed location"):
                self._fees_via(prefix)

    def test_a_truncated_body_is_an_error(self):
        with self.assertRaisesRegex(MempoolAPIError, "IncompleteRead"):
            self._fees_via("truncated")

    def test_https_to_http_is_refused(self):
        handler = api._SameHostRedirectHandler()
        req = api.urllib.request.Request("https://mempool.space/api/x")
        with self.assertRaisesRegex(MempoolAPIError, "redirected to another"):
            handler.redirect_request(req, None, 302, "Found", {}, "http://mempool.space/api/x")

    def test_https_verifies_certificates(self):
        # Every real request is HTTPS: it must go through the watched connection with a verifying TLS context.
        import ssl
        handler = next(h for h in api._OPENER.handlers if isinstance(h, api._HTTPSHandler))
        with patch.object(handler, "do_open", return_value="response") as do_open:
            handler.https_open(api.urllib.request.Request("https://mempool.space/api/x"))
        connection, context = do_open.call_args.args[0], do_open.call_args.kwargs["context"]
        self.assertIs(connection, api._WatchedHTTPSConnection)
        if context is None:  # http.client then builds the default context, which verifies
            context = ssl._create_default_https_context()
        self.assertEqual((context.verify_mode, context.check_hostname), (ssl.CERT_REQUIRED, True))

    def test_no_handler_for_ftp_file_or_data_urls(self):
        for scheme in ("ftp", "file", "data"):
            with self.subTest(scheme=scheme):
                self.assertFalse(any(hasattr(h, f"{scheme}_open") for h in api._OPENER.handlers))


def get_json_fees() -> object:
    return api.get_json("/v1/fees/recommended")


class TestProxySchemes(unittest.TestCase):
    def test_ftp_and_file_proxy_variables_add_no_handler(self):
        # An ftp_proxy or file_proxy variable must not give the opener an ftp: or file: handler.
        import os
        code = ("from btc_toolkit import api; import sys; "
                "sys.stderr.write(str([h for h in api._OPENER.handlers "
                "if any(hasattr(h, s + '_open') for s in ('ftp', 'file', 'data'))]))")
        env = {**os.environ, "ftp_proxy": "http://127.0.0.1:1", "file_proxy": "http://127.0.0.1:2"}
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=60,
                              cwd=_ROOT)
        self.assertEqual((proc.returncode, proc.stderr), (0, "[]"))


class TestHostNames(unittest.TestCase):
    def test_an_invalid_host_name_is_bad_input(self):
        for url in ("http://a..b/api", "http://" + "a" * 64 + ".example/api"):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, "not a valid host name"):
                api.set_api_base(url)

    def test_ip_literals_and_ordinary_names_are_accepted(self):
        self.addCleanup(api.set_api_base, None)
        for url in ("http://192.168.1.10:3006/api", "http://[::1]:3006/api", "https://mempool.space/api"):
            with self.subTest(url=url):
                api.set_api_base(url)

    def test_a_resolver_rejection_is_a_connection_error(self):
        with patch("btc_toolkit.api._urlopen", side_effect=UnicodeError("label empty")), \
                self.assertRaisesRegex(MempoolAPIError, "invalid host name"):
            api.get_json("/x")


class TestClosedStdout(unittest.TestCase):
    def test_colors_import_with_no_stdout(self):
        # pythonw, or `btc-toolkit --version >&-`: sys.stdout is None and the import must not crash.
        code = "import sys; sys.stdout = None; from btc_toolkit import colors; sys.stderr.write(str(colors._USE_COLOR))"
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, cwd=_ROOT)
        self.assertEqual((proc.returncode, proc.stderr), (0, "False"))


class TestResponsesMustDescribeWhatWasAsked(unittest.TestCase):
    def test_balance_of_another_address_is_refused(self):
        other = {"address": "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq", "chain_stats": STATS, "mempool_stats": STATS}
        with patch("btc_toolkit.balance.get_json", return_value=other), \
                self.assertRaisesRegex(MempoolAPIError, "different address"):
            get_balance(ADDR)

    def test_balance_reports_the_validated_address(self):
        with patch("btc_toolkit.balance.get_json", return_value={"chain_stats": STATS, "mempool_stats": STATS}):
            self.assertEqual(get_balance(" " + ADDR + " ").address, ADDR)

    def test_another_block_is_refused(self):
        with patch("btc_toolkit.block.get_json", return_value={**BLOCK, "id": "11" * 32}), \
                self.assertRaisesRegex(MempoolAPIError, "different block"):
            get_block(GENESIS)

    def test_a_block_at_another_height_is_refused(self):
        for ref, text in (("800000", GENESIS), ("latest", None)):
            with self.subTest(ref=ref), \
                    patch("btc_toolkit.block.get_text", side_effect=[text] if text else ["800000", GENESIS]), \
                    patch("btc_toolkit.block.get_json", return_value=BLOCK), \
                    self.assertRaisesRegex(MempoolAPIError, "at height 0, not 800,000"):
                get_block(ref)


class TestMissingAndNegativeFields(unittest.TestCase):
    def test_an_empty_response_is_never_data(self):
        cases = [
            ("btc_toolkit.fees.get_json", lambda: get_fees()),
            ("btc_toolkit.balance.get_json", lambda: get_balance(ADDR)),
            ("btc_toolkit.block.get_json", lambda: get_block(GENESIS)),
            ("btc_toolkit.utxo.get_json", lambda: get_utxos(ADDR)),
        ]
        for target, call in cases:
            empty = [{}] if "utxo" in target else {}
            with self.subTest(target=target), patch(target, return_value=empty), \
                    self.assertRaisesRegex(MempoolAPIError, "is missing"):
                call()
        with patch("btc_toolkit.tx.fetch_transaction", return_value={}), \
                self.assertRaisesRegex(MempoolAPIError, "is missing"):
            get_tx(TXID)

    def test_negative_amounts_and_rates_are_refused(self):
        with patch("btc_toolkit.fees.get_json", side_effect=[{**FEES, "fastestFee": -5},
                                                             {"count": 1, "vsize": 1, "total_fee": 1}]), \
                self.assertRaisesRegex(MempoolAPIError, "'fastestFee' is not a non-negative number"):
            get_fees()
        negative = {**STATS, "funded_txo_sum": -1}
        with patch("btc_toolkit.balance.get_json", return_value={"chain_stats": negative, "mempool_stats": STATS}), \
                self.assertRaisesRegex(MempoolAPIError, "'funded_txo_sum' is not a non-negative integer"):
            get_balance(ADDR)
        utxo = [{"txid": TXID, "vout": 0, "value": -1, "status": {"confirmed": False}}]
        with patch("btc_toolkit.utxo.get_json", return_value=utxo), \
                self.assertRaisesRegex(MempoolAPIError, "'value' is not a non-negative integer"):
            get_utxos(ADDR)

    def test_a_signed_version_is_accepted(self):
        with patch("btc_toolkit.tx.fetch_transaction", return_value={**TX, "version": -1}):
            self.assertEqual(get_tx(TXID).version, -1)
        with patch("btc_toolkit.block.get_json", return_value={**BLOCK, "version": -1}):
            self.assertEqual(get_block(GENESIS).version, -1)

    def test_a_fee_that_does_not_add_up_is_refused(self):
        with patch("btc_toolkit.tx.fetch_transaction", return_value={**TX, "fee": 1}), \
                self.assertRaisesRegex(MempoolAPIError, r"the fee \(1 sats\) is not the inputs minus the outputs"):
            get_tx(TXID)

    def test_a_coinbase_input_shows_the_null_outpoint(self):
        # The mempool backend (Umbrel, Start9) sends a coinbase input as "txid": "", "vout": 0, "prevout": null.
        coinbase = {**TX, "fee": 0, "vin": [{"is_coinbase": True, "txid": "", "vout": 0, "prevout": None,
                                             "sequence": 0xFFFFFFFF}]}
        with patch("btc_toolkit.tx.fetch_transaction", return_value=coinbase):
            tx = get_tx(TXID, inputs=True)
        assert tx.inputs is not None
        self.assertEqual((tx.inputs[0].prev_txid, tx.inputs[0].prev_vout, tx.inputs[0].value),
                         ("0" * 64, 0xFFFFFFFF, 0))

    def test_a_coinbase_has_no_input_value(self):
        coinbase = {**TX, "fee": 0, "vin": [{"is_coinbase": True, "sequence": 0, "prevout": None}]}
        with patch("btc_toolkit.tx.fetch_transaction", return_value=coinbase):
            tx = get_tx(TXID)
        self.assertEqual((tx.total_input, tx.fee, tx.is_rbf), (0, 0, False))

    def test_a_coinbase_that_pays_a_fee_is_refused(self):
        coinbase = {**TX, "fee": 5000, "vin": [{"is_coinbase": True, "sequence": 0, "prevout": None}]}
        with patch("btc_toolkit.tx.fetch_transaction", return_value=coinbase), \
                self.assertRaisesRegex(MempoolAPIError, "a coinbase transaction pays no fee, not 5,000 sats"):
            get_tx(TXID)

    def test_a_coinbase_with_more_than_one_input_is_refused(self):
        # Otherwise an API could skip the fee check by marking an ordinary transaction as a coinbase.
        spend = {"is_coinbase": False, "sequence": 0, "prevout": {"value": 2500}}
        fake = {**TX, "fee": 0, "vin": [{"is_coinbase": True, "sequence": 0, "prevout": None}, spend]}
        with patch("btc_toolkit.tx.fetch_transaction", return_value=fake), \
                self.assertRaisesRegex(MempoolAPIError, "a coinbase transaction has exactly one input, not 2"):
            get_tx(TXID)

    def test_an_input_without_its_sequence_is_refused(self):
        # A missing sequence must not read as final (0xFFFFFFFF): that would hide a replace-by-fee signal.
        no_sequence = {**TX, "vin": [{"is_coinbase": False, "prevout": {"value": 2500}}]}
        coinbase = {**TX, "fee": 0, "vin": [{"is_coinbase": True, "prevout": None}]}
        for data in (no_sequence, coinbase):
            for inputs in (False, True):
                with self.subTest(coinbase=data is coinbase, inputs=inputs), \
                        patch("btc_toolkit.tx.fetch_transaction", return_value=data), \
                        self.assertRaisesRegex(MempoolAPIError, "'sequence' is missing"):
                    get_tx(TXID, inputs=inputs)

    def test_only_the_first_input_can_be_a_coinbase(self):
        # A later input marked as a coinbase would drop out of the input total and hide its replace-by-fee signal.
        spend = {"is_coinbase": False, "sequence": 0, "prevout": {"value": 2500}}
        fake = {**TX, "fee": 0, "vin": [spend, {"is_coinbase": True, "sequence": 0, "prevout": None}]}
        with patch("btc_toolkit.tx.fetch_transaction", return_value=fake), \
                self.assertRaisesRegex(MempoolAPIError, "an input other than the first is marked as a coinbase"):
            get_tx(TXID)

    def test_a_block_without_its_previous_hash_is_refused_unless_genesis(self):
        with patch("btc_toolkit.block.get_json", return_value=BLOCK):
            self.assertIsNone(get_block(GENESIS).previousblockhash)  # genesis has no previous block
        other = "00000000000000000002a7c4c1e48d76c5a37902165a270156b7a8d72728a054"
        for height in (800000, 1):
            orphan = {**BLOCK, "id": other, "height": height, "previousblockhash": None}
            with self.subTest(height=height), patch("btc_toolkit.block.get_json", return_value=orphan), \
                    self.assertRaisesRegex(MempoolAPIError, "'previousblockhash' is missing"):
                get_block(other)

    def test_confirmed_without_block_time_or_height_is_refused(self):
        with patch("btc_toolkit.tx.fetch_transaction",
                   return_value={**TX, "status": {"confirmed": True, "block_height": 1}}), \
                self.assertRaisesRegex(MempoolAPIError, "confirmed without a block time"):
            get_tx(TXID)
        utxo = [{"txid": TXID, "vout": 0, "value": 1, "status": {"confirmed": True}}]
        with patch("btc_toolkit.utxo.get_json", return_value=utxo), \
                self.assertRaisesRegex(MempoolAPIError, "a confirmed UTXO without a block height"):
            get_utxos(ADDR)
        unconfirmed = [{"txid": TXID, "vout": 0, "value": 1, "status": {"confirmed": False}}]
        with patch("btc_toolkit.utxo.get_json", return_value=unconfirmed):
            self.assertIsNone(get_utxos(ADDR).utxos[0].block_height)

    def test_unconfirmed_with_a_block_height_or_time_is_refused(self):
        for status in ({"confirmed": False, "block_height": 5}, {"confirmed": False, "block_height": 0},
                       {"confirmed": False, "block_time": 1700000000}):
            with self.subTest(status=status), patch("btc_toolkit.tx.fetch_transaction",
                                                    return_value={**TX, "status": status}), \
                    self.assertRaisesRegex(MempoolAPIError, "unconfirmed, but with a block height or time"):
                get_tx(TXID)
        for height in (7, 0):
            utxo = [{"txid": TXID, "vout": 0, "value": 1, "status": {"confirmed": False, "block_height": height}}]
            with self.subTest(height=height), patch("btc_toolkit.utxo.get_json", return_value=utxo), \
                    self.assertRaisesRegex(MempoolAPIError, "an unconfirmed UTXO with a block height"):
                get_utxos(ADDR)


class TestUnknownChainAndWording(unittest.TestCase):
    def test_a_regtest_header_is_weak_work_on_an_unknown_chain(self):
        # With --api-url and no -n the chain is unknown: a regtest proof (bits 0x207fffff) is consistent, weak work,
        # not a "forgery". On a named network the same header still fails its limit.
        from btc_toolkit.encoding import sha256d
        from btc_toolkit.verify import VerificationError, verify_tx
        from tests.test_rawtx import GENESIS_TXID
        from tests.test_verify import GENESIS_HEADER, _api
        raw = bytearray(bytes.fromhex(GENESIS_HEADER))
        raw[72:76] = (0x207FFFFF).to_bytes(4, "little")
        for nonce in range(1000):  # about half of all hashes are below regtest's target
            raw[76:80] = nonce.to_bytes(4, "little")
            if int(sha256d(bytes(raw))[::-1].hex(), 16) <= 0x7FFFFF << 232:
                break
        header, block_hash = bytes(raw).hex(), sha256d(bytes(raw))[::-1].hex()
        status = {"confirmed": True, "block_height": 0, "block_hash": block_hash}
        with _api(header=header, status=status):
            self.assertEqual(verify_tx(GENESIS_TXID, "custom").work, "weak")
            with self.assertRaisesRegex(VerificationError, "easier than the network allows"):
                verify_tx(GENESIS_TXID, "signet")

    def test_invisible_format_characters_are_shown_escaped(self):
        from btc_toolkit.cli import _terminal_safe
        self.assertEqual(_terminal_safe("bc1q\u200bgood\U000E0041\ufeff\xad"), "bc1q\\u200bgood\\U000e0041\\ufeff\\xad")
        family = "\U0001F468\u200d\U0001F469\u200d\U0001F467"  # the zero-width joiner only joins emoji: kept
        self.assertEqual(_terminal_safe(family), family)
        persian = "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645"  # the non-joiner shapes Persian words: kept
        self.assertEqual(_terminal_safe(persian), persian)

    def test_invisible_characters_outside_the_format_category_are_shown_escaped(self):
        from btc_toolkit.cli import _terminal_safe
        # "hi", then "pay me" written in variation selectors: on screen it would be just "hi".
        hidden = bytes.fromhex("6869f3a085a0f3a08591f3a085a9f3a08490f3a0859df3a08595").decode()
        self.assertEqual(_terminal_safe(hidden), "hi\\U000e0160\\U000e0151\\U000e0169\\U000e0110\\U000e015d\\U000e0155")
        for code in (0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x180B, 0x180F, 0x2065, 0x3164, 0xFE00, 0xFE0D, 0xFFA0,
                     0xFFF0, 0xFFF8, 0xE0000, 0xE0100, 0xE01EF, 0xE0FFF):
            with self.subTest(code=hex(code)):
                shown = _terminal_safe(f"a{chr(code)}b")
                self.assertEqual(shown, "a" + chr(code).encode("unicode_escape").decode() + "b")

    def test_a_presentation_selector_is_kept_only_after_a_visible_character(self):
        from btc_toolkit.cli import _terminal_safe
        for text in ("\u2764\ufe0f", "1\ufe0f\u20e3", "\u2764\ufe0f\u200d\U0001F525", "\u260e\ufe0e ok"):
            with self.subTest(text=ascii(text)):
                self.assertEqual(_terminal_safe(text), text)
        self.assertEqual(_terminal_safe("a\ufe0f\ufe0e\ufe0f"), "a\ufe0f\\ufe0e\\ufe0f")
        for before in ("", " ", "\n", "\u200b", "\u200d", "\U000e0100"):
            with self.subTest(before=ascii(before)):
                self.assertTrue(_terminal_safe(before + "\ufe0f").endswith("\\ufe0f"))


class TestOutputStreams(unittest.TestCase):
    def _run(self, argv: list[str]) -> int:
        from btc_toolkit import cli
        self.addCleanup(api.set_api_base, None)
        return cli.run(argv)

    def test_an_empty_api_url_is_bad_input_not_mempool_space(self):
        import io
        err = io.StringIO()
        with patch("sys.stderr", err), patch("btc_toolkit.api._urlopen") as urlopen:
            code = self._run(["balance", ADDR, "--api-url", "", "--json"])
        self.assertEqual(code, 2)
        self.assertIn("--api-url is empty", err.getvalue())
        urlopen.assert_not_called()

    def test_a_failed_write_is_an_error_not_a_traceback(self):
        import io

        class FullDisk(io.StringIO):
            def write(self, s: str) -> int:
                raise OSError(28, "No space left on device")

        err = io.StringIO()
        with patch("sys.stdout", FullDisk()), patch("sys.stderr", err):
            code = self._run(["validate", ADDR, "--json"])
        self.assertEqual(code, 1)
        self.assertIn("cannot write the output: No space left on device", err.getvalue())

    def test_errors_never_go_to_stdout_when_stderr_is_closed(self):
        import io
        out = io.StringIO()
        with patch("sys.stdout", out), patch("sys.stderr", None):
            code = self._run(["tx", "--file", "/nonexistent/txids.txt", "--json"])
        self.assertEqual((code, out.getvalue()), (2, ""))


if __name__ == "__main__":
    unittest.main()
