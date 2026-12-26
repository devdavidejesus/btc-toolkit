"""Tests for the OP_RETURN decoder."""

import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from btc_toolkit import cli
from btc_toolkit.api import NotFoundError
from btc_toolkit.opreturn import (
    decode_op_return,
    fetch_raw_transaction,
    _decode_hex_to_text,
    _extract_pushdata,
    OPReturnData,
    TransactionNotFoundError,
)
from btc_toolkit.rawtx import decode_tx
from tests.raw import raw_hex, raw_tx


class TestHexDecode(unittest.TestCase):
    def test_valid_ascii(self):
        self.assertEqual(_decode_hex_to_text("68656c6c6f"), "hello")

    def test_valid_utf8(self):
        text = "caf\u00e9"
        self.assertEqual(_decode_hex_to_text(text.encode("utf-8").hex()), text)

    def test_binary_data_returns_none(self):
        self.assertIsNone(_decode_hex_to_text("ff00fe01"))

    def test_empty_returns_none(self):
        self.assertIsNone(_decode_hex_to_text(""))

    def test_null_bytes_stripped(self):
        hex_data = "00" * 60 + "6c6561726e6d6561626974636f696e"
        self.assertEqual(_decode_hex_to_text(hex_data), "learnmeabitcoin")

    def test_only_null_bytes_returns_none(self):
        self.assertIsNone(_decode_hex_to_text("0000000000"))


class TestExtractPushdata(unittest.TestCase):
    def test_simple_push(self):
        self.assertEqual(_extract_pushdata("05" + "68656c6c6f"), "68656c6c6f")

    def test_pushdata1(self):
        self.assertEqual(_extract_pushdata("4c" + "03" + "aabbcc"), "aabbcc")

    def test_empty(self):
        self.assertIsNone(_extract_pushdata(""))


class TestDecodeOPReturn(unittest.TestCase):
    @patch("btc_toolkit.opreturn.fetch_raw_transaction")
    def test_decode_text_message(self, mock_fetch):
        mock_fetch.return_value = raw_tx("0014" + "ab" * 20, "6a0568656c6c6f")
        results = decode_op_return("a" * 64)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].decoded_text, "hello")
        self.assertEqual(results[0].vout_index, 1)
        self.assertEqual(results[0].size, 5)

    @patch("btc_toolkit.opreturn.fetch_raw_transaction")
    def test_no_opreturn(self, mock_fetch):
        mock_fetch.return_value = raw_tx("0014" + "ab" * 20)
        self.assertEqual(len(decode_op_return("b" * 64)), 0)

    def test_invalid_txid(self):
        with self.assertRaises(ValueError):
            decode_op_return("not-a-valid-txid")

    def test_short_txid(self):
        with self.assertRaises(ValueError):
            decode_op_return("abcdef")


class TestOPReturnData(unittest.TestCase):
    def test_to_dict(self):
        data = OPReturnData(
            txid="a" * 64, vout_index=0, raw_hex="68656c6c6f",
            decoded_text="hello", raw_bytes=b"hello", size=5,
        )
        d = data.to_dict()
        self.assertEqual(d["decoded_text"], "hello")
        self.assertEqual(d["size_bytes"], 5)
        self.assertNotIn("raw_bytes", d)


class TestVerifiedTransaction(unittest.TestCase):
    """The outputs come from a raw transaction that hashes to the txid asked for, not from the API's word."""

    def setUp(self) -> None:
        self.raw = raw_hex("6a0568656c6c6f")
        self.txid = decode_tx(bytes.fromhex(self.raw)).txid

    def _run(self, answer, *argv):
        out = io.StringIO()
        with patch("btc_toolkit.opreturn.get_text", return_value=answer), redirect_stdout(out):
            code = cli.run(["opreturn", self.txid, *argv])
        return code, out.getvalue()

    def test_the_raw_transaction_is_checked_and_decoded(self):
        code, out = self._run(self.raw + "\n")
        self.assertEqual(code, 0)
        self.assertIn("hashes to the txid asked for", out)
        self.assertIn("hello", out)
        code, out = self._run(self.raw, "--json")
        self.assertEqual((code, json.loads(out)["outputs"][0]["decoded_text"]), (0, "hello"))

    def test_another_transaction_is_refused(self):
        lie = raw_hex("6a05" + b"HELLO".hex())
        code, out = self._run(lie)
        self.assertEqual(code, 1)
        self.assertIn(f"hashes to {decode_tx(bytes.fromhex(lie)).txid}, not to {self.txid}", out)
        self.assertNotIn("HELLO", out)
        self.assertNotIn("hashes to the txid asked for", out)

    def test_bytes_that_are_not_a_transaction_are_an_api_error(self):
        for bad in ("", "zz", "<html>", self.raw[:-2], self.raw + "00", self.raw[:-1]):
            with self.subTest(bad=bad[-12:]):
                code, out = self._run(bad, "--json")
                self.assertEqual(code, 1)
                self.assertIn("does not decode", json.loads(out)["error"])

    def test_the_witness_does_not_change_the_answer(self):
        # A txid does not commit to the witness: with or without one, the outputs are the ones it commits to.
        code, out = self._run(raw_hex("6a0568656c6c6f", witness=(b"\x01" * 64,)), "--json")
        self.assertEqual((code, json.loads(out)["outputs"][0]["decoded_text"]), (0, "hello"))

    def test_the_network_reaches_the_request_and_the_addresses(self):
        raw = raw_hex("0014" + "ab" * 20, "6a0568656c6c6f")
        txid = decode_tx(bytes.fromhex(raw)).txid
        for argv in (["opreturn", txid], ["decode", "--txid", txid]):
            out = io.StringIO()
            with self.subTest(argv=argv), redirect_stdout(out), \
                    patch("btc_toolkit.opreturn.get_text", return_value=raw) as get:
                self.assertEqual(cli.run([*argv, "-n", "signet"]), 0)
                get.assert_called_once_with(f"/tx/{txid}/hex", "signet")
        self.assertIn("tb1q", out.getvalue())  # decode shows the address, of the network asked for

    def test_not_found(self):
        with patch("btc_toolkit.opreturn.get_text", side_effect=NotFoundError("404")), \
                self.assertRaises(TransactionNotFoundError):
            fetch_raw_transaction(self.txid)

    def test_an_invalid_txid_is_not_requested(self):
        with patch("btc_toolkit.opreturn.get_text", side_effect=AssertionError("no request")), \
                self.assertRaises(ValueError):
            fetch_raw_transaction("abc")


