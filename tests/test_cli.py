"""Tests for the CLI layer: dispatch, JSON output, exit codes, flags."""

import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

from btc_toolkit import cli
from btc_toolkit.api import set_api_base, set_timeout

TXID = "f4ac7abcb689df30ec5e8d829733622f389ca91367c47b319bc582e653cd8cab"
ADDR = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
TESTNET_ADDR = "tb1qw508d6qejxtdg4y5r3zarvary0c5xw7kxpjzsx"

TX_DATA = {
    "txid": TXID, "version": 2, "locktime": 0, "size": 236, "weight": 617,
    "fee": 500,
    "vin": [{"is_coinbase": False, "sequence": 0xFFFFFFFD,
             "prevout": {"value": 2500},
             "scriptsig": "", "witness": []}],
    "vout": [{"value": 1000, "scriptpubkey": "6a22" + "00" * 34,
              "scriptpubkey_type": "op_return",
              "scriptpubkey_asm": "OP_RETURN OP_PUSHBYTES_34 " + "00" * 34},
             {"value": 1000, "scriptpubkey": "76a914" + "00" * 20 + "88ac", "scriptpubkey_type": "p2pkh"}],
    "status": {"confirmed": True, "block_height": 777954,
               "block_hash": "b" * 64, "block_time": 1677156410},
}
ADDR_DATA = {
    "address": ADDR,
    "chain_stats": {"funded_txo_sum": 100, "spent_txo_sum": 0, "tx_count": 1},
    "mempool_stats": {"funded_txo_sum": 0, "spent_txo_sum": 0, "tx_count": 0},
}
FEES_DATA = {"fastestFee": 2, "halfHourFee": 2, "hourFee": 1,
             "economyFee": 1, "minimumFee": 1}
MEMPOOL_DATA = {"count": 10, "vsize": 4000, "total_fee": 5000}
BLOCK_DATA = {
    "id": "0" * 64, "height": 0, "timestamp": 1231006505, "tx_count": 1,
    "size": 285, "weight": 1140, "difficulty": 1, "nonce": 2083236893, "version": 1, "bits": 486604799,
    "merkle_root": "4a5e1e4baab89f3a32518a88c31bc87f618f76673e2cc77ab2127b7afdeda33b", "mediantime": 1231006505,
    "previousblockhash": None,
}
UTXO_DATA = [{"txid": "a" * 64, "vout": 0, "value": 5000,
              "status": {"confirmed": True, "block_height": 1}}]


def _run(argv):
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = cli.run(argv)
    return code, buf.getvalue()


