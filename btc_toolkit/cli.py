#!/usr/bin/env python3
"""
btc-toolkit — Bitcoin CLI tools.

A unified command-line toolkit for querying the Bitcoin network via the
Mempool.space API. No Bitcoin Core required, zero external dependencies.

Usage:
    btc-toolkit <command> <item> [--network mainnet|testnet|signet] [--json]
                [--api-url URL] [--timeout SECONDS] [--file PATH]

Commands: opreturn, tx, address, balance, fees, block, utxo, verify, inscription
(read the chain through the API) and validate, decode (offline). Every command
that takes a txid, address or block also reads one item per line from stdin (-)
or --file; decode reads one raw transaction.
Run `btc-toolkit <command> --help` for command-specific options.
"""

import argparse
from collections.abc import Iterable
import contextlib
import io
import json
import os
import signal
import sys
import unicodedata

from . import __version__
from . import colors as c
from .api import custom_api_in_use, get_text, set_api_base, set_timeout
from .api import MempoolAPIError, NotFoundError, SUPPORTED_NETWORKS
from .opreturn import decode_op_return, TransactionNotFoundError, _validate_txid
from .balance import get_balance, AddressNotFoundError
from .fees import get_fees
from .block import get_block, BlockNotFoundError
from .utxo import get_utxos
from .tx import get_tx, TxInput, TxOutput
from .address import get_address_overview
from .encoding import parse_address
from .inscription import get_inscriptions
from .rawtx import decode_tx, parse_hex
from .verify import STRONG_DIFFICULTY, NotConfirmedError, VerificationError, format_difficulty, verify_tx


BANNER = r"""
  ___ _____ ___   _____ ___   ___  _    _  _____ _____
 | _ )_   _/ __| |_   _/ _ \ / _ \| |  | |/ /_ _|_   _|
 | _ \ | || (__    | || (_) | (_) | |__| ' < | |  | |
 |___/ |_| \___|   |_| \___/ \___/|____|_|\_\___| |_|
"""

_EXPLORER = {
    "mainnet": "https://mempool.space",
    "testnet": "https://mempool.space/testnet",
    "signet": "https://mempool.space/signet",
}

# Bidirectional-text controls can reorder what a terminal shows ("Trojan Source").
# Zero-width joiner and non-joiner: they join emoji or shape Persian and Indic text, and hide nothing on their own.
_JOINERS = {"\u200c", "\u200d"}
# Characters that show nothing but that Unicode does not class as format characters (Cf): the combining grapheme
# joiner, Hangul fillers, Khmer inherent vowels, Mongolian and other variation selectors, unassigned ignorables.
_INVISIBLE = {"\u034f", "\u115f", "\u1160", "\u17b4", "\u17b5", "\u2065", "\u3164", "\uffa0",
              *map(chr, range(0x180B, 0x1810)), *map(chr, range(0xFE00, 0xFE10)), *map(chr, range(0xFFF0, 0xFFF9)),
              *map(chr, range(0xE0000, 0xE1000))}
# Text and emoji presentation (as in "\u2764\ufe0f"): kept after a visible character, escaped in a run.
_PRESENTATION = {"\ufe0e", "\ufe0f"}
_BIDI_CONTROLS = {"\u061c", "\u200e", "\u200f", *map(chr, range(0x202A, 0x202F)), *map(chr, range(0x2066, 0x206A))}


def _explorer_url(network: str, kind: str, ident: str) -> str | None:
    """mempool.space link for the network; None with your own API (its explorer is unknown, and links leak)."""
    if custom_api_in_use():
        return None
    base = _EXPLORER.get(network)
    return f"{base}/{kind}/{ident}" if base else None


def _print_link(network: str, kind: str, ident: str, prefix: str = "") -> None:
    url = _explorer_url(network, kind, ident)
    if url:
        url = _terminal_safe(url)  # ident can be user input (an address that failed lookup)
        print(f"  {prefix}{c.dim(url) if not prefix else url}" + ("" if prefix else "\n"))


def _short(text: str, head: int = 8, tail: int = 8) -> str:
    """Shorten a long hash for a header line; short (often invalid) input is shown whole."""
    return text if len(text) <= head + tail + 1 else f"{text[:head]}...{text[-tail:]}"


def _error(message: str) -> None:
    """Print an error to stderr. With stderr closed (`2>&-`, pythonw), say nothing: never fall back to stdout."""
    if sys.stderr is not None:
        print(message, file=sys.stderr)


def _terminal_safe(text: str) -> str:
    """
    Escape control characters before printing untrusted text to a terminal.

    Anyone can write an OP_RETURN, an API can be hostile or broken, and items
    read with --file may come from someone else. Without this, such text could
    carry ANSI/OSC escape sequences (rewrite the screen, the window title,
    links), bidi controls that reorder what is displayed, or invisible format
    characters (zero-width spaces, Unicode tag characters, variation selectors)
    that hide text from the reader but not from a program reading the output.
    They are shown escaped (\\x1b, \\u200b). The zero-width joiner and
    non-joiner, which join emoji or shape Persian and Indic text, are kept, and
    so is a single text or emoji presentation selector after a visible
    character. Used for on-chain text, error messages and echoed input.
    """
    return "".join(
        ch.encode("unicode_escape").decode("ascii") if _hidden(ch, before) else ch
        for before, ch in zip(" " + text, text, strict=False)
    )


def _hidden(ch: str, before: str) -> bool:
    """Whether `ch`, which follows `before`, controls the terminal or does not show."""
    if ch in _JOINERS:
        return False
    if ch in _PRESENTATION:
        return before.isspace() or before in _JOINERS or _hidden(before, "x") or before in _PRESENTATION
    return unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Zl", "Zp") or ch in _BIDI_CONTROLS or ch in _INVISIBLE


# ──────────────────────────────────────────────────────────────────────
# opreturn subcommand
# ──────────────────────────────────────────────────────────────────────

def _cmd_opreturn(args: argparse.Namespace) -> int:
    if args.json_output:
        return _opreturn_json(args)
    if args.raw:
        return _opreturn_raw(args)

    print(c.orange(BANNER))
    print(c.dim(f"  btc-toolkit v{__version__} · opreturn · {_source()}\n"))

    txid_short = _terminal_safe(_short(args.txid))
    print(f"  {c.bold('TXID:')}    {txid_short}")
    print(f"  {c.bold('Network:')} {args.network}")
    print(f"  {'─' * 48}\n")

    try:
        results = decode_op_return(args.txid, args.network)
    except TransactionNotFoundError:
        print(f"  {c.red('✗')} Transaction not found.\n")
        _print_link(args.network, "tx", args.txid, prefix="Verify: ")
        return 1
    except MempoolAPIError as e:
        print(f"  {c.red('✗')} API error: {_terminal_safe(str(e))}\n")
        return 1
    except ValueError as e:
        print(f"  {c.red('✗')} {_terminal_safe(str(e))}\n")
        return 2

    if not results:
        print(f"  {c.yellow('⚠')}  No OP_RETURN outputs found in this transaction.\n")
        return 0

    print(f"  {c.green('✓')} Found {len(results)} OP_RETURN output(s):\n")

    for r in results:
        print(f"  {c.bold(f'Output #{r.vout_index}')}")
        if r.protocol:
            print(f"  ├─ Protocol: {c.cyan(_PROTOCOL_NAMES.get(r.protocol, r.protocol))}")
        print(f"  ├─ Size:     {r.size} bytes")
        hex_preview = r.raw_hex[:64] + ("…" if len(r.raw_hex) > 64 else "")
        print(f"  ├─ Hex:      {c.dim(hex_preview or '(empty)')}")
        if r.decoded_text:
            print(f"  └─ Message:  {c.green(_terminal_safe(r.decoded_text))}")
        elif r.size == 0:
            print(f"  └─ Message:  {c.dim('(no data)')}")
        else:
            print(f"  └─ Message:  {c.dim('(binary data — not UTF-8 text)')}")
        print()

    _print_link(args.network, "tx", args.txid)
    return 0


