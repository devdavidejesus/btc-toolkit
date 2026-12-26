"""Tests for the transaction inspector."""

import unittest
from unittest.mock import patch

from btc_toolkit.api import MempoolAPIError
from btc_toolkit.tx import get_tx

TXID = "f" * 64

CONFIRMED_TX = {
    "txid": TXID,
    "version": 2,
    "locktime": 0,
    "size": 222,
    "weight": 561,
    "fee": 1500,
    "vin": [
        {
            "is_coinbase": False,
            "sequence": 0xFFFFFFFF,
            "prevout": {"value": 100_000},
        },
    ],
    "vout": [
        {"value": 60_000},
        {"value": 38_500},
    ],
    "status": {
        "confirmed": True,
        "block_height": 900_000,
        "block_hash": "b" * 64,
        "block_time": 1231006505,
    },
}


class TestGetTx(unittest.TestCase):
    @patch("btc_toolkit.tx.fetch_transaction")
    def test_confirmed_tx(self, mock_fetch):
        mock_fetch.return_value = CONFIRMED_TX
        tx = get_tx(TXID)
        self.assertTrue(tx.confirmed)
        self.assertEqual(tx.block_height, 900_000)
        self.assertEqual(tx.fee, 1500)
        self.assertEqual(tx.total_input, 100_000)
        self.assertEqual(tx.total_output, 98_500)
        # fee must equal input - output (consistency)
        self.assertEqual(tx.total_input - tx.total_output, tx.fee)

    @patch("btc_toolkit.tx.fetch_transaction")
    def test_vsize_and_fee_rate(self, mock_fetch):
        mock_fetch.return_value = CONFIRMED_TX
        tx = get_tx(TXID)
        # vsize = ceil(561 / 4) = 141
        self.assertEqual(tx.vsize, 141)
        self.assertAlmostEqual(tx.fee_rate, 1500 / 141, places=4)

    @patch("btc_toolkit.tx.fetch_transaction")
    def test_rbf_detection(self, mock_fetch):
        rbf_tx = dict(CONFIRMED_TX)
        rbf_tx["vin"] = [
            {"is_coinbase": False, "sequence": 0xFFFFFFFD,
             "prevout": {"value": 100_000}},
        ]
        mock_fetch.return_value = rbf_tx
        self.assertTrue(get_tx(TXID).is_rbf)

    @patch("btc_toolkit.tx.fetch_transaction")
    def test_non_rbf_max_sequence(self, mock_fetch):
        mock_fetch.return_value = CONFIRMED_TX
        self.assertFalse(get_tx(TXID).is_rbf)

    @patch("btc_toolkit.tx.fetch_transaction")
    def test_rbf_sequence_threshold(self, mock_fetch):
        for sequence, expected in ((0xFFFFFFFD, True), (0xFFFFFFFE, False), (0xFFFFFFFF, False)):
            with self.subTest(sequence=hex(sequence)):
                tx_data = dict(CONFIRMED_TX)
                tx_data["vin"] = [
                    {"is_coinbase": False, "sequence": sequence, "prevout": {"value": 100_000}},
                ]
                mock_fetch.return_value = tx_data
                self.assertEqual(get_tx(TXID).is_rbf, expected)

    @patch("btc_toolkit.tx.fetch_transaction")
    def test_coinbase_tx(self, mock_fetch):
        coinbase = {
            "txid": TXID,
            "version": 1,
            "locktime": 0,
            "size": 285,
            "weight": 1140,
            "fee": 0,
            "vin": [{"is_coinbase": True, "sequence": 0xFFFFFFFF}],
            "vout": [{"value": 5_000_000_000}],
            "status": {"confirmed": True, "block_height": 0,
                       "block_time": 1231006505},
        }
        mock_fetch.return_value = coinbase
        tx = get_tx(TXID)
        self.assertTrue(tx.is_coinbase)
        self.assertEqual(tx.fee, 0)
        self.assertEqual(tx.total_input, 0)
        self.assertEqual(tx.total_output, 5_000_000_000)

    @patch("btc_toolkit.tx.fetch_transaction")
    def test_unconfirmed_tx(self, mock_fetch):
        mempool_tx = dict(CONFIRMED_TX)
        mempool_tx["status"] = {"confirmed": False}
        mock_fetch.return_value = mempool_tx
        tx = get_tx(TXID)
        self.assertFalse(tx.confirmed)
        self.assertIsNone(tx.block_height)
        self.assertIsNone(tx.block_time_utc)

    @patch("btc_toolkit.tx.fetch_transaction")
    def test_block_time_utc(self, mock_fetch):
        mock_fetch.return_value = CONFIRMED_TX
        # 1231006505 = genesis timestamp, verifiable
        self.assertEqual(get_tx(TXID).block_time_utc, "2009-01-03 18:15:05 UTC")

    @patch("btc_toolkit.tx.fetch_transaction")
    def test_to_dict_structure(self, mock_fetch):
        mock_fetch.return_value = CONFIRMED_TX
        d = get_tx(TXID).to_dict()
        self.assertEqual(d["status"], "confirmed")
        self.assertEqual(d["vsize"], 141)
        self.assertEqual(d["fee_rate_sat_vb"], round(1500 / 141, 2))
        self.assertFalse(d["is_coinbase"])
        self.assertFalse(d["is_rbf"])

    def test_invalid_txid_raises(self):
        with self.assertRaises(ValueError):
            get_tx("nope")

    @patch("btc_toolkit.tx.fetch_transaction")
    def test_empty_vin_or_vout_raises_api_error(self, mock_fetch):
        for field in ("vin", "vout"):
            with self.subTest(field=field):
                bad = dict(CONFIRMED_TX)
                bad[field] = []
                mock_fetch.return_value = bad
                with self.assertRaisesRegex(MempoolAPIError, "no inputs or no outputs"):
                    get_tx(TXID)

    @patch("btc_toolkit.tx.fetch_transaction")
    def test_coinbase_prevout_must_be_missing_null_or_object(self, mock_fetch):
        base_coinbase = {
            "txid": TXID,
            "version": 1,
            "locktime": 0,
            "size": 285,
            "weight": 1140,
            "fee": 0,
            "vout": [{"value": 5_000_000_000}],
            "status": {"confirmed": True, "block_height": 0, "block_time": 1231006505},
        }
        for valid_vin in (
            {"is_coinbase": True, "sequence": 0xFFFFFFFF},
            {"is_coinbase": True, "sequence": 0xFFFFFFFF, "prevout": None},
        ):
            with self.subTest(valid_vin=valid_vin):
                mock_fetch.return_value = {**base_coinbase, "vin": [valid_vin]}
                tx = get_tx(TXID, inputs=True)
                self.assertTrue(tx.is_coinbase)
                self.assertEqual(tx.total_input, 0)
        for bad_prevout in ("", 0, False, []):
            with self.subTest(bad_prevout=bad_prevout):
                mock_fetch.return_value = {
                    **base_coinbase,
                    "vin": [{"is_coinbase": True, "sequence": 0xFFFFFFFF, "prevout": bad_prevout}],
                }
                with self.assertRaisesRegex(MempoolAPIError, "'prevout' is not an object"):
                    get_tx(TXID)

    @patch("btc_toolkit.tx.get_json", return_value=[{"spent": False}, {"spent": False}])
    @patch("btc_toolkit.tx.fetch_transaction")
    def test_scriptpubkey_rejects_whitespace(self, mock_fetch, _mock_outspends):
        for bad_hex in ("51 ae", "51\nae", " 51"):
            with self.subTest(where="inputs", hex=bad_hex):
                tx_data = {
                    **CONFIRMED_TX,
                    "vin": [
                        {
                            "txid": "ab" * 32,
                            "vout": 0,
                            "is_coinbase": False,
                            "sequence": 0xFFFFFFFF,
                            "prevout": {"value": 100_000, "scriptpubkey": bad_hex},
                        },
                    ],
                }
                mock_fetch.return_value = tx_data
                with self.assertRaisesRegex(MempoolAPIError, "'scriptpubkey' is not hex"):
                    get_tx(TXID, inputs=True)
            with self.subTest(where="outputs", hex=bad_hex):
                tx_data = {
                    **CONFIRMED_TX,
                    "vout": [
                        {"value": 60_000, "scriptpubkey": bad_hex},
                        {"value": 38_500, "scriptpubkey": "51"},
                    ],
                }
                mock_fetch.return_value = tx_data
                with self.assertRaisesRegex(MempoolAPIError, "'scriptpubkey' is not hex"):
                    get_tx(TXID, outputs=True)


if __name__ == "__main__":
    unittest.main()
