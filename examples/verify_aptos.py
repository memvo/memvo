"""Check the SLH-DSA signature on an Aptos transfer with Memvo's own code.

usage: python verify_aptos.py CHAIN_ID TRANSACTION.json     (mainnet is 1, testnet is 2)

The JSON is what an Aptos node returns for one transaction. The signed bytes
are rebuilt here from its fields, so a node that changes the sender, the
recipient or the amount makes the check fail. Only 0x1::aptos_account::transfer
is read: other calls need the types of their arguments.
"""

import hashlib
import json
import sys
from pathlib import Path

from memvo.pq import slhdsa

PARAMS = slhdsa.PARAMS["SLH-DSA-SHA2-128s"]
TRANSFER = "0x1::aptos_account::transfer"
KEY_TYPE = "slh_dsa__sha2_128s"


def _address(text: str) -> bytes:
    return bytes.fromhex(text.removeprefix("0x").rjust(64, "0"))


def _u64(value: str) -> bytes:
    return int(value).to_bytes(8, "little")


def _sized(data: bytes) -> bytes:
    return bytes([len(data)]) + data  # every field here is shorter than 128 bytes


def signed_bytes(tx: dict, chain_id: int) -> bytes:
    """The BCS form of the transaction, behind Aptos's domain prefix."""
    payload = tx["payload"]
    if payload.get("function") != TRANSFER or tx.get("replay_protection_nonce"):
        raise ValueError(f"only plain {TRANSFER} transactions are read")
    recipient, amount = payload["arguments"]
    call = b"\x02" + _address("0x1") + _sized(b"aptos_account") + _sized(b"transfer") + b"\x00"
    args = b"\x02" + _sized(_address(recipient)) + _sized(_u64(amount))
    limits = _u64(tx["max_gas_amount"]) + _u64(tx["gas_unit_price"]) + _u64(tx["expiration_timestamp_secs"])
    raw = _address(tx["sender"]) + _u64(tx["sequence_number"]) + call + args + limits + bytes([chain_id])
    return hashlib.sha3_256(b"APTOS::RawTransaction").digest() + raw


def check(tx: dict, chain_id: int) -> bool:
    auth = tx["signature"]
    keys = auth.get("public_keys") or [auth.get("public_key", {})]
    signatures = auth.get("signatures") or [{"index": 0, "signature": auth.get("signature", {})}]
    message, found = signed_bytes(tx, chain_id), []
    for item in signatures:
        key, sig = keys[item["index"]], item["signature"]
        if key.get("type") == sig.get("type") == KEY_TYPE:
            found.append(slhdsa.verify(PARAMS, message, _hex(sig), _hex(key)))
    if not found:
        raise ValueError("no SLH-DSA signature in this transaction")
    return all(found)


def _hex(item: dict) -> bytes:
    return bytes.fromhex(item["value"].removeprefix("0x"))


def main(args: list[str]) -> int:
    if len(args) != 2:
        print(__doc__.strip(), file=sys.stderr)
        return 1
    try:
        tx = json.loads(Path(args[1]).read_text(encoding="utf-8"))
        ok = check(tx, int(args[0]))
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        print(f"cannot check: {exc}", file=sys.stderr)
        return 1
    print(f"valid: {tx['sender']} signed this transfer" if ok else "NOT VALID")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