_PROTOCOL_NAMES = {
    "runes": "Runes (Runestone)",
    "omni": "Omni Layer",
    "witness_commitment": "SegWit witness commitment (BIP 141)",
}


def _opreturn_raw(args: argparse.Namespace) -> int:
    """--raw: only the payload hex, one line per OP_RETURN output; errors on stderr."""
    try:
        results = decode_op_return(args.txid, args.network)
    except ValueError as e:
        _error(f"Error: {_terminal_safe(str(e))}")
        return 2
    except MempoolAPIError as e:  # includes TransactionNotFoundError
        _error(f"Error: {_terminal_safe(str(e))}")
        return 1
    for r in results:
        print(r.raw_hex)
    return 0


def _opreturn_json(args: argparse.Namespace) -> int:
    try:
        results = decode_op_return(args.txid, args.network)
    except ValueError as e:  # invalid input -> exit 2, same as text mode
        print(json.dumps({"error": str(e), "txid": args.txid}, indent=_indent()))
        return 2
    except (TransactionNotFoundError, MempoolAPIError) as e:
        print(json.dumps({"error": str(e), "txid": args.txid}, indent=_indent()))
        return 1

    output = {
        "txid": args.txid.strip().lower(),  # valid by now; same form as outputs[].txid
        "network": args.network,
        "op_return_count": len(results),
        "outputs": [r.to_dict() for r in results],
    }
    print(json.dumps(output, indent=_indent()))
    return 0


# ──────────────────────────────────────────────────────────────────────
# balance subcommand
# ──────────────────────────────────────────────────────────────────────

def _cmd_balance(args: argparse.Namespace) -> int:
    if args.json_output:
        return _balance_json(args)

    print(c.orange(BANNER))
    print(c.dim(f"  btc-toolkit v{__version__} · balance · {_source()}\n"))

    addr_short = args.address if len(args.address) <= 24 else (
        f"{args.address[:12]}...{args.address[-8:]}"
    )
    print(f"  {c.bold('Address:')} {_terminal_safe(addr_short)}")
    print(f"  {c.bold('Network:')} {args.network}")
    print(f"  {'─' * 48}\n")

    try:
        bal = get_balance(args.address, args.network)
    except AddressNotFoundError:
        print(f"  {c.red('✗')} Address not found.\n")
        _print_link(args.network, "address", args.address, prefix="Verify: ")
        return 1
    except MempoolAPIError as e:
        print(f"  {c.red('✗')} API error: {_terminal_safe(str(e))}\n")
        return 1
    except ValueError as e:
        print(f"  {c.red('✗')} {_terminal_safe(str(e))}\n")
        return 2

    confirmed_btc = bal.sats_to_btc(bal.confirmed_sats)
    total_btc = bal.sats_to_btc(bal.total_sats)

    print(f"  {c.bold('Confirmed:')}   {c.green(confirmed_btc + ' BTC')}")
    print(f"  {c.dim(f'              {bal.confirmed_sats:,} sats')}")

    if bal.unconfirmed_sats != 0:
        unconf_btc = bal.sats_to_btc(bal.unconfirmed_sats)
        color = c.yellow if bal.unconfirmed_sats > 0 else c.red
        print(f"  {c.bold('Unconfirmed:')} {color(unconf_btc + ' BTC')}")
        print(f"  {c.dim(f'              {bal.unconfirmed_sats:,} sats (mempool)')}")
        print(f"  {c.bold('Total:')}       {c.green(total_btc + ' BTC')}")

    print()
    txs_line = f"Confirmed txs: {bal.confirmed_tx_count}  ·  Mempool txs: {bal.mempool_tx_count}"
    print(f"  {c.dim(txs_line)}")
    print()
    _print_link(args.network, "address", args.address)
    return 0


def _balance_json(args: argparse.Namespace) -> int:
    try:
        bal = get_balance(args.address, args.network)
    except ValueError as e:  # invalid input -> exit 2, same as text mode
        print(json.dumps({"error": str(e), "address": args.address}, indent=_indent()))
        return 2
    except (AddressNotFoundError, MempoolAPIError) as e:
        print(json.dumps({"error": str(e), "address": args.address}, indent=_indent()))
        return 1

    output = {"network": args.network, **bal.to_dict()}
    print(json.dumps(output, indent=_indent()))
    return 0


# ──────────────────────────────────────────────────────────────────────
# fees subcommand
# ──────────────────────────────────────────────────────────────────────

def _cmd_fees(args: argparse.Namespace) -> int:
    if args.json_output:
        return _fees_json(args)

    print(c.orange(BANNER))
    print(c.dim(f"  btc-toolkit v{__version__} · fees · {_source()}\n"))

    print(f"  {c.bold('Network:')} {args.network}")
    print(f"  {'─' * 48}\n")

    try:
        est = get_fees(args.network)
    except MempoolAPIError as e:
        print(f"  {c.red('✗')} API error: {_terminal_safe(str(e))}\n")
        return 1

    print(f"  {c.bold('Recommended fee rates (sat/vB):')}\n")
    print(f"  ├─ Fastest (~10 min):   {c.green(str(est.fastest))}")
    print(f"  ├─ Half hour (~30 min): {c.green(str(est.half_hour))}")
    print(f"  ├─ Hour (~60 min):      {c.yellow(str(est.hour))}")
    print(f"  ├─ Economy:             {c.yellow(str(est.economy))}")
    print(f"  └─ Minimum:             {c.dim(str(est.minimum))}")
    print()
    print(f"  {c.bold('Mempool backlog:')}\n")
    print(f"  ├─ Pending txs:  {est.mempool_tx_count:,}")
    print(f"  ├─ Size:         {est.mempool_vsize_mb:.2f} vMB")
    print(f"  └─ ~Blocks to clear: {est.blocks_to_clear:.1f}")
    print()
    if args.network in _EXPLORER and not custom_api_in_use():
        print(f"  {c.dim(_EXPLORER[args.network])}\n")
    return 0


