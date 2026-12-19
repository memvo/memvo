"""Wallet history from a block explorer's CSV export (Blockscout).

Two of the files an address page offers are read:

  transactions      the chain's own coin, value and fee in wei
  token transfers   one token at a time, chosen by contract address

A token symbol proves nothing: anyone can deploy a second "USDC" and send it to
a public address. So the token is always named by contract, and the other
tokens in the file are left out rather than mixed in.

The file says nothing about which chain it came from. Keep one account per
address, chain and asset.
"""

from __future__ import annotations

import csv
import re
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal

from ..dates import DateError, parse_date
from ..money import EXACT, plain
from .csv_rows import ImportedRow, _records

_COMMON = {"TxHash", "BlockNumber", "UnixTimestamp", "FromAddress", "ToAddress", "Type"}
_NATIVE = _COMMON | {"Value", "Fee", "Status", "ErrCode"}
_TOKENS = _COMMON | {"TokenContractAddress", "TokenSymbol", "TokensTransferred", "Status"}
_ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")
_HASH = re.compile(r"0x[0-9a-fA-F]{64}")
_UINT = re.compile(r"[0-9]{1,78}")
_COIN_DECIMALS = 18
# Public explorers stop an export at this many rows without saying so.
EXPORT_LIMIT = 10_000


class _Skip(Exception):
    pass


class _Nothing(Exception):
    """The row is sound but did not change the balance."""


@dataclass
class WalletResult:
    asset: str
    rows: list[ImportedRow]
    skipped: list[tuple[int, str]]
    notes: list[str] = field(default_factory=list)


def _header(text: str) -> set[str]:
    head = next((ln for ln in text.lstrip("\ufeff").splitlines() if ln.strip()), "")
    return {h.strip().strip('"') for h in head.split(",")}


def looks_like_wallet(text: str) -> bool:
    return _header(text) >= {"TxHash", "BlockNumber", "UnixTimestamp", "FromAddress", "ToAddress"}


def _clean(text: str) -> str:
    """Token symbols and method names are written by strangers."""
    return "".join(c for c in text if c.isprintable()).strip()[:40]


def _uint(text: str, what: str) -> int:
    if not _UINT.fullmatch(text):
        raise _Skip(f"{what} is not a whole number: {_clean(text)!r}")
    return int(text)


def _units(raw: int, decimals: int) -> Decimal:
    return EXACT.scaleb(Decimal(raw), -decimals)


def read_wallet(text: str, token: str | None = None) -> WalletResult:
    names = _header(text)
    if "CallType" in names:
        raise ValueError("this is an internal-transactions export, which memvo does not read yet; "
                         "export transactions or token transfers")
    is_token_file = "TokenContractAddress" in names
    absent = sorted((_TOKENS if is_token_file else _NATIVE) - names)
    if absent:
        raise ValueError(f"explorer export is missing columns: {', '.join(absent)}")
    if token and not is_token_file:
        raise ValueError("--token is for a token-transfers export; this file lists the chain's own coin")

    try:
        records = [r for r in _records(text.lstrip("\ufeff"), csv.excel) if any(c.strip() for c in r[3])]
    except csv.Error as exc:
        raise ValueError(f"not a readable CSV file: {exc}") from exc
    header = [h.strip() for h in records[0][3]]
    body = [(first, last, raw, dict(zip(header, (c.strip() for c in rec))))
            for first, last, raw, rec in records[1:]]

    notes = []
    if len(body) >= EXPORT_LIMIT:
        notes.append(f"{len(body):,} rows: explorers cut long exports, so this file may be incomplete; "
                     "export shorter date ranges")
    decimals, symbol = _COIN_DECIMALS, None
    if is_token_file:
        body, decimals, symbol, others = _pick_token(body, token)
        if others:
            notes.append(f"{others} other token{'s' if others != 1 else ''} in this file left out")
        if any(r.get("UIMultiplier") for *_, r in body):
            notes.append("this token has a display multiplier; amounts are token units before it")

    rows: list[ImportedRow] = []
    skipped: list[tuple[int, str]] = []
    unmoved = 0
    owners: set[str] = set()
    for first, last, raw, rec in body:
        try:
            if any(name not in rec for name in header):
                raise _Skip("row is shorter than the header")
            owner, row = _row(first, last, raw, rec, is_token_file, decimals, symbol)
        except _Nothing:
            unmoved += 1
            continue
        except (_Skip, DateError) as exc:
            skipped.append((first, str(exc)))
            continue
        owners.add(owner)
        rows.append(row)
    if unmoved:
        notes.append(f"{unmoved} row{'s' if unmoved != 1 else ''} moved nothing and left out")
    if not is_token_file:
        notes.append("coins paid out by a contract (internal transactions) are not in this export")
    if len(owners) > 1:
        raise ValueError(f"this file covers {len(owners)} addresses; export one address at a time")
    owner = owners.pop() if owners else ""
    return WalletResult(f"{owner}/{token.lower() if token else 'coin'}" if owner else "", rows, skipped, notes)


