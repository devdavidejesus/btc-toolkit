"""
UTXO set inspector.

Lists the unspent transaction outputs (UTXOs) of a Bitcoin address
via the Mempool.space API.

Endpoint:
    GET /api/address/:address/utxo
        -> [ { txid, vout, value, status: { confirmed,
               block_height?, block_hash?, block_time? } }, ... ]

Values are in satoshis.
"""

from dataclasses import dataclass

from typing import Any
from .api import get_json, as_array, field_bool, field_hash, field_int, field_object, field_opt_int
from .api import BadRequestError, MempoolAPIError, NotFoundError
from .balance import _validate_address, AddressNotFoundError, SATS_PER_BTC


@dataclass
class Utxo:
    """A single unspent transaction output."""

    txid: str
    vout: int
    value: int
    confirmed: bool
    block_height: int | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "txid": self.txid,
            "vout": self.vout,
            "value_sats": self.value,
            "confirmed": self.confirmed,
            "block_height": self.block_height,
        }


@dataclass
class UtxoSet:
    """The full UTXO set of an address, with aggregates."""

    address: str
    utxos: list[Utxo]

    @property
    def total_sats(self) -> int:
        return sum(u.value for u in self.utxos)

    @property
    def confirmed_count(self) -> int:
        return sum(1 for u in self.utxos if u.confirmed)

    @property
    def unconfirmed_count(self) -> int:
        return sum(1 for u in self.utxos if not u.confirmed)

    @staticmethod
    def sats_to_btc(sats: int) -> str:
        """Format satoshis as a BTC string (integer arithmetic)."""
        sign = "-" if sats < 0 else ""
        sats = abs(sats)
        return f"{sign}{sats // SATS_PER_BTC}.{sats % SATS_PER_BTC:08d}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "address": self.address,
            "utxo_count": len(self.utxos),
            "confirmed_count": self.confirmed_count,
            "unconfirmed_count": self.unconfirmed_count,
            "total": {
                "sats": self.total_sats,
                "btc": self.sats_to_btc(self.total_sats),
            },
            "utxos": [u.to_dict() for u in self.utxos],
        }


def get_utxos(
    address: str,
    network: str = "mainnet",
    confirmed_only: bool = False,
) -> UtxoSet:
    """
    Fetch the UTXO set for a Bitcoin address.

    Args:
        address: The Bitcoin address (any type).
        network: 'mainnet', 'testnet' or 'signet'.
        confirmed_only: If True, drop mempool (unconfirmed) UTXOs.

    Returns:
        A UtxoSet sorted by value, largest first.

    Raises:
        ValueError: If the address is invalid (checksum, network or format).
        AddressNotFoundError: If the address is not found upstream.
        MempoolAPIError: On other API errors.
    """
    address = _validate_address(address, network)

    try:
        data = as_array(get_json(f"/address/{address}/utxo", network), "/address/utxo")
    except NotFoundError as e:
        raise AddressNotFoundError(f"Address not found: {address}") from e
    except BadRequestError as e:
        # The address is valid (checked above): mempool.space answers 400 when the UTXO set is too large to list.
        raise MempoolAPIError(
            f"{e} — the API refused to list this address's UTXOs, as it does for addresses with tens of thousands "
            "of them. `balance` still works for such an address."
        ) from e

    path = "/address/utxo"
    utxos = []
    for item in data:
        if not isinstance(item, dict):
            raise MempoolAPIError(f"Unexpected response from {path}: an entry is not an object")
        status = field_object(item, "status", path)
        confirmed = field_bool(status, "confirmed", path)
        block_height = field_opt_int(status, "block_height", path)
        if confirmed and block_height is None:
            raise MempoolAPIError(f"Unexpected response from {path}: a confirmed UTXO without a block height")
        if not confirmed and block_height is not None:
            raise MempoolAPIError(f"Unexpected response from {path}: an unconfirmed UTXO with a block height")
        if confirmed_only and not confirmed:
            continue
        utxos.append(
            Utxo(
                txid=field_hash(item, "txid", path),
                vout=field_int(item, "vout", path),
                value=field_int(item, "value", path),
                confirmed=confirmed,
                block_height=block_height,
            )
        )

    utxos.sort(key=lambda u: u.value, reverse=True)
    return UtxoSet(address=address, utxos=utxos)