def _fees_json(args: argparse.Namespace) -> int:
    try:
        est = get_fees(args.network)
    except MempoolAPIError as e:
        print(json.dumps({"error": str(e)}, indent=_indent()))
        return 1

    output = {"network": args.network, **est.to_dict()}
    print(json.dumps(output, indent=_indent()))
    return 0


# ──────────────────────────────────────────────────────────────────────
# block subcommand
# ──────────────────────────────────────────────────────────────────────

def _cmd_block(args: argparse.Namespace) -> int:
    if args.json_output:
        return _block_json(args)

    print(c.orange(BANNER))
    print(c.dim(f"  btc-toolkit v{__version__} · block · {_source()}\n"))

    print(f"  {c.bold('Block:')}   {_terminal_safe(args.ref)}")
    print(f"  {c.bold('Network:')} {args.network}")
    print(f"  {'─' * 48}\n")

    try:
        blk = get_block(args.ref, args.network)
    except BlockNotFoundError:
        print(f"  {c.red('✗')} Block not found: {_terminal_safe(args.ref)}\n")
        return 1
    except MempoolAPIError as e:
        print(f"  {c.red('✗')} API error: {_terminal_safe(str(e))}\n")
        return 1
    except ValueError as e:
        print(f"  {c.red('✗')} {_terminal_safe(str(e))}\n")
        return 2

    hash_short = f"{blk.hash[:16]}...{blk.hash[-8:]}"
    prev_short = (
        f"{blk.previousblockhash[:16]}...{blk.previousblockhash[-8:]}"
        if blk.previousblockhash else c.dim("(none — genesis block)")
    )

    print(f"  {c.bold(f'Block #{blk.height:,}')}\n")
    print(f"  ├─ Hash:        {c.green(hash_short)}")
    print(f"  ├─ Mined:       {blk.timestamp_utc}")
    print(f"  ├─ Txs:         {blk.tx_count:,}")
    print(f"  ├─ Size:        {blk.size_mb:.2f} MB ({blk.size:,} bytes)")
    print(f"  ├─ Weight:      {blk.weight:,} WU")
    print(f"  ├─ Difficulty:  {format_difficulty(blk.difficulty)}")
    print(f"  ├─ Nonce:       {blk.nonce}")
    print(f"  └─ Previous:    {prev_short}")
    print()
    _print_link(args.network, "block", blk.hash)
    return 0


def _block_json(args: argparse.Namespace) -> int:
    try:
        blk = get_block(args.ref, args.network)
    except ValueError as e:  # invalid input -> exit 2, same as text mode
        print(json.dumps({"error": str(e), "ref": args.ref}, indent=_indent()))
        return 2
    except (BlockNotFoundError, MempoolAPIError) as e:
        print(json.dumps({"error": str(e), "ref": args.ref}, indent=_indent()))
        return 1

    output = {"network": args.network, **blk.to_dict()}
    print(json.dumps(output, indent=_indent()))
    return 0


# ──────────────────────────────────────────────────────────────────────
# utxo subcommand
# ──────────────────────────────────────────────────────────────────────

def _cmd_utxo(args: argparse.Namespace) -> int:
    if args.json_output:
        return _utxo_json(args)

    print(c.orange(BANNER))
    print(c.dim(f"  btc-toolkit v{__version__} · utxo · {_source()}\n"))

    addr_short = args.address if len(args.address) <= 24 else (
        f"{args.address[:12]}...{args.address[-8:]}"
    )
    print(f"  {c.bold('Address:')} {_terminal_safe(addr_short)}")
    print(f"  {c.bold('Network:')} {args.network}")
    print(f"  {'─' * 48}\n")

    try:
        us = get_utxos(args.address, args.network, args.confirmed_only)
    except AddressNotFoundError:
        print(f"  {c.red('✗')} Address not found.\n")
        return 1
    except MempoolAPIError as e:
        print(f"  {c.red('✗')} API error: {_terminal_safe(str(e))}\n")
        return 1
    except ValueError as e:
        print(f"  {c.red('✗')} {_terminal_safe(str(e))}\n")
        return 2

    if not us.utxos:
        print(f"  {c.yellow('⚠')}  No UTXOs found for this address.\n")
        return 0

    label = "confirmed " if args.confirmed_only else ""
    print(f"  {c.green('✓')} {len(us.utxos)} {label}UTXO(s) · "
          f"{c.bold(us.sats_to_btc(us.total_sats) + ' BTC')} total\n")

    shown = us.utxos[: args.limit]
    for u in shown:
        txid_short = f"{u.txid[:12]}...{u.txid[-6:]}"
        status = c.green("✓ confirmed") if u.confirmed else c.yellow("⧗ mempool")
        height = f"#{u.block_height:,}" if u.block_height else "—"
        print(f"  ├─ {txid_short}:{u.vout}")
        print(f"  │  {us.sats_to_btc(u.value)} BTC ({u.value:,} sats) · "
              f"{status} · {c.dim(height)}")

    remaining = len(us.utxos) - len(shown)
    if remaining > 0:
        print(f"  └─ {c.dim(f'… and {remaining} more (use --limit to show more)')}")
    else:
        print(f"  └─ {c.dim('end')}")

    print()
    if us.unconfirmed_count and not args.confirmed_only:
        _dim_line = f"Confirmed: {us.confirmed_count}  ·  Mempool: {us.unconfirmed_count}"
        print(f"  {c.dim(_dim_line)}")
        print()
    _print_link(args.network, "address", args.address)
    return 0


def _utxo_json(args: argparse.Namespace) -> int:
    try:
        us = get_utxos(args.address, args.network, args.confirmed_only)
    except ValueError as e:  # invalid input -> exit 2, same as text mode
        print(json.dumps({"error": str(e), "address": args.address}, indent=_indent()))
        return 2
    except (AddressNotFoundError, MempoolAPIError) as e:
        print(json.dumps({"error": str(e), "address": args.address}, indent=_indent()))
        return 1

    output = {"network": args.network, **us.to_dict()}
    print(json.dumps(output, indent=_indent()))
    return 0


# ──────────────────────────────────────────────────────────────────────
# tx subcommand
# ──────────────────────────────────────────────────────────────────────

