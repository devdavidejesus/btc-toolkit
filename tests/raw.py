"""Raw transactions for the tests: what `/tx/:txid/hex` answers."""

from btc_toolkit.rawtx import DecodedTx, RawInput, RawOutput, _serialize, decode_tx


def raw_hex(*scripts: str, coinbase: bool = False, witness: tuple[bytes, ...] = ()) -> str:
    """A transaction with one input and one output per scriptPubKey (hex)."""
    prev = ("0" * 64, 0xFFFFFFFF) if coinbase else ("cd" * 32, 1)
    inputs = [RawInput(*prev, b"", 0xFFFFFFFF, list(witness))]
    outputs = [RawOutput(0, bytes.fromhex(s), None, "") for s in scripts]
    return _serialize(2, inputs, outputs, 0, bool(witness)).hex()


def raw_tx(*scripts: str, coinbase: bool = False) -> DecodedTx:
    """The same, decoded: for tests that replace `fetch_raw_transaction`, whose txid check has its own tests."""
    return decode_tx(bytes.fromhex(raw_hex(*scripts, coinbase=coinbase)))