class TestExtractPushdataOnBadHex(unittest.TestCase):
    def test_extract_pushdata_never_raises_on_non_hex(self):
        for bad in ("\x7f5", "+f04abcd", "zz", "6a 04", "٠١"):
            with self.subTest(bad=bad):
                self.assertIsNone(_extract_pushdata(bad))


class TestScriptParsingEdges(unittest.TestCase):
    """Edge cases of the script parsers, found uncovered by branch coverage."""

    def test_pushdata2_large_message(self):
        # OP_PUSHDATA2 (0x4d) + little-endian length: the path that decoded the
        # 6,458-byte message on mainnet, previously without a test.
        from btc_toolkit.opreturn import _extract_pushdata
        msg = b"x" * 600
        script = "4d" + (600).to_bytes(2, "little").hex() + msg.hex()
        self.assertEqual(_extract_pushdata(script), msg.hex())

    # A non-standard script must never be reported as an empty OP_RETURN:
    # whatever bytes it carries are returned.
    def test_pushdata2_truncated_length(self):
        from btc_toolkit.opreturn import _extract_pushdata
        self.assertEqual(_extract_pushdata("4d58"), "4d58")      # unreadable: the raw bytes

    def test_pushdata1_truncated_length(self):
        from btc_toolkit.opreturn import _extract_pushdata
        self.assertEqual(_extract_pushdata("4c"), "4c")

    def test_unknown_opcode_stops_parsing(self):
        from btc_toolkit.opreturn import _extract_pushdata
        self.assertEqual(_extract_pushdata("50"), "50")                 # OP_RESERVED: raw bytes
        self.assertEqual(_extract_pushdata("02aabb00cc"), "aabb")       # parsed data is kept

    def test_declared_length_longer_than_data(self):
        from btc_toolkit.opreturn import _extract_pushdata
        self.assertEqual(_extract_pushdata("05aabb"), "aabb")           # the bytes that are there

    def test_odd_trailing_nibble_is_ignored(self):
        from btc_toolkit.opreturn import _extract_pushdata
        self.assertIsNone(_extract_pushdata("02aab"))  # odd length: not strict hex

    def test_mostly_binary_payload_is_not_text(self):
        from btc_toolkit.opreturn import _decode_hex_to_text
        self.assertIsNone(_decode_hex_to_text("01" * 9 + "41"))  # 9 control chars, 1 "A"


class TestDecodeEdges(unittest.TestCase):
    def test_not_found_maps_to_transaction_not_found(self):
        from btc_toolkit.api import NotFoundError
        from btc_toolkit.opreturn import TransactionNotFoundError, fetch_transaction
        with patch("btc_toolkit.opreturn.get_json", side_effect=NotFoundError("404")), \
                self.assertRaises(TransactionNotFoundError):
            fetch_transaction("0" * 64)

    def test_response_without_txid_is_an_api_error(self):
        # #103: Mempool.space and Esplora always send txid, so an answer without it
        # is not the transaction that was asked for.
        from btc_toolkit.api import MempoolAPIError
        from btc_toolkit.opreturn import fetch_transaction
        with patch("btc_toolkit.opreturn.get_json", return_value={"vin": [], "vout": []}), \
                self.assertRaises(MempoolAPIError) as ctx:
            fetch_transaction("0" * 64)
        self.assertIn("Unexpected response from /tx", str(ctx.exception))
        self.assertIn("no txid", str(ctx.exception))

    def test_op_return_without_payload_is_reported(self):
        # A bare OP_RETURN, OP_RETURN OP_0 and a Runestone marker with no data are
        # still OP_RETURN outputs: reported with an empty payload, not skipped.
        from btc_toolkit.opreturn import decode_op_return
        tx = raw_tx("6a", "6a00", "6a5d", "6a026869")
        with patch("btc_toolkit.opreturn.fetch_raw_transaction", return_value=tx):
            out = decode_op_return("0" * 64)
        self.assertEqual([(o.vout_index, o.raw_hex, o.size, o.decoded_text) for o in out],
                         [(0, "", 0, None), (1, "", 0, None), (2, "", 0, None), (3, "6869", 2, "hi")])

    def test_raw_script_pushdata4_and_small_number_opcodes(self):
        from btc_toolkit.opreturn import _extract_pushdata
        self.assertEqual(_extract_pushdata("4e05000000" + "68656c6c6f"), "68656c6c6f")      # OP_PUSHDATA4
        self.assertEqual(_extract_pushdata("00" + "0568656c6c6f"), "68656c6c6f")           # OP_0, then data
        self.assertEqual(_extract_pushdata("5d" + "0400c0a233"), "00c0a233")               # OP_13 (Runestone)
        self.assertEqual(_extract_pushdata("4e050000"), "4e050000")                        # truncated length: raw
        self.assertEqual(_extract_pushdata("51"), None)                                    # OP_1 only: no data


if __name__ == "__main__":
    unittest.main()