def _cmd_tx(args: argparse.Namespace) -> int:
    if args.json_output:
        return _tx_json(args)

    print(c.orange(BANNER))
    print(c.dim(f"  btc-toolkit v{__version__} · tx · {_source()}\n"))

    txid_short = _terminal_safe(_short(args.txid))
    print(f"  {c.bold('TXID:')}    {txid_short}")
    print(f"  {c.bold('Network:')} {args.network}")
    print(f"  {'─' * 48}\n")

    try:
        tx = get_tx(args.txid, args.network, inputs=args.inputs, outputs=args.outputs)
    except TransactionNotFoundError:
        print(f"  {c.red('✗')} Transaction not found.\n")
        return 1
    except MempoolAPIError as e:
        print(f"  {c.red('✗')} API error: {_terminal_safe(str(e))}\n")
        return 1
    except ValueError as e:
        print(f"  {c.red('✗')} {_terminal_safe(str(e))}\n")
        return 2

    if tx.confirmed:
        status = c.green(f"✓ confirmed · block #{tx.block_height:,}")
        if tx.block_time_utc:
            status += c.dim(f" · {tx.block_time_utc}")
    else:
        status = c.yellow("⧗ unconfirmed (mempool)")

    print(f"  {c.bold('Status:')}   {status}")

    flags = []
    if tx.is_coinbase:
        flags.append(c.cyan("coinbase"))
    if tx.is_rbf:
        flags.append(c.yellow("RBF"))
    if flags:
        print(f"  {c.bold('Flags:')}    {' · '.join(flags)}")
    print()

    print(f"  {c.bold('Amounts:')}\n")
    if not tx.is_coinbase:
        print(f"  ├─ Total in:   {tx.total_input:,} sats")
    print(f"  ├─ Total out:  {tx.total_output:,} sats")
    if not tx.is_coinbase:
        print(f"  ├─ Fee:        {c.green(f'{tx.fee:,} sats')}")
        print(f"  └─ Fee rate:   {c.green(f'{tx.fee_rate:.2f} sat/vB')}")
    else:
        print(f"  └─ Fee:        {c.dim('0 (coinbase — collects block reward)')}")
    print()

    print(f"  {c.bold('Structure:')}\n")
    print(f"  ├─ Inputs:     {tx.input_count}")
    print(f"  ├─ Outputs:    {tx.output_count}")
    print(f"  ├─ Size:       {tx.size:,} bytes")
    print(f"  ├─ Weight:     {tx.weight:,} WU")
    print(f"  ├─ vSize:      {tx.vsize:,} vB")
    print(f"  ├─ Version:    {tx.version}")
    print(f"  └─ Locktime:   {tx.locktime}")
    print()
    if tx.inputs is not None:
        _print_inputs(tx.inputs)
    if tx.outputs is not None:
        _print_outputs(tx.outputs)
    _print_link(args.network, "tx", tx.txid)
    return 0


def _print_inputs(inputs: list[TxInput]) -> None:
    print(f"  {c.bold('Inputs:')}\n")
    for n, i in enumerate(inputs):
        corner = "└─" if n == len(inputs) - 1 else "├─"
        bar = "  " if n == len(inputs) - 1 else "│ "
        if i.is_coinbase:
            print(f"  {corner} #{i.index}  {c.cyan('coinbase')} (new coins: block reward + fees)")
            continue
        seq = f"seq {i.sequence:#010x}" + (" · RBF" if i.sequence < 0xFFFFFFFE else "")
        print(f"  {corner} #{i.index}  {i.value:,} sats  {i.address or c.dim('(no address)')}  {c.dim(i.script_type)}")
        print(f"  {bar}    {c.dim(f'spends {i.prev_txid}:{i.prev_vout} · {seq}')}")
    print()


def _print_outputs(outputs: list[TxOutput]) -> None:
    print(f"  {c.bold('Outputs:')}\n")
    for n, o in enumerate(outputs):
        corner = "└─" if n == len(outputs) - 1 else "├─"
        bar = "  " if n == len(outputs) - 1 else "│ "
        print(f"  {corner} #{o.index}  {o.value:,} sats  {o.address or c.dim('(no address)')}  {c.dim(o.script_type)}")
        if o.spent is None:
            continue
        if o.script_type == "OP_RETURN":
            state = c.dim("unspendable (OP_RETURN)")
        elif not o.spent:
            state = c.green("unspent")
        elif o.spending_txid:
            vin = f":{o.spending_vin}" if o.spending_vin is not None else ""
            state = c.yellow(f"spent by {o.spending_txid}{vin}")
        else:
            state = c.yellow("spent")
        print(f"  {bar}    {state}")
    print()


def _tx_json(args: argparse.Namespace) -> int:
    try:
        tx = get_tx(args.txid, args.network, inputs=args.inputs, outputs=args.outputs)
    except ValueError as e:  # invalid input -> exit 2, same as text mode
        print(json.dumps({"error": str(e), "txid": args.txid}, indent=_indent()))
        return 2
    except (TransactionNotFoundError, MempoolAPIError) as e:
        print(json.dumps({"error": str(e), "txid": args.txid}, indent=_indent()))
        return 1

    output = {"network": args.network, **tx.to_dict()}
    print(json.dumps(output, indent=_indent()))
    return 0


# ──────────────────────────────────────────────────────────────────────
# address subcommand
# ──────────────────────────────────────────────────────────────────────

def _cmd_address(args: argparse.Namespace) -> int:
    if args.json_output:
        return _address_json(args)

    print(c.orange(BANNER))
    print(c.dim(f"  btc-toolkit v{__version__} · address · {_source()}\n"))

    addr_short = args.address if len(args.address) <= 24 else (
        f"{args.address[:12]}...{args.address[-8:]}"
    )
    print(f"  {c.bold('Address:')} {_terminal_safe(addr_short)}")
    print(f"  {c.bold('Network:')} {args.network}")
    print(f"  {'─' * 48}\n")

    try:
        ov = get_address_overview(args.address, args.network)
    except AddressNotFoundError:
        print(f"  {c.red('✗')} Address not found.\n")
        return 1
    except MempoolAPIError as e:
        print(f"  {c.red('✗')} API error: {_terminal_safe(str(e))}\n")
        return 1
    except ValueError as e:
        print(f"  {c.red('✗')} {_terminal_safe(str(e))}\n")
        return 2

    bal = ov.balance
    print(f"  {c.bold('Type:')}        {c.cyan(ov.address_type)}")
    print(f"  {c.bold('Confirmed:')}   {c.green(bal.sats_to_btc(bal.confirmed_sats) + ' BTC')}")
    if bal.unconfirmed_sats != 0:
        color = c.yellow if bal.unconfirmed_sats > 0 else c.red
        print(f"  {c.bold('Unconfirmed:')} {color(bal.sats_to_btc(bal.unconfirmed_sats) + ' BTC')}")
        print(f"  {c.bold('Total:')}       {c.green(bal.sats_to_btc(bal.total_sats) + ' BTC')}")
    print()
    print(f"  {c.bold('Lifetime:')}\n")
    print(f"  ├─ Received:   {bal.sats_to_btc(bal.funded_sats)} BTC")
    print(f"  ├─ Spent:      {bal.sats_to_btc(bal.spent_sats)} BTC")
    print(f"  ├─ Confirmed txs: {bal.confirmed_tx_count:,}")
    print(f"  └─ Mempool txs:   {bal.mempool_tx_count}")
    print()
    _print_link(args.network, "address", args.address)
    return 0


def _address_json(args: argparse.Namespace) -> int:
    try:
        ov = get_address_overview(args.address, args.network)
    except (AddressNotFoundError, MempoolAPIError) as e:
        print(json.dumps({"error": str(e), "address": args.address}, indent=_indent()))
        return 1
    except ValueError as e:
        print(json.dumps({"error": str(e), "address": args.address}, indent=_indent()))
        return 2

    output = {"network": args.network, **ov.to_dict()}
    print(json.dumps(output, indent=_indent()))
    return 0


