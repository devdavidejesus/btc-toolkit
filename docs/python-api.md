# Using btc-toolkit as a Python library

Every command is available as a plain, typed function (for `decode --txid`, see
below). The package ships a `py.typed` marker and is checked with
`mypy --strict` in CI, so your type checker sees real types — not `Any`.

```bash
pip install btc-toolkit
```

```python
from btc_toolkit.tx import get_tx
from btc_toolkit.opreturn import decode_op_return

tx = get_tx("c103de95817b43f2df635ec6f35ff126ca26a7c6d20570c4b01866b2b3e69a19")
print(tx.fee, round(tx.fee_rate, 2), tx.block_height)   # 269 1.0 965818  (fee_rate is 269/268 ≈ 1.0037 sat/vB)

for out in decode_op_return(tx.txid):
    print(out.size, out.decoded_text)             # 37 we are whitehats. contact us on chain
```

Every function takes an optional `network`: `"mainnet"`, `"testnet"` or `"signet"`. `"custom"` means an unknown
chain (what the CLI uses for `--api-url` without `-n`). The functions that call the API need `set_api_base()` for it,
and raise `ValueError` without one, before any request; the offline ones (`detect_address_type`, `decode_tx`,
`parse_address`) take it as it is. With `"custom"`, addresses of any network are accepted, `get_tx` takes output
addresses from the API (if valid), and `verify_tx` always reports weak work. After `set_api_base()`, the default
`network="mainnet"` still applies mainnet's rules: pass the chain your instance serves. Any other value raises
`ValueError` (`detect_address_type` and `decode_tx` do not check it). All amounts are **integer satoshis**.

## Functions