class TestCliJsonPaths(unittest.TestCase):
    """Every command's --json path returns exit 0 and valid JSON."""

    def tearDown(self):
        set_api_base(None)

    @patch("btc_toolkit.fees.get_json")
    def test_fees_json(self, m):
        m.side_effect = [FEES_DATA, MEMPOOL_DATA]
        code, out = _run(["fees", "--json"])
        self.assertEqual(code, 0)
        self.assertIn("fees_sat_vb", json.loads(out))

    @patch("btc_toolkit.balance.get_json")
    def test_balance_json(self, m):
        m.return_value = ADDR_DATA
        code, out = _run(["balance", ADDR, "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["address"], ADDR)

    @patch("btc_toolkit.balance.get_json")
    def test_address_json(self, m):
        m.return_value = ADDR_DATA
        code, out = _run(["address", ADDR, "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["address_type"], "P2PKH")

    @patch("btc_toolkit.tx.fetch_transaction")
    def test_tx_json(self, m):
        m.return_value = TX_DATA
        code, out = _run(["tx", TXID, "--json"])
        self.assertEqual(code, 0)
        d = json.loads(out)
        self.assertTrue(d["is_rbf"])
        self.assertEqual(d["fee_sats"], 500)

    @patch("btc_toolkit.block.get_json")
    @patch("btc_toolkit.block.get_text")
    def test_block_json(self, mtext, mjson):
        mtext.return_value = "0" * 64
        mjson.return_value = BLOCK_DATA
        code, out = _run(["block", "0", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["height"], 0)

    @patch("btc_toolkit.utxo.get_json")
    def test_utxo_json(self, m):
        m.return_value = UTXO_DATA
        code, out = _run(["utxo", ADDR, "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["utxo_count"], 1)

    @patch("btc_toolkit.opreturn.fetch_transaction")
    def test_opreturn_json(self, m):
        m.return_value = TX_DATA
        code, out = _run(["opreturn", TXID, "--json"])
        self.assertEqual(code, 0)
        json.loads(out)


class TestCliVisualPaths(unittest.TestCase):
    """Human output renders and exits 0 (no crash in formatting)."""

    @patch("btc_toolkit.balance.get_json")
    def test_balance_visual(self, m):
        m.return_value = ADDR_DATA
        code, out = _run(["balance", ADDR])
        self.assertEqual(code, 0)
        self.assertIn("BTC", out)

    @patch("btc_toolkit.tx.fetch_transaction")
    def test_tx_visual_shows_rbf_flag(self, m):
        m.return_value = TX_DATA
        code, out = _run(["tx", TXID])
        self.assertEqual(code, 0)
        self.assertIn("RBF", out)

    @patch("btc_toolkit.balance.get_json")
    def test_address_visual_shows_type(self, m):
        m.return_value = ADDR_DATA
        code, out = _run(["address", ADDR])
        self.assertEqual(code, 0)
        self.assertIn("P2PKH", out)


class TestCliExitCodes(unittest.TestCase):
    def test_invalid_address_exits_2(self):
        code, _ = _run(["balance", "!!!"])
        self.assertEqual(code, 2)

    def test_invalid_txid_exits_2(self):
        code, _ = _run(["tx", "nope"])
        self.assertEqual(code, 2)

    @patch("btc_toolkit.tx.fetch_transaction")
    def test_not_found_exits_1(self, m):
        from btc_toolkit.opreturn import TransactionNotFoundError
        m.side_effect = TransactionNotFoundError("gone")
        code, _ = _run(["tx", "0" * 64])
        self.assertEqual(code, 1)

    @patch("btc_toolkit.balance.get_json")
    def test_api_error_exits_1(self, m):
        from btc_toolkit.api import MempoolAPIError
        m.side_effect = MempoolAPIError("boom")
        code, _ = _run(["balance", ADDR, "--json"])
        self.assertEqual(code, 1)


class TestCliFlags(unittest.TestCase):
    def tearDown(self):
        set_api_base(None)

    @patch("btc_toolkit.balance.get_json")
    def test_api_url_sets_custom_network(self, m):
        m.return_value = ADDR_DATA
        code, out = _run(["balance", ADDR, "--json",
                          "--api-url", "http://node.local:3006/api"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["network"], "custom")

    def test_version_flag(self):
        with self.assertRaises(SystemExit) as ctx:
            _run(["--version"])
        self.assertEqual(ctx.exception.code, 0)


class TestCliAutomation(unittest.TestCase):
    """v1.4: env vars, --timeout, stdin / --file batch, JSON Lines."""

    def setUp(self):
        self._stdin = sys.stdin
        for var in ("BTC_TOOLKIT_API_URL", "BTC_TOOLKIT_NETWORK", "BTC_TOOLKIT_TIMEOUT"):
            os.environ.pop(var, None)

    def tearDown(self):
        sys.stdin = self._stdin
        set_api_base(None)
        set_timeout(None)
        for var in ("BTC_TOOLKIT_API_URL", "BTC_TOOLKIT_NETWORK", "BTC_TOOLKIT_TIMEOUT"):
            os.environ.pop(var, None)

    # --- env vars ---
    @patch("btc_toolkit.balance.get_json")
    def test_env_network_sets_default(self, m):
        os.environ["BTC_TOOLKIT_NETWORK"] = "signet"
        m.return_value = {**ADDR_DATA, "address": TESTNET_ADDR}
        code, out = _run(["balance", TESTNET_ADDR, "--json"])  # a signet address: mainnet ones are rejected
        self.assertEqual((code, json.loads(out)["network"]), (0, "signet"))
        self.assertEqual(m.call_args.args[1], "signet")

    def test_env_network_invalid_is_an_error(self):
        # An unsupported value (e.g. testnet4) used to fall back to mainnet silently.
        os.environ["BTC_TOOLKIT_NETWORK"] = "testnet4"
        err = io.StringIO()
        with patch("sys.stderr", err):
            code, out = _run(["fees", "--json"])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("BTC_TOOLKIT_NETWORK", err.getvalue())

    @patch("btc_toolkit.balance.get_json")
    def test_network_flag_beats_env_api_url(self, m):
        # Flags always win: an explicit --network ignores $BTC_TOOLKIT_API_URL.
        from btc_toolkit.api import get_api_base
        os.environ["BTC_TOOLKIT_API_URL"] = "http://env.local/api"
        m.return_value = {**ADDR_DATA, "address": TESTNET_ADDR}
        code, out = _run(["balance", TESTNET_ADDR, "--json", "--network", "testnet"])
        self.assertEqual((code, json.loads(out)["network"]), (0, "testnet"))
        self.assertEqual(get_api_base("testnet"), "https://mempool.space/testnet/api")

    @patch("btc_toolkit.balance.get_json")
    def test_network_flag_beats_env_network(self, m):
        os.environ["BTC_TOOLKIT_NETWORK"] = "signet"
        m.return_value = ADDR_DATA
        code, out = _run(["balance", ADDR, "--json", "-n", "mainnet"])
        self.assertEqual(json.loads(out)["network"], "mainnet")

    @patch("btc_toolkit.balance.get_json")
    def test_invalid_env_network_does_not_block_an_api_url(self, m):
        # Only checked when it is used: an API URL (flag or env) wins over it.
        os.environ["BTC_TOOLKIT_NETWORK"] = "regtest"
        m.return_value = ADDR_DATA
        os.environ["BTC_TOOLKIT_API_URL"] = "http://regtest-node.local/api"
        code, out = _run(["balance", ADDR, "--json"])
        self.assertEqual((code, json.loads(out)["network"]), (0, "custom"))
        del os.environ["BTC_TOOLKIT_API_URL"]
        code, out = _run(["balance", ADDR, "--json", "--api-url", "http://flag.local/api"])
        self.assertEqual((code, json.loads(out)["network"]), (0, "custom"))

    def test_timeout_too_large_is_invalid_input(self):
        err = io.StringIO()
        with patch("sys.stderr", err):
            code, _ = _run(["fees", "--json", "--timeout", "1e10"])
        self.assertEqual(code, 2)
        self.assertIn("at most", err.getvalue())

    def test_limit_not_a_number_message(self):
        err = io.StringIO()
        with patch("sys.stderr", err), self.assertRaises(SystemExit):
            cli.run(["utxo", ADDR, "--limit", "abc"])
        self.assertIn("invalid int value: 'abc'", err.getvalue())

    def test_timeout_not_finite_is_invalid_input(self):
        for value in ("nan", "inf", "1e309"):
            with self.subTest(value=value):
                err = io.StringIO()
                with patch("sys.stderr", err):
                    code, _ = _run(["fees", "--json", "--timeout", value])
                self.assertEqual(code, 2)
                self.assertIn("timeout", err.getvalue())

    def test_file_with_byte_order_mark(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as fh:
            fh.write("\ufeff# items\r\n" + ADDR + "\r\n")
        try:
            with patch("btc_toolkit.balance.get_json", return_value=ADDR_DATA):
                code, out = _run(["balance", "--file", fh.name, "--json"])
        finally:
            os.unlink(fh.name)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["address"], ADDR)

    def test_limit_must_be_positive(self):
        for value in ("0", "-1"):
            with self.subTest(value=value), patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit) as ex:
                cli.run(["utxo", ADDR, "--limit", value])
            self.assertEqual(ex.exception.code, 2)

    @patch("btc_toolkit.balance.get_json")
    def test_env_api_url_applies(self, m):
        os.environ["BTC_TOOLKIT_API_URL"] = "http://node.local:3006/api"
        m.return_value = ADDR_DATA
        code, out = _run(["balance", ADDR, "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["network"], "custom")

    @patch("btc_toolkit.balance.get_json")
    def test_flag_api_url_beats_env(self, m):
        os.environ["BTC_TOOLKIT_API_URL"] = "http://env.local/api"
        m.return_value = ADDR_DATA
        from btc_toolkit.api import get_api_base
        _run(["balance", ADDR, "--json", "--api-url", "http://flag.local/api"])
        self.assertEqual(get_api_base("mainnet"), "http://flag.local/api")

    # --- timeout ---
    def test_timeout_flag_applies(self):
        from btc_toolkit.api import get_timeout
        _run(["tx", "nope", "--timeout", "3"])
        self.assertEqual(get_timeout(), 3.0)

    def test_timeout_env_applies(self):
        from btc_toolkit.api import get_timeout
        os.environ["BTC_TOOLKIT_TIMEOUT"] = "7"
        _run(["tx", "nope"])
        self.assertEqual(get_timeout(), 7.0)

    def test_timeout_invalid_exits_2(self):
        code, _ = _run(["tx", "0" * 64, "--timeout", "0"])
        self.assertEqual(code, 2)
        os.environ["BTC_TOOLKIT_TIMEOUT"] = "abc"
        code, _ = _run(["tx", "0" * 64])
        self.assertEqual(code, 2)

    # --- batch ---
    @patch("btc_toolkit.balance.get_json")
    def test_stdin_batch_json_lines(self, m):
        m.side_effect = lambda path, net: dict(ADDR_DATA, address=path.split("/")[2])
        sys.stdin = io.StringIO(f"{ADDR}\n# comment\n\n{ADDR}\n")
        code, out = _run(["balance", "-", "--json"])
        self.assertEqual(code, 0)
        lines = [line for line in out.splitlines() if line.strip()]
        self.assertEqual(len(lines), 2)
        for line in lines:
            self.assertEqual(json.loads(line)["address"], ADDR)

    @patch("btc_toolkit.balance.get_json")
    def test_file_batch(self, m):
        import tempfile
        m.return_value = ADDR_DATA
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as fh:
            fh.write(f"{ADDR}\n{ADDR}\n{ADDR}\n")
            path = fh.name
        code, out = _run(["balance", "--json", "--file", path])
        os.unlink(path)
        self.assertEqual(code, 0)
        self.assertEqual(len([line for line in out.splitlines() if line.strip()]), 3)

    def test_batch_worst_exit_code_wins(self):
        sys.stdin = io.StringIO("!!!\n")
        code, _ = _run(["balance", "-", "--json"])
        self.assertEqual(code, 2)

    def test_tty_without_input_exits_2(self):
        class Tty:
            def isatty(self): return True
        sys.stdin = Tty()
        code, _ = _run(["tx"])
        self.assertEqual(code, 2)

    def test_empty_batch_exits_2(self):
        sys.stdin = io.StringIO("\n# only comments\n")
        code, _ = _run(["tx", "-"])
        self.assertEqual(code, 2)

    def test_missing_file_exits_2(self):
        code, _ = _run(["tx", "--file", "/nonexistent/txids.txt"])
        self.assertEqual(code, 2)


class TestBatchSurvivesNetworkFailure(unittest.TestCase):
    """One item failing at the network level must not abort the rest of a batch."""

    def test_batch_continues_after_a_failed_item(self):
        import http.client
        from unittest.mock import MagicMock, patch as _patch
        good = {"txid": "b" * 64, "vin": [], "vout": [{"scriptpubkey_type": "op_return",
                "scriptpubkey_asm": "OP_RETURN OP_PUSHBYTES_2 6869", "scriptpubkey": "6a026869"}]}
        calls = {"n": 0}

        def fake_urlopen(req, timeout=None):
            calls["n"] += 1
            if "a" * 64 in req.full_url:
                raise http.client.RemoteDisconnected("closed")
            resp = MagicMock()
            resp.read.side_effect = io.BytesIO(json.dumps(good).encode()).read
            resp.__enter__ = lambda s: s
            resp.__exit__ = MagicMock(return_value=False)
            return resp

        buf = io.StringIO()
        with _patch("btc_toolkit.api._urlopen", side_effect=fake_urlopen), \
                _patch("btc_toolkit.api.time.sleep"), \
                _patch("sys.stdin", io.StringIO(f"{'a' * 64}\n{'b' * 64}\n")), \
                redirect_stdout(buf):
            code = cli.run(["opreturn", "-", "--json"])
        lines = [json.loads(x) for x in buf.getvalue().splitlines() if x.strip()]
        self.assertEqual(code, 1)                  # worst exit wins: the network failure
        self.assertEqual(len(lines), 2)            # but BOTH items were processed
        self.assertIn("error", lines[0])
        self.assertEqual(lines[1]["outputs"][0]["decoded_text"], "hi")


class TestOutputStream(unittest.TestCase):
    """The CLI must not crash because of where its output goes."""

    def setUp(self) -> None:
        # Colors depend on the terminal the suite runs in: turn them off, so these tests see the same text in a
        # terminal as in CI (they failed when run by hand in a terminal).
        patcher = patch("btc_toolkit.colors._USE_COLOR", False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_short_invalid_txid_is_shown_whole(self):
        # `opreturn abc` and `tx abc` used to print "TXID: abc...abc".
        for command in ("opreturn", "tx"):
            with self.subTest(command=command):
                code, out = _run([command, "abc"])
                self.assertEqual(code, 2)
                self.assertIn("TXID:    abc\n", out)
                self.assertNotIn("abc...abc", out)

    def test_stdout_that_is_not_utf8(self):
        # Windows with the output redirected (before Python 3.15) gives a cp1252 stdout, which has no "✓" or "─".
        raw = io.BytesIO()
        stdout = io.TextIOWrapper(raw, encoding="cp1252")
        with patch("sys.stdout", stdout):
            code = cli.run(["validate", ADDR])
        stdout.flush()
        written = raw.getvalue()
        stdout.detach()  # keep `raw` open when the wrapper is collected
        self.assertEqual(code, 0)
        self.assertIn(b"Valid mainnet address", written)
        self.assertIn(b"? Valid", written)  # what cp1252 cannot encode is replaced, not fatal

    def test_closed_pipe_stops_quietly(self):
        class ClosedPipe(io.StringIO):
            def write(self, text):
                raise BrokenPipeError(32, "Broken pipe")

        with patch("sys.stdout", ClosedPipe()):
            self.assertEqual(cli.run(["validate", ADDR, "--json"]), 1)

    @unittest.skipIf(os.name == "nt", "a closed pipe is not reported as BrokenPipeError on Windows")
    def test_reader_that_stops_early(self):
        # btc-toolkit validate --file addresses.txt --json | head -1
        import subprocess
        import tempfile
        from pathlib import Path
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as fh:
            fh.write(f"{ADDR}\n" * 3000)  # far more output than a pipe buffers
        try:
            proc = subprocess.Popen([sys.executable, "-m", "btc_toolkit", "validate", "--file", fh.name, "--json"],
                                    cwd=Path(__file__).resolve().parent.parent,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            first = proc.stdout.readline()
            proc.stdout.close()
            err = proc.stderr.read()
            proc.stderr.close()
            code = proc.wait(timeout=60)
        finally:
            os.unlink(fh.name)
        self.assertEqual(json.loads(first)["address"], ADDR)
        self.assertEqual((code, err), (1, b""))


class TestCliInterrupt(unittest.TestCase):
    def test_ctrl_c_stops_without_traceback(self):
        err = io.StringIO()
        with patch("btc_toolkit.cli._run", side_effect=KeyboardInterrupt), \
                patch("sys.stderr", err):
            try:
                code = cli.run(["fees"])
            except KeyboardInterrupt:
                self.fail("KeyboardInterrupt escaped cli.run() instead of stopping the process")
        self.assertEqual(code, 130)
        self.assertNotIn("Traceback", err.getvalue())

    @unittest.skipIf(os.name != "posix", "main() ends by SIGINT on POSIX; on Windows it exits with 130")
    def test_main_ends_by_sigint(self):
        import signal
        with patch("btc_toolkit.cli._run", side_effect=KeyboardInterrupt), \
                patch("sys.stderr", io.StringIO()), \
                patch("btc_toolkit.cli.os.kill") as kill, \
                patch("btc_toolkit.cli.signal.signal") as sig, \
                patch("sys.exit") as exit_:
            try:
                cli.main()
            except KeyboardInterrupt:
                self.fail("run() let KeyboardInterrupt out")
        sig.assert_called_once_with(signal.SIGINT, signal.SIG_DFL)  # without it the traceback returns in a terminal
        kill.assert_called_once_with(os.getpid(), signal.SIGINT)
        exit_.assert_called_once_with(130)

    @unittest.skipIf(os.name != "posix", "main() ends by SIGINT on POSIX; on Windows it exits with 130")
    def test_main_flushes_before_ending_by_sigint(self):
        # The output a batch already printed is kept: stdout is flushed before the process ends itself by SIGINT.
        order: list[str] = []
        out = Mock()
        out.flush.side_effect = lambda: order.append("flush")
        with patch("btc_toolkit.cli._run", side_effect=KeyboardInterrupt), \
                patch("sys.stderr", io.StringIO()), \
                patch("sys.stdout", out), \
                patch("btc_toolkit.cli.os.kill", side_effect=lambda *_: order.append("kill")), \
                patch("btc_toolkit.cli.signal.signal", side_effect=lambda *_: order.append("SIG_DFL")), \
                patch("sys.exit"):
            try:
                cli.main()
            except KeyboardInterrupt:
                self.fail("run() let KeyboardInterrupt out")
        self.assertEqual(order, ["SIG_DFL", "flush", "kill"])

    def test_main_normal_exit_is_unchanged(self):
        with patch("btc_toolkit.cli._run", return_value=0), \
                patch("btc_toolkit.cli.os.kill") as kill, \
                patch("btc_toolkit.cli.signal.signal") as sig, \
                patch("sys.exit") as exit_:
            cli.main()
        exit_.assert_called_once_with(0)
        kill.assert_not_called()
        sig.assert_not_called()


if __name__ == "__main__":
    unittest.main()