# ──────────────────────────────────────────────────────────────────────
# validate subcommand (offline)
# ──────────────────────────────────────────────────────────────────────

def _source() -> str:
    """Where the data comes from, for the line under the banner."""
    return "custom API" if custom_api_in_use() else "Mempool.space API"


def _header(command: str, label: str, value: str, network: str, source: str | None = None) -> None:
    print(c.orange(BANNER))
    print(c.dim(f"  btc-toolkit v{__version__} · {command} · {source or _source()}\n"))
    print(f"  {c.bold(label)} {_terminal_safe(value)}")
    print(f"  {c.bold('Network:')} {network}")
    print(f"  {'─' * 48}\n")


def _cmd_validate(args: argparse.Namespace) -> int:
    address = args.address.strip()
    try:
        if not address:
            raise ValueError("Address cannot be empty")
        parsed = parse_address(address, args.network)
    except ValueError as e:
        if args.json_output:
            print(json.dumps({"error": f"Invalid address: {e}", "address": args.address, "valid": False},
                             indent=_indent()))
        else:
            _header("validate", "Address:", address, args.network, source="offline")
            print(f"  {c.red('✗')} Invalid: {_terminal_safe(str(e))}\n")
        return 2
    if args.json_output:
        print(json.dumps({"network": args.network, "valid": True, **parsed.to_dict()}, indent=_indent()))
        return 0
    _header("validate", "Address:", parsed.address, args.network, source="offline")
    print(f"  {c.green('✓')} Valid {parsed.to_dict()['chain']} address — checksum verified, nothing sent anywhere\n")
    print(f"  ├─ Type:     {c.cyan(parsed.address_type)}")
    if parsed.witness_version is not None:
        print(f"  ├─ Witness:  version {parsed.witness_version}")
        print(f"  └─ Program:  {parsed.program.hex()}")
    else:
        print(f"  └─ Hash160:  {parsed.program.hex()}")
    print()
    return 0


# ──────────────────────────────────────────────────────────────────────
# inscription subcommand
# ──────────────────────────────────────────────────────────────────────

def _cmd_inscription(args: argparse.Namespace) -> int:
    try:
        found = get_inscriptions(args.txid, args.network)
        error, code = None, 0
    except TransactionNotFoundError as e:
        error, code = str(e), 1
    except MempoolAPIError as e:
        error, code = f"API error: {e}", 1
    except ValueError as e:
        error, code = str(e), 2
    if args.json_output:
        if error is not None:
            print(json.dumps({"error": error.removeprefix("API error: "), "txid": args.txid}, indent=_indent()))
            return code
        print(json.dumps({"network": args.network, "txid": args.txid.strip().lower(),
                          "inscription_count": len(found), "inscriptions": [e.to_dict() for e in found]},
                         indent=_indent()))
        return 0
    _header("inscription", "TXID:   ", _short(args.txid), args.network)
    if error is not None:
        print(f"  {c.red('✗')} {_terminal_safe(error)}\n")
        return code
    if not found:
        print(f"  {c.yellow('⚠')}  No inscription envelope found in this transaction's inputs.\n")
        return 0
    print(f"  {c.green('✓')} Found {len(found)} inscription envelope(s):\n")
    for env in found:
        print(f"  {c.bold(env.inscription_id)}")
        print(f"  ├─ Input:        #{env.input_index}")
        print(f"  ├─ Content type: {_terminal_safe(env.content_type or '(none)')}")
        if env.content_encoding:
            print(f"  ├─ Encoding:     {_terminal_safe(env.content_encoding)}")
        if env.metaprotocol:
            print(f"  ├─ Metaprotocol: {_terminal_safe(env.metaprotocol)}")
        for parent in env.parents:
            print(f"  ├─ Parent:       {parent}")
        if env.delegate:
            print(f"  ├─ Delegate:     {env.delegate}")
        if env.pointer is not None:
            print(f"  ├─ Pointer:      {env.pointer}")
        text = env.body_text
        corner = "├─" if text is not None else "└─"
        print(f"  ├─ Body:         {len(env.body):,} bytes")
        print(f"  {corner} SHA-256:      {c.dim(env.body_sha256)}")
        if text is not None:
            preview = text if len(text) <= 300 else text[:300] + "…"
            print(f"  └─ Text:         {c.green(_terminal_safe(preview))}")
        print()
    print(f"  {c.dim('Envelope detection, not the ord index: no inscription numbers, sats or owners.')}\n")
    _print_link(args.network, "tx", args.txid.strip().lower())
    return 0


# ──────────────────────────────────────────────────────────────────────
# decode subcommand (offline, or the raw tx of a txid)
# ──────────────────────────────────────────────────────────────────────

def _cmd_decode(args: argparse.Namespace) -> int:
    source = "offline"
    try:
        if args.decode_txid is not None:
            if args.rawtx is not None:
                raise ValueError("pass either a raw transaction or --txid, not both")
            txid = _validate_txid(args.decode_txid)
            try:
                text = get_text(f"/tx/{txid}/hex", args.network)
            except NotFoundError as e:
                raise TransactionNotFoundError(f"Transaction not found: {txid}") from e
            source = _source()
        elif args.rawtx is None or args.rawtx == "-":
            if sys.stdin is None or (args.rawtx is None and sys.stdin.isatty()):
                raise ValueError("missing raw transaction: pass the hex, pipe it via stdin, or use --txid")
            try:
                text = sys.stdin.read().replace("\ufeff", "")
            except OSError as e:
                raise ValueError(f"cannot read stdin: {e}") from None
        else:
            text = args.rawtx
        if args.decode_txid is None:
            text = text.strip().removeprefix("0x").removeprefix("0X")
            if len(text) == 64 and all(ch in "0123456789abcdefABCDEF" for ch in text):
                raise ValueError("this looks like a txid, not a raw transaction: use  btc-toolkit decode --txid <txid>")
        try:
            tx = decode_tx(parse_hex(text), args.network)
        except ValueError as e:
            if args.decode_txid is not None:  # the API's bytes are malformed: an API problem, not the user's input
                raise MempoolAPIError(f"the raw transaction from the API does not decode: {e}") from None
            raise
        if args.decode_txid is not None and tx.txid != txid:
            raise MempoolAPIError(f"the raw transaction from the API hashes to {tx.txid}, not to {txid}")
    except (TransactionNotFoundError, MempoolAPIError) as e:
        return _decode_error(args, str(e), 1)
    except ValueError as e:
        return _decode_error(args, str(e), 2)

    if args.json_output:
        print(json.dumps({"network": args.network, **tx.to_dict()}, indent=_indent()))
        return 0
    _header("decode", "TXID:   ", f"{tx.txid[:8]}...{tx.txid[-8:]}", args.network, source=source)
    if args.decode_txid is not None:
        print(f"  {c.green('✓')} The raw transaction hashes to the txid asked for (recomputed locally)")
        if tx.segwit:
            print(f"  {c.dim('  The txid does not cover the witness: the WTXID, the sizes and the witness items')}")
            print(f"  {c.dim('  below are not covered by this check.')}")
        print()
    print(f"  ├─ TXID:       {tx.txid}")
    if tx.segwit:
        print(f"  ├─ WTXID:      {tx.wtxid}")
    print(f"  ├─ Version:    {tx.version}  ·  Locktime: {tx.locktime}" + ("  ·  RBF" if tx.is_rbf else ""))
    print(f"  ├─ Size:       {tx.size:,} bytes  ·  Weight: {tx.weight:,} WU  ·  vSize: {tx.vsize:,} vB")
    print(f"  ├─ Total out:  {tx.total_output:,} sats")
    fee_note = "unknown: a raw transaction does not carry the values it spends (once broadcast: tx)"
    print(f"  └─ Fee:        {c.dim(fee_note)}\n")
    print(f"  {c.bold('Inputs:')}\n")
    for n, i in enumerate(tx.inputs):
        corner = "└─" if n == len(tx.inputs) - 1 else "├─"
        if i.is_coinbase:
            print(f"  {corner} #{n}  {c.cyan('coinbase')}")
        else:
            wit = f" · witness: {len(i.witness)} item(s)" if i.witness else ""
            print(f"  {corner} #{n}  spends {i.prev_txid[:16]}…:{i.prev_vout}  "
                  f"{c.dim(f'seq {i.sequence:#010x}{wit}')}")
    print(f"\n  {c.bold('Outputs:')}\n")
    for n, o in enumerate(tx.outputs):
        corner = "└─" if n == len(tx.outputs) - 1 else "├─"
        print(f"  {corner} #{n}  {o.value:,} sats  {o.address or c.dim('(no address)')}  {c.dim(o.script_type)}")
    print()
    return 0


