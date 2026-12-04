"""
Weekly live smoke test: read known, immutable on-chain facts from the real
network and fail loudly if any of them stops reading correctly. Catches
upstream API drift that the mocked unit tests cannot see.
"""

import json
import subprocess
import sys

GENESIS_HASH = "000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f"
SATOSHI = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
CRAIG_TX = "f4ac7abcb689df30ec5e8d829733622f389ca91367c47b319bc582e653cd8cab"
LIQUID_FIRST_MSG = "c103de95817b43f2df635ec6f35ff126ca26a7c6d20570c4b01866b2b3e69a19"
DONATION = "bc1qulq8xfcmgxxumjx3yndkfktqgw2exh0rym45sn"
INSCRIPTION_0_TX = "6fb976ab49dcec017f1e201e84395983204ae1a7c2abf7ced0a85d692e442799"  # ord inscription 0
BLOCK_1_COINBASE = "0e3e2357e806b6cdb1f70b54c3a3a17b6714ee1f0e68bebb44a74b1efd512098"

COMMAND_TIMEOUT = 120  # seconds: a hung command fails its own check instead of the whole job

failures = []


def run(*args):
    proc = subprocess.run([sys.executable, "-m", "btc_toolkit", *args], capture_output=True, text=True,
                          timeout=COMMAND_TIMEOUT)
    data = None
    if "--json" in args and proc.stdout.strip():
        data = json.loads(proc.stdout)
    return proc.returncode, data


def check(name, condition, detail=""):
    suffix = f" — {detail}" if detail and not condition else ""
    print(f"  {'ok  ' if condition else 'FAIL'} {name}{suffix}", flush=True)
    if not condition:
        failures.append(name)


def safe(name, fn):
    try:
        fn()
    except Exception as e:  # any crash is a failure of that check, not of the run
        check(name, False, repr(e))


def block_genesis():
    code, d = run("block", "0", "--json")
    check("block 0 is the genesis block", code == 0 and d["hash"] == GENESIS_HASH and d["tx_count"] == 1, str(d))


def opreturn_craig():
    code, d = run("opreturn", CRAIG_TX, "--json")
    text = d["outputs"][0]["decoded_text"] if code == 0 and d["outputs"] else ""
    check("opreturn decodes the Craig Wright message", "Craig Wright is a liar and a fraud" in text, text)


def tx_liquid():
    code, d = run("tx", LIQUID_FIRST_MSG, "--json")
    ok = code == 0 and d["fee_sats"] == 269 and d["block_height"] == 965818 and d["is_rbf"] is True
    check("tx reads the Liquid first-contact transaction", ok, str(d))


def address_satoshi():
    code, d = run("address", SATOSHI, "--json")
    ok = code == 0 and d["address_type"] == "P2PKH" and d["total"]["sats"] > 5_000_000_000
    check("address: genesis address is P2PKH with > 50 BTC", ok, str(d))


def balance_satoshi():
    code, d = run("balance", SATOSHI, "--json")
    check("balance: genesis address > 50 BTC", code == 0 and d["total"]["sats"] > 5_000_000_000, str(d))


def utxo_small():
    code, d = run("utxo", DONATION, "--json")
    check("utxo answers with a well-formed set", code == 0 and "utxo_count" in d and "utxos" in d, str(d))


def fees_live():
    code, d = run("fees", "--json")
    f = d["fees_sat_vb"] if code == 0 else {}
    check("fees are ordered fastest >= minimum >= 0", code == 0 and f["fastest"] >= f["minimum"] >= 0, str(d))


def signet_tip():
    code, d = run("block", "latest", "--network", "signet", "--json")
    check("signet tip is reachable", code == 0 and d["height"] > 200_000, str(d))


def verify_liquid():
    code, d = run("verify", LIQUID_FIRST_MSG, "--json")
    ok = code == 0 and d["verified"] is True and d["work"] == "strong" and d["block_height"] == 965818
    check("verify proves the Liquid first-contact transaction is in block 965818", ok, str(d))


def decode_liquid():
    code, d = run("decode", "--txid", LIQUID_FIRST_MSG, "--json")
    check("decode --txid recomputes the Liquid transaction's txid", code == 0 and d["txid"] == LIQUID_FIRST_MSG, str(d))


def tx_outputs():
    code, d = run("tx", LIQUID_FIRST_MSG, "--inputs", "--outputs", "--json")
    ok = code == 0 and len(d["inputs"]) == d["input_count"] and all(o["spent"] in (True, False) for o in d["outputs"])
    check("tx --inputs --outputs lists every input and output with its spent state", ok, str(d))


def tx_coinbase():
    # A coinbase: its input spends nothing (prevout null) and it pays no fee. Every field must still read.
    code, d = run("tx", BLOCK_1_COINBASE, "--inputs", "--outputs", "--json")
    ok = code == 0 and d["is_coinbase"] is True and d["fee_sats"] == 0 and d["inputs"][0]["script_type"] == "coinbase"
    check("tx reads the block 1 coinbase (no input value, no fee)", ok, str(d))


def tx_op_return_output():
    # An OP_RETURN output has no address: the API leaves scriptpubkey_address out.
    code, d = run("tx", CRAIG_TX, "--outputs", "--json")
    ok = code == 0 and any(o["script_type"] == "OP_RETURN" and o["address"] is None for o in d["outputs"])
    check("tx --outputs shows an OP_RETURN output without an address", ok, str(d))


def block_by_height():
    code, d = run("block", "840000", "--json")
    check("block 840000 (the fourth halving) is at height 840,000", code == 0 and d["height"] == 840000, str(d))


def inscription_zero():
    code, d = run("inscription", INSCRIPTION_0_TX, "--json")
    ok = code == 0 and d["inscription_count"] >= 1 and d["inscriptions"][0]["content_type"] == "image/png"
    check("inscription finds ord inscription 0 (a PNG)", ok, str(d))


def validate_offline():
    good, _ = run("validate", SATOSHI, "--json")
    typo, _ = run("validate", SATOSHI[:-1] + "b", "--json")
    check("validate accepts a real address and catches a one-character typo", (good, typo) == (0, 2), f"{good}, {typo}")


def not_found_contract():
    code, _ = run("tx", "0" * 64, "--json")
    check("unknown txid exits 1 (network contract)", code == 1, f"exit {code}")


if __name__ == "__main__":
    print("btc-toolkit live smoke test", flush=True)
    checks = [
        ("block", block_genesis), ("opreturn", opreturn_craig), ("tx", tx_liquid),
        ("address", address_satoshi), ("balance", balance_satoshi), ("utxo", utxo_small),
        ("fees", fees_live), ("signet", signet_tip), ("not-found", not_found_contract),
        ("verify", verify_liquid), ("decode", decode_liquid), ("tx-details", tx_outputs),
        ("inscription", inscription_zero), ("validate", validate_offline), ("coinbase", tx_coinbase),
        ("op-return-output", tx_op_return_output), ("block-height", block_by_height),
    ]
    for name, fn in checks:
        safe(name, fn)
    print(f"\n{len(checks) - len(failures)}/{len(checks)} checks passed")
    sys.exit(1 if failures else 0)