| Function | Returns |
|---|---|
| `btc_toolkit.opreturn.decode_op_return(txid, network="mainnet")` | `list[OPReturnData]` |
| `btc_toolkit.balance.get_balance(address, network="mainnet")` | `AddressBalance` |
| `btc_toolkit.address.get_address_overview(address, network="mainnet")` | `AddressOverview` |
| `btc_toolkit.address.detect_address_type(address, network="mainnet")` | `str`, offline. It does **not** validate: an address valid for `network` gets its decoded type (`P2PKH`, `P2SH`, `P2WPKH`, `P2WSH`, `P2TR`, `P2A`, `witness_vN`); anything else is guessed from its prefix and length (`"1"` gives `P2PKH`) or is `unknown`. To validate, use `encoding.parse_address` |
| `btc_toolkit.utxo.get_utxos(address, network="mainnet", confirmed_only=False)` | `UtxoSet` |
| `btc_toolkit.fees.get_fees(network="mainnet")` | `FeeEstimate` |
| `btc_toolkit.block.get_block(ref, network="mainnet")` | `BlockInfo` — `ref` is a string: a decimal height (`"840000"`), a 64-hex hash, or `"latest"` |
| `btc_toolkit.block.get_tip_height(network="mainnet")` | `int` |
| `btc_toolkit.tx.get_tx(txid, network="mainnet", inputs=False, outputs=False)` | `TxInfo`, with `inputs` / `outputs` lists when asked |
| `btc_toolkit.verify.verify_tx(txid, network="mainnet")` | `Verification` — raises `VerificationError` when a check fails. **Returning normally does not mean the proof is strong:** check `v.work == "strong"` (see [Errors](#errors)) |
| `btc_toolkit.inscription.get_inscriptions(txid, network="mainnet")` | `list[Envelope]` |
| `btc_toolkit.rawtx.decode_tx(raw: bytes, network="mainnet")` | `DecodedTx` (offline; `rawtx.parse_hex(text)` turns hex into bytes) |
| `btc_toolkit.encoding.parse_address(address, network="custom")` | `ParsedAddress` (offline, checksum verified; raises `ValueError`) |

`decode --txid` has no function of its own: fetch the bytes with `btc_toolkit.api.get_text(f"/tx/{txid}/hex",
network)`, decode them with `rawtx.decode_tx(rawtx.parse_hex(text), network)`, and compare the result's `.txid` (lowercase hex)
with the txid you asked for.

## Result types

Dataclasses. Fields first; derived values are read-only properties. Each type lives in the module of the function
that returns it (import it from there). All but `Header` have a `to_dict()`, the dictionary behind their
`--json` output.

| Type | Module | Fields | Properties |
|---|---|---|---|
| `OPReturnData` | `btc_toolkit.opreturn` | `txid`, `vout_index`, `raw_hex`, `decoded_text`, `raw_bytes`, `size`, `protocol` | |
| `TxInfo` | `btc_toolkit.tx` | `txid`, `version`, `locktime`, `size`, `weight`, `fee`, `confirmed`, `block_height`, `block_time`, `input_count`, `output_count`, `total_input`, `total_output`, `is_coinbase`, `is_rbf`, `inputs` (`list[TxInput] \| None`), `outputs` (`list[TxOutput] \| None`) | `vsize`, `fee_rate`, `block_time_utc` |
| `AddressBalance` | `btc_toolkit.balance` | `address`, `confirmed_sats`, `unconfirmed_sats`, `confirmed_tx_count`, `mempool_tx_count`, `funded_sats`, `spent_sats` | `total_sats` |
| `AddressOverview` | `btc_toolkit.address` | `balance` (an `AddressBalance`), `address_type` | |
| `UtxoSet` | `btc_toolkit.utxo` | `address`, `utxos` (list of `Utxo`) | `total_sats`, `confirmed_count`, `unconfirmed_count` |
| `Utxo` | `btc_toolkit.utxo` | `txid`, `vout`, `value`, `confirmed`, `block_height` | |
| `FeeEstimate` | `btc_toolkit.fees` | `fastest`, `half_hour`, `hour`, `economy`, `minimum` (sat/vB), `mempool_tx_count`, `mempool_vsize`, `mempool_total_fee` | `mempool_vsize_mb`, `blocks_to_clear` |
| `BlockInfo` | `btc_toolkit.block` | `hash`, `height`, `timestamp`, `tx_count`, `size`, `weight`, `version`, `merkle_root`, `previousblockhash`, `nonce`, `bits`, `difficulty`, `mediantime` | `timestamp_utc`, `size_mb` |
| `TxInput` | `btc_toolkit.tx` | `index`, `prev_txid`, `prev_vout`, `value`, `address`, `script_type`, `sequence`, `is_coinbase` | |
| `TxOutput` | `btc_toolkit.tx` | `index`, `value`, `address`, `script_type`, `spent`, `spending_txid`, `spending_vin` | |
| `Verification` | `btc_toolkit.verify` | `txid`, `block_hash`, `block_height`, `header` (a `Header`), `position`, `branch_length`, `network`, `checks` | `work` (`"strong"` / `"weak"`), `block_time_utc` |
| `Header` | `btc_toolkit.verify` | `version`, `prev_hash`, `merkle_root`, `time`, `bits`, `nonce`, `hash` | `target`, `difficulty`, `work_log2` |
| `Envelope` | `btc_toolkit.inscription` | `inscription_id`, `input_index`, `content_type`, `content_encoding`, `metaprotocol`, `pointer`, `parents`, `delegate`, `metadata_size`, `body` | `body_sha256`, `body_text` |
| `DecodedTx` | `btc_toolkit.rawtx` | `txid`, `wtxid`, `version`, `locktime`, `size`, `base_size`, `segwit`, `inputs` (`RawInput`), `outputs` (`RawOutput`) | `weight`, `vsize`, `total_output`, `is_rbf` |
| `RawInput` | `btc_toolkit.rawtx` | `prev_txid`, `prev_vout`, `script_sig`, `sequence`, `witness` | `is_coinbase` |
| `RawOutput` | `btc_toolkit.rawtx` | `value`, `script`, `address`, `script_type` | |
| `ParsedAddress` | `btc_toolkit.encoding` | `address`, `chain` (`"mainnet"`, `"testnet"` — also signet — or `"regtest"`), `address_type`, `witness_version`, `program` | |

Note the Python attribute names are not always the `--json` keys: `TxInfo.fee`
is `fee_sats` in JSON. The JSON contract is documented separately in
[`json-schema.md`](https://github.com/devdavidejesus/btc-toolkit/blob/main/docs/json-schema.md).

## Errors

```text
ValueError                        invalid input (bad txid, address, height, raw tx) — raised before any request
MempoolAPIError                   network or API failure, including an unexpected response shape
├── BadRequestError               the API refused the request (HTTP 400)
├── NotFoundError
│   ├── TransactionNotFoundError  (btc_toolkit.opreturn)
│   ├── AddressNotFoundError      (btc_toolkit.balance)
│   └── BlockNotFoundError        (btc_toolkit.block)
├── VerificationError             (btc_toolkit.verify) the API's data does not prove inclusion
└── NotConfirmedError             (btc_toolkit.verify) not in a block yet
```

`MempoolAPIError`, `NotFoundError` and `BadRequestError` live in `btc_toolkit.api`. `get_utxos` turns a
`BadRequestError` into a `MempoolAPIError` that explains it (the original is its `__cause__`).

`verify_tx` raises `VerificationError` when the API's data fails one of its checks — never because the proof of work
is small. A header with little proof of work — an old block, testnet, signet, an unknown (`"custom"`) chain, or a
forgery mined at minimum difficulty (about 2^32 hashes on mainnet) — passes every check and returns a `Verification`
whose `work` is `"weak"` (and whose `to_dict()["verified"]` is `True`). Code that must reject forged proofs should
use `network="mainnet"` and require `v.work == "strong"`.

## Configuration

```python
from btc_toolkit.api import set_api_base, set_timeout

set_api_base("http://umbrel.local:3006/api")   # your own Mempool instance
set_timeout(5)                                  # seconds per network operation, per attempt (up to 3 attempts)
```

These are process-wide settings. `set_api_base(None)` / `set_timeout(None)` restore the defaults.

## Stability

The functions in the table and under Configuration, `rawtx.parse_hex` and `api.get_text`, the result types (their
fields, properties and `to_dict()`) and the exceptions above are the public Python API, and follow semantic versioning: removing
or renaming any of them, changing a signature incompatibly, or changing the type or meaning of a field needs a major
version; additions come in minor versions. Names not listed here (helpers such as
`fetch_transaction` or `merkle_root_from_proof`, and anything starting with `_`) may change in any release.