def _decode_error(args: argparse.Namespace, message: str, code: int) -> int:
    if args.json_output:
        print(json.dumps({"error": message, **({"txid": args.decode_txid} if args.decode_txid is not None else {})},
                         indent=_indent()))
    else:
        _header("decode", "Input:  ", _short(args.decode_txid or args.rawtx or "(stdin)"), args.network,
                source=_source() if args.decode_txid is not None else "offline")
        print(f"  {c.red('✗')} {_terminal_safe(message)}\n")
    return code


# ──────────────────────────────────────────────────────────────────────
# verify subcommand
# ──────────────────────────────────────────────────────────────────────

def _cmd_verify(args: argparse.Namespace) -> int:
    try:
        v = verify_tx(args.txid, args.network)
        error, code = None, 0
    except TransactionNotFoundError as e:
        error, code = str(e), 1
    except (NotConfirmedError, VerificationError) as e:
        error, code = str(e), 1
    except MempoolAPIError as e:
        error, code = f"API error: {e}", 1
    except ValueError as e:
        error, code = str(e), 2
    if args.json_output:
        if error is not None:
            print(json.dumps({"error": error.removeprefix("API error: "), "txid": args.txid, "verified": False},
                             indent=_indent()))
            return code
        print(json.dumps({"network": args.network, **v.to_dict()}, indent=_indent()))
        return 0
    _header("verify", "TXID:   ", _short(args.txid), args.network)
    if error is not None:
        print(f"  {c.red('✗')} {_terminal_safe(error)}\n")
        return code
    where = f"block {_short(v.block_hash)} ({v.block_time_utc})"  # the header's own fields; the height is the API's
    if v.work == "strong":
        print(f"  {c.green('✓ VERIFIED')} — included in {where}\n")
    else:
        print(f"  {c.yellow('⚠ CONSISTENT, WEAK WORK')} — the proof leads to {where}\n")
    print(f"  {c.dim(f'Block {v.block_hash} · height #{v.block_height:,}, as reported by the API')}\n")
    for n, (name, detail) in enumerate(v.checks):
        corner = "└─" if n == len(v.checks) - 1 else "├─"
        bar = "  " if n == len(v.checks) - 1 else "│ "
        print(f"  {corner} {c.green('✓')} {name}")
        print(f"  {bar}   {c.dim(detail)}")
    print()
    for line in _verify_notes(v.work, args.network):
        print(f"  {c.dim(line)}")
    print()
    _print_link(args.network, "block", v.block_hash)
    return 0


def _verify_notes(work: str, network: str) -> list[str]:
    strong = format_difficulty(STRONG_DIFFICULTY)
    if work == "strong":
        return ["Computed from the raw bytes, not taken on the API's word. Forging this header would",
                f"take difficulty {strong}+ of work. The block height is the API's, and only",
                "a full node proves the block is in the chain everyone follows."]
    if network == "mainnet":
        why = [f"The header's difficulty is below {strong}: an old block, or a cheap forgery."]
    elif network == "signet":
        why = ["On signet difficulty can be minimal, and block signatures are not checked."]
    elif network == "testnet":
        why = ["On testnet difficulty can be minimal."]
    else:
        why = ["The chain behind your API is unknown: if it serves mainnet, pass both --api-url <url> and",
               "-n mainnet (-n alone switches to mempool.space)."]
    return why + ["Every hash checks out, but this much work is cheap enough to fake. Treat it as consistency,",
                  "not proof. Only a full node proves the block is in the chain everyone follows."]


# ──────────────────────────────────────────────────────────────────────
# argument parser
# ──────────────────────────────────────────────────────────────────────

_BATCH = False  # set by run() when reading multiple items (stdin / --file)

ENV_API_URL = "BTC_TOOLKIT_API_URL"
ENV_NETWORK = "BTC_TOOLKIT_NETWORK"
ENV_TIMEOUT = "BTC_TOOLKIT_TIMEOUT"


def _indent() -> int | None:
    """Pretty JSON for humans; one object per line (JSON Lines) in batch mode."""
    return None if _BATCH else 2


def _positive_int(value: str) -> int:
    try:
        n = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"invalid int value: {value!r}") from None
    if n < 1:
        raise argparse.ArgumentTypeError(f"must be at least 1, got {value}")
    return n


def _add_common_flags(parser: argparse.ArgumentParser, batch: bool = False) -> None:
    parser.add_argument(
        "--api-url", dest="api_url", default=None, metavar="URL",
        help="Custom Mempool instance API root (e.g. http://umbrel.local:3006/api). "
             f"Add -n to say which chain it serves (else 'custom'). Your node, your rules. Env: ${ENV_API_URL}.",
    )
    parser.add_argument(
        "--timeout", dest="timeout", type=float, default=None, metavar="SECONDS",
        help=f"Per-request timeout in seconds (default 15). Env: ${ENV_TIMEOUT}.",
    )
    if batch:
        parser.add_argument(
            "--file", dest="file", default=None, metavar="PATH",
            help="Read one item per line from PATH (blank lines and lines starting "
                 "with # are ignored). With --json, output is JSON Lines.",
        )


def _add_api_url(parser: argparse.ArgumentParser) -> None:
    # kept for readability at call sites; batch-capable commands opt in below
    _add_common_flags(parser, batch=parser.prog.split()[-1] not in ("fees", "decode"))


def _positional_key(args: argparse.Namespace) -> str | None:
    for key in ("txid", "address", "ref"):
        if hasattr(args, key):
            return key
    return None