def _pick_token(body: list, token: str | None):
    count: Counter[str] = Counter()
    symbols: dict[str, str] = {}
    for *_, rec in body:
        contract = rec.get("TokenContractAddress", "")
        if _ADDRESS.fullmatch(contract):
            count[contract] += 1
            symbols.setdefault(contract, _clean(rec.get("TokenSymbol", "")))
    if token is None:
        listed = "".join(f"\n  {c}  {symbols[c]}  ({n})" for c, n in count.most_common(15))
        more = f"\n  and {len(count) - 15} more" if len(count) > 15 else ""
        raise ValueError("a token-transfers export holds many tokens, and symbols can be faked; "
                         f"pass --token CONTRACT for the one you want:{listed}{more}")
    if not _ADDRESS.fullmatch(token):
        raise ValueError(f"--token takes a contract address (0x and 40 hex digits), got {token!r}")
    mine = [r for r in body if r[3].get("TokenContractAddress", "").lower() == token.lower()]
    if not mine:
        raise ValueError(f"no transfers of {token} in this file")
    stated = {r[3].get("TokenDecimals", "") for r in mine}
    scale = stated.pop() if len(stated) == 1 else ""
    # decimals is a uint8 in the token contract
    if not re.fullmatch(r"[0-9]{1,3}", scale) or int(scale) > 255:
        raise ValueError(f"the file gives no decimals for {token}: an NFT, or an export from an older explorer")
    others = len({c.lower() for c in count} - {token.lower()})
    return mine, int(scale), _clean(mine[0][3]["TokenSymbol"]) or None, others


def _row(first, last, raw, rec, is_token: bool, decimals: int, symbol) -> tuple[str, ImportedRow]:
    if not _HASH.fullmatch(rec["TxHash"]):
        raise _Skip("no transaction hash")
    sender, receiver, way = rec["FromAddress"], rec["ToAddress"], rec["Type"]
    if way not in ("IN", "OUT"):
        raise _Skip("neither sent nor received by this address")
    owner, other = (sender, receiver) if way == "OUT" else (receiver, sender)
    if not _ADDRESS.fullmatch(owner):
        raise _Skip("no address")
    failed = rec["Status"] != "ok"
    moved = _units(_uint(rec["TokensTransferred" if is_token else "Value"], "amount"), decimals)
    value = Decimal(0) if failed or sender.lower() == receiver.lower() else moved

    if is_token:
        amount = -value if way == "OUT" else value
        text = f"{symbol or 'token'} {'sent' if way == 'OUT' else 'received'}"
    else:
        method = _clean(rec.get("MethodName", "")) or ("transfer" if other else "contract creation")
        other = other or rec.get("ContractAddress", "")
        text = f"failed {method}" if failed else method
        amount = value
        if way == "OUT":
            if not _UINT.fullmatch(rec["Fee"]):
                raise _Skip(f"fee is not final: {_clean(rec['Fee'])!r}")
            fee = _units(int(rec["Fee"]), decimals)
            amount = -EXACT.add(value, fee)
            text += f", value {plain(value)}, fee {plain(fee)}"
    if not amount:
        raise _Nothing
    return owner.lower(), ImportedRow(
        first_line=first, last_line=last, raw=raw, when=parse_date(rec["UnixTimestamp"]),
        amount=amount, description=text, counterparty=other, currency=symbol, balance=None,
        ref=rec["TxHash"].lower(),
    )
