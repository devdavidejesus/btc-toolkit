"""Each command requests the API paths it should, and in the order it should.

Most tests elsewhere answer any request with a fixed reply, so a command that asked for the wrong endpoint (a typo
in `/address/` or `/tx/`) would still pass. These run each command through `cli.run` with the client it looks up
patched by a mock, and compare the exact paths requested, with the network, in order.
"""

import io
import unittest
from contextlib import redirect_stdout
from typing import Any
from unittest.mock import Mock, call, patch

from btc_toolkit import cli
from tests.test_block import GENESIS_HASH, GENESIS_RESPONSE
from tests.test_cli import ADDR, ADDR_DATA, TX_DATA, TXID
from tests.test_rawtx import GENESIS_TX, GENESIS_TXID
from tests.test_utxo import SAMPLE_UTXOS
from tests.test_verify import GENESIS_HASH as VERIFY_HASH, GENESIS_HEADER


def _answering(replies: dict[str, Any]) -> Mock:
    """A client mock that answers the paths in `replies` and fails on any other path."""

    def answer(path: str, network: str = "mainnet") -> Any:
        if path not in replies:
            raise AssertionError(f"unexpected request: {path}")
        return replies[path]

    return Mock(side_effect=answer)


def _run(argv: list[str]) -> int:
    with redirect_stdout(io.StringIO()), patch("btc_toolkit.colors._USE_COLOR", False):
        return cli.run(argv)


class TestPathsRequested(unittest.TestCase):
    def assert_requests(self, client: Mock, *paths: str) -> None:
        self.assertEqual(client.call_args_list, [call(path, "mainnet") for path in paths])

    def test_balance_requests_the_address(self):
        client = _answering({f"/address/{ADDR}": ADDR_DATA})
        with patch("btc_toolkit.balance.get_json", client):
            self.assertEqual(_run(["balance", ADDR]), 0)
        self.assert_requests(client, f"/address/{ADDR}")

    def test_address_requests_the_address(self):
        client = _answering({f"/address/{ADDR}": ADDR_DATA})
        with patch("btc_toolkit.balance.get_json", client):
            self.assertEqual(_run(["address", ADDR]), 0)
        self.assert_requests(client, f"/address/{ADDR}")

    def test_utxo_requests_the_address_utxo_list(self):
        client = _answering({f"/address/{ADDR}/utxo": SAMPLE_UTXOS})
        with patch("btc_toolkit.utxo.get_json", client):
            self.assertEqual(_run(["utxo", ADDR]), 0)
        self.assert_requests(client, f"/address/{ADDR}/utxo")

    def test_tx_requests_the_transaction(self):
        client = _answering({f"/tx/{TXID}": TX_DATA})
        with patch("btc_toolkit.opreturn.get_json", client):
            self.assertEqual(_run(["tx", TXID]), 0)
        self.assert_requests(client, f"/tx/{TXID}")

    def test_opreturn_requests_the_raw_hex(self):
        client = _answering({f"/tx/{GENESIS_TXID}/hex": GENESIS_TX})
        with patch("btc_toolkit.opreturn.get_text", client):
            self.assertEqual(_run(["opreturn", GENESIS_TXID]), 0)
        self.assert_requests(client, f"/tx/{GENESIS_TXID}/hex")

    def test_inscription_requests_the_transaction(self):
        client = _answering({f"/tx/{TXID}": TX_DATA})
        with patch("btc_toolkit.opreturn.get_json", client):
            self.assertEqual(_run(["inscription", TXID]), 0)
        self.assert_requests(client, f"/tx/{TXID}")

    def test_decode_txid_requests_the_raw_hex(self):
        client = _answering({f"/tx/{GENESIS_TXID}/hex": GENESIS_TX})
        with patch("btc_toolkit.opreturn.get_text", client):
            self.assertEqual(_run(["decode", "--txid", GENESIS_TXID]), 0)
        self.assert_requests(client, f"/tx/{GENESIS_TXID}/hex")

    def test_block_latest_requests_tip_then_hash_then_block(self):
        text = _answering({"/blocks/tip/height": "0", "/block-height/0": GENESIS_HASH})
        data = _answering({f"/block/{GENESIS_HASH}": GENESIS_RESPONSE})
        with patch("btc_toolkit.block.get_text", text), patch("btc_toolkit.block.get_json", data):
            self.assertEqual(_run(["block", "latest"]), 0)
        self.assert_requests(text, "/blocks/tip/height", "/block-height/0")
        self.assert_requests(data, f"/block/{GENESIS_HASH}")

    def test_verify_requests_status_hex_proof_then_header(self):
        seen: list[str] = []
        json_replies = {
            f"/tx/{GENESIS_TXID}/status": {"confirmed": True, "block_height": 0, "block_hash": VERIFY_HASH},
            f"/tx/{GENESIS_TXID}/merkle-proof": {"block_height": 0, "merkle": [], "pos": 0},
        }
        text_replies = {f"/tx/{GENESIS_TXID}/hex": GENESIS_TX, f"/block/{VERIFY_HASH}/header": GENESIS_HEADER}

        def record(replies: dict[str, Any]) -> Mock:
            def answer(path: str, network: str = "mainnet") -> Any:
                seen.append(path)
                if path not in replies:
                    raise AssertionError(f"unexpected request: {path}")
                return replies[path]

            return Mock(side_effect=answer)

        with patch("btc_toolkit.verify.get_json", record(json_replies)), \
                patch("btc_toolkit.verify.get_text", record(text_replies)):
            self.assertEqual(_run(["verify", GENESIS_TXID]), 0)
        self.assertEqual(
            seen,
            [
                f"/tx/{GENESIS_TXID}/status",
                f"/tx/{GENESIS_TXID}/hex",
                f"/tx/{GENESIS_TXID}/merkle-proof",
                f"/block/{VERIFY_HASH}/header",
            ],
        )


if __name__ == "__main__":
    unittest.main()