def _collect_items(args: argparse.Namespace, key: str | None) -> list[str] | None:
    """Return the list of items for batch mode, or None for a single run."""
    if key is None:
        return None
    file_path = getattr(args, "file", None)
    value = getattr(args, key)
    if file_path is None and value != "-":
        return None
    if file_path is not None and value not in (None, "-"):
        # both a positional and --file: the file wins, positional must be '-'
        raise ValueError("use '-' as the positional when passing --file")
    if file_path is None and (sys.stdin is None or sys.stdin.isatty()):
        raise ValueError(f"missing {key}: pass a value, use --file, or pipe items via stdin")
    if file_path is None:
        return _clean_lines(sys.stdin)
    with open(file_path, encoding="utf-8-sig") as fh:  # -sig: tolerate a BOM (Windows Notepad)
        return _clean_lines(fh)


def _clean_lines(lines: Iterable[str]) -> list[str]:
    """Strip each line (and any byte-order mark); drop blanks and # comments."""
    return [s for s in (line.replace("\ufeff", "").strip() for line in lines) if s and not s.startswith("#")]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="btc-toolkit",
        description="Bitcoin CLI tools — read the chain through the Mempool.space API (or your own instance), "
                    "and check addresses and raw transactions offline. No Bitcoin Core required.",
        epilog="Exit codes: 0 ok, 1 network/API failure (incl. a failed verify), 2 invalid input, 130 Ctrl+C. "
               "github.com/devdavidejesus/btc-toolkit",
    )
    parser.add_argument(
        "-v", "--version", action="version", version=f"%(prog)s {__version__}"
    )

    subparsers = parser.add_subparsers(dest="command", metavar="<command>")
    subparsers.required = True

    # opreturn
    p_op = subparsers.add_parser(
        "opreturn", help="Decode OP_RETURN messages from a transaction."
    )
    p_op.add_argument("txid", nargs="?", default="-", help="Transaction ID (64-char hex), or - for stdin.")
    p_op.add_argument(
        "-n", "--network", choices=SUPPORTED_NETWORKS, default=None,
        help=f"Bitcoin network (default: ${ENV_NETWORK}, else mainnet).",
    )
    p_op.add_argument(
        "--json", action="store_true", dest="json_output",
        help="Output as JSON.",
    )
    p_op.add_argument(
        "--raw", action="store_true", help="Show raw hex only (one per line).",
    )
    _add_api_url(p_op)
    p_op.set_defaults(func=_cmd_opreturn)

    # balance
    p_bal = subparsers.add_parser(
        "balance", help="Check the confirmed and unconfirmed balance of an address."
    )
    p_bal.add_argument("address", nargs="?", default="-", help="Bitcoin address (any type), or - to read from stdin.")
    p_bal.add_argument(
        "-n", "--network", choices=SUPPORTED_NETWORKS, default=None,
        help=f"Bitcoin network (default: ${ENV_NETWORK}, else mainnet).",
    )
    p_bal.add_argument(
        "--json", action="store_true", dest="json_output",
        help="Output as JSON.",
    )
    _add_api_url(p_bal)
    p_bal.set_defaults(func=_cmd_balance)

    # fees
    p_fees = subparsers.add_parser(
        "fees", help="Show recommended fee rates and mempool backlog."
    )
    p_fees.add_argument(
        "-n", "--network", choices=SUPPORTED_NETWORKS, default=None,
        help=f"Bitcoin network (default: ${ENV_NETWORK}, else mainnet).",
    )
    p_fees.add_argument(
        "--json", action="store_true", dest="json_output",
        help="Output as JSON.",
    )
    _add_api_url(p_fees)
    p_fees.set_defaults(func=_cmd_fees)

    # block
    p_blk = subparsers.add_parser(
        "block", help="Show block metadata by height, hash, or 'latest'."
    )
    p_blk.add_argument("ref", nargs="?", default="-", help="Block height, 64-char hash, or 'latest'; - for stdin.",
    )
    p_blk.add_argument(
        "-n", "--network", choices=SUPPORTED_NETWORKS, default=None,
        help=f"Bitcoin network (default: ${ENV_NETWORK}, else mainnet).",
    )
    p_blk.add_argument(
        "--json", action="store_true", dest="json_output",
        help="Output as JSON.",
    )
    _add_api_url(p_blk)
    p_blk.set_defaults(func=_cmd_block)

    # utxo
    p_utxo = subparsers.add_parser(
        "utxo", help="List the unspent outputs (UTXOs) of an address."
    )
    p_utxo.add_argument("address", nargs="?", default="-", help="Bitcoin address (any type), or - to read from stdin.")
    p_utxo.add_argument(
        "-n", "--network", choices=SUPPORTED_NETWORKS, default=None,
        help=f"Bitcoin network (default: ${ENV_NETWORK}, else mainnet).",
    )
    p_utxo.add_argument(
        "--json", action="store_true", dest="json_output",
        help="Output as JSON.",
    )
    p_utxo.add_argument(
        "--confirmed-only", action="store_true",
        help="Exclude unconfirmed (mempool) UTXOs.",
    )
    p_utxo.add_argument(
        "--limit", type=_positive_int, default=15,
        help="Max UTXOs to display (default: 15; JSON always shows all).",
    )
    _add_api_url(p_utxo)
    p_utxo.set_defaults(func=_cmd_utxo)

    # tx
    p_tx = subparsers.add_parser(
        "tx", help="Inspect a transaction: status, fees, size, I/O, RBF."
    )
    p_tx.add_argument("txid", nargs="?", default="-", help="Transaction ID (64-char hex), or - for stdin.")
    p_tx.add_argument(
        "-n", "--network", choices=SUPPORTED_NETWORKS, default=None,
        help=f"Bitcoin network (default: ${ENV_NETWORK}, else mainnet).",
    )
    p_tx.add_argument(
        "--json", action="store_true", dest="json_output",
        help="Output as JSON.",
    )
    p_tx.add_argument(
        "--inputs", action="store_true",
        help="List each input: the output it spends, its value and address.",
    )
    p_tx.add_argument(
        "--outputs", action="store_true",
        help="List each output, its address, and whether it is spent (one more request).",
    )
    _add_api_url(p_tx)
    p_tx.set_defaults(func=_cmd_tx)

    # address
    p_addr = subparsers.add_parser(
        "address", help="Aggregated overview of an address: type, balance, lifetime totals."
    )
    p_addr.add_argument("address", nargs="?", default="-", help="Bitcoin address (any type), or - to read from stdin.")
    p_addr.add_argument(
        "-n", "--network", choices=SUPPORTED_NETWORKS, default=None,
        help=f"Bitcoin network (default: ${ENV_NETWORK}, else mainnet).",
    )
    p_addr.add_argument(
        "--json", action="store_true", dest="json_output",
        help="Output as JSON.",
    )
    _add_api_url(p_addr)
    p_addr.set_defaults(func=_cmd_address)

    # validate (offline)
    p_val = subparsers.add_parser(
        "validate", help="Check an address offline: checksum, network and type. Sends nothing."
    )
    p_val.add_argument("address", nargs="?", default="-", help="Bitcoin address (any type), or - to read from stdin.")
    _add_network_and_json(p_val)
    _add_api_url(p_val)
    p_val.set_defaults(func=_cmd_validate)

    # inscription
    p_ins = subparsers.add_parser(
        "inscription", help="Find Ordinals inscription envelopes in a transaction's inputs."
    )
    p_ins.add_argument("txid", nargs="?", default="-", help="Transaction ID (64-char hex), or - for stdin.")
    _add_network_and_json(p_ins)
    _add_api_url(p_ins)
    p_ins.set_defaults(func=_cmd_inscription)

    # decode
    p_dec = subparsers.add_parser(
        "decode", help="Decode a raw transaction offline (or fetch it with --txid and check its hash)."
    )
    p_dec.add_argument("rawtx", nargs="?", default=None, help="Raw transaction hex, or - for stdin.")
    p_dec.add_argument(
        "--txid", dest="decode_txid", default=None, metavar="TXID",
        help="Fetch the raw transaction of TXID and check that it hashes to TXID.",
    )
    _add_network_and_json(p_dec)
    _add_api_url(p_dec)
    p_dec.set_defaults(func=_cmd_decode)

    # verify
    p_ver = subparsers.add_parser(
        "verify", help="Check a transaction is in a block by computation: its Merkle proof and the header's work."
    )
    p_ver.add_argument("txid", nargs="?", default="-", help="Transaction ID (64-char hex), or - for stdin.")
    _add_network_and_json(p_ver)
    _add_api_url(p_ver)
    p_ver.set_defaults(func=_cmd_verify)

    # `btc-toolkit <command> --help` opens with what the command does.
    for action in subparsers._choices_actions:
        subparsers.choices[action.dest].description = action.help

    return parser


def _add_network_and_json(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "-n", "--network", choices=SUPPORTED_NETWORKS, default=None,
        help=f"Bitcoin network (default: ${ENV_NETWORK}, else mainnet).",
    )
    parser.add_argument("--json", action="store_true", dest="json_output", help="Output as JSON.")


EXIT_INTERRUPTED = 130  # Ctrl+C; no command returns it otherwise


def run(argv: list[str] | None = None) -> int:
    """Main entry point. Returns an exit code."""
    # A stdout that is not UTF-8 (Windows with the output redirected, before Python 3.15) cannot encode the
    # banner or ✓: print "?" for those characters instead of crashing. JSON output is ASCII and is not affected.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="replace")
    try:
        code = _run(argv)
        if sys.stdout is not None:
            sys.stdout.flush()  # a closed pipe shows up here, not when the interpreter exits
        return code
    except BrokenPipeError:
        # The reader went away (`btc-toolkit tx - --json | head -1`): stop quietly, as Python's documentation
        # recommends. Pointing stdout at devnull keeps the interpreter's final flush from failing again.
        _silence_stdout()
        return 1
    except OSError as e:
        # Writing the output failed for another reason: a full disk (`> /dev/full`), an I/O error.
        _silence_stdout()
        _error(f"Error: cannot write the output: {_terminal_safe(e.strerror or str(e))}")
        return 1
    except KeyboardInterrupt:
        # Ctrl+C: end the line and stop without a traceback. Returning 130 lets main() end the process by
        # SIGINT, so a calling shell loop stops too.
        _error("")
        return EXIT_INTERRUPTED


def main() -> None:
    """Console entry point (also `python -m btc_toolkit`). After Ctrl+C on POSIX it ends by SIGINT, so the calling
    shell reports 130 and stops a loop. Only this function touches the signal state: run() can be called from a host
    program, which then gets 130 back instead of being killed."""
    code = run()
    if code == EXIT_INTERRUPTED and os.name != "nt":  # Windows has no such signal exit
        # Default handler first: a second Ctrl+C during the flush below also ends the process without a traceback.
        signal.signal(signal.SIGINT, signal.SIG_DFL)
        with contextlib.suppress(OSError, ValueError, AttributeError):  # keep what a batch already printed
            sys.stdout.flush()
        os.kill(os.getpid(), signal.SIGINT)
    sys.exit(code)


def _silence_stdout() -> None:
    """Point stdout at devnull, so the interpreter's final flush does not fail (and print a traceback) again."""
    with contextlib.suppress(OSError, ValueError, AttributeError):  # no file descriptor, or no stdout at all
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


def _run(argv: list[str] | None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    # Flags win over environment variables. The API is --api-url, else $BTC_TOOLKIT_API_URL — which -n alone
    # overrides, to reach a public preset. The network is -n (it also names the chain of an --api-url); else
    # "custom" (unknown) with an API URL; else $BTC_TOOLKIT_NETWORK; else mainnet.
    flag_api_url = getattr(args, "api_url", None)
    if flag_api_url is not None and not flag_api_url.strip():
        # An empty --api-url (an unset shell variable: --api-url "$NODE") must not fall back to mempool.space.
        _error("Error: --api-url is empty: give your instance's API root, e.g. http://umbrel.local:3006/api")
        return 2
    network_flag = getattr(args, "network", None)
    offline = args.command == "validate" or (args.command == "decode" and getattr(args, "decode_txid", None) is None)
    env_api_url = None if network_flag or offline else os.environ.get(ENV_API_URL) or None
    api_url = getattr(args, "api_url", None) or env_api_url
    if network_flag is None and api_url:
        args.network = "custom"
    elif network_flag is None:
        env_network = os.environ.get(ENV_NETWORK, "").strip().lower()
        if env_network and env_network not in SUPPORTED_NETWORKS:
            _error(f"Error: ${ENV_NETWORK} must be one of {', '.join(SUPPORTED_NETWORKS)}.")
            return 2
        args.network = env_network or "mainnet"
    try:
        set_api_base(api_url)
    except ValueError as e:
        _error(f"Error: {_terminal_safe(str(e))}")
        return 2

    timeout = getattr(args, "timeout", None)
    if timeout is None and os.environ.get(ENV_TIMEOUT):
        try:
            timeout = float(os.environ[ENV_TIMEOUT])
        except ValueError:
            _error(f"Error: ${ENV_TIMEOUT} must be a number.")
            return 2
    if timeout is not None:
        try:
            set_timeout(timeout)
        except ValueError as e:
            _error(f"Error: {_terminal_safe(str(e))}.")
            return 2

    key = _positional_key(args)
    try:
        items = _collect_items(args, key)
    except (OSError, ValueError) as e:
        _error(f"Error: {_terminal_safe(str(e))}")
        return 2
    if items is None:
        code: int = args.func(args)
        return code
    assert key is not None  # items is only a list when a positional key exists

    if not items:
        _error("Error: no items to process.")
        return 2

    global _BATCH
    _BATCH = True
    worst = 0
    try:
        for item in items:
            setattr(args, key, item)
            worst = max(worst, args.func(args))
    finally:
        _BATCH = False
    return worst


if __name__ == "__main__":
    main()
