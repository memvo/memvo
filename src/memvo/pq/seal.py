"""Seals and proofs: a vault's state, signed with SLH-DSA.

A seal commits to every entry in the vault through a Merkle tree (the
RFC 9162 shape: leaf = SHA-256(0x00 || leaf data), node = SHA-256(0x01 || l || r)).
The root is signed with SLH-DSA-SHAKE-128s, a hash-based signature from
FIPS 205. Checking a seal or a proof needs only the standard library.

A proof shows one entry to someone else: the verbatim row, its path to the
sealed root, and the seal. They learn that entry and the vault's size, and
nothing about the other entries.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import slhdsa

SEAL_FORMAT = "memvo-seal/1"
PROOF_FORMAT = "memvo-proof/1"
ALG = "SLH-DSA-SHAKE-128s"
CONTEXT = SEAL_FORMAT.encode()
PARAMS = slhdsa.PARAMS[ALG]

_LEAF_COLS = (
    "e.id, e.account, e.day, COALESCE(e.exact, e.amount), e.currency, e.raw_sha256, s.sha256, e.raw"
)


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _leaf_data(row) -> list:
    """What a leaf commits to. The raw text is covered through its SHA-256."""
    eid, account, day, amount, currency, raw_sha, src_sha = row[:7]
    return [eid, account, day, amount, currency, raw_sha, src_sha]


def leaf_hash(data: list) -> bytes:
    return hashlib.sha256(b"\x00" + canonical(data)).digest()


def _node(left: bytes, right: bytes) -> bytes:
    return hashlib.sha256(b"\x01" + left + right).digest()


def _split(n: int) -> int:
    k = 1
    while k * 2 < n:
        k *= 2
    return k


def merkle_root(leaves: list[bytes]) -> bytes:
    if not leaves:
        return hashlib.sha256(b"").digest()
    if len(leaves) == 1:
        return leaves[0]
    k = _split(len(leaves))
    return _node(merkle_root(leaves[:k]), merkle_root(leaves[k:]))


def merkle_path(m: int, leaves: list[bytes]) -> list[bytes]:
    if len(leaves) <= 1:
        return []
    k = _split(len(leaves))
    if m < k:
        return merkle_path(m, leaves[:k]) + [merkle_root(leaves[k:])]
    return merkle_path(m - k, leaves[k:]) + [merkle_root(leaves[:k])]


def root_from_path(m: int, n: int, leaf: bytes, path: list[bytes]) -> bytes | None:
    if n < 1 or not 0 <= m < n:
        return None
    if n == 1:
        return leaf if not path else None
    if not path:
        return None
    k = _split(n)
    if m < k:
        left = root_from_path(m, k, leaf, path[:-1])
        return None if left is None else _node(left, path[-1])
    right = root_from_path(m - k, n - k, leaf, path[:-1])
    return None if right is None else _node(path[-1], right)


def vault_rows(db: sqlite3.Connection) -> list[tuple]:
    return db.execute(
        f"SELECT {_LEAF_COLS} FROM entries e JOIN sources s ON s.id = e.source_id ORDER BY e.id"
    ).fetchall()


def vault_state(db: sqlite3.Connection) -> tuple[bytes, int, int, list[tuple], list[bytes]]:
    rows = vault_rows(db)
    leaves = [leaf_hash(_leaf_data(r)) for r in rows]
    sources = db.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
    return merkle_root(leaves), len(rows), sources, rows, leaves


def make_seal(db: sqlite3.Connection, sk: bytes, pk: bytes, key_id: str, version: str) -> dict:
    root, n, sources, _, _ = vault_state(db)
    signed = {
        "vault_root": root.hex(),
        "entries": n,
        "sources": sources,
        "sealed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "memvo": version,
        "key": key_id,
    }
    sig = slhdsa.sign(PARAMS, canonical(signed), sk, CONTEXT)
    return {"format": SEAL_FORMAT, "alg": ALG, "signed": signed, "pk": pk.hex(), "sig": sig.hex()}


@dataclass
class Check:
    ok: bool
    signature: bool
    kind: str
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    signed: dict = field(default_factory=dict)
    entry: dict | None = None

    def as_dict(self) -> dict:
        return {
            "ok": self.ok, "signature": self.signature, "kind": self.kind,
            "problems": self.problems, "notes": self.notes, "signed": self.signed, "entry": self.entry,
        }


def _check_signature(seal: dict, expect_pk: bytes | None) -> Check:
    c = Check(ok=False, signature=False, kind="seal")
    if seal.get("format") != SEAL_FORMAT or seal.get("alg") != ALG:
        c.problems.append("not a memvo seal, or an algorithm this version does not know")
        return c
    try:
        pk, sig, signed = bytes.fromhex(seal["pk"]), bytes.fromhex(seal["sig"]), seal["signed"]
    except (KeyError, ValueError, TypeError):
        c.problems.append("seal is malformed")
        return c
    c.signed = signed
    c.signature = slhdsa.verify(PARAMS, canonical(signed), sig, pk, CONTEXT)
    if not c.signature:
        c.problems.append("signature does not match: the seal was altered or signed with another key")
    if expect_pk is not None and pk != expect_pk:
        c.problems.append("seal was signed by a different key than the one given")
    elif expect_pk is None:
        c.notes.append(f"signer key {signed.get('key', '?')}: compare it with the signer's memvo.pub")
    c.ok = not c.problems
    return c


def check_seal(seal: dict, expect_pk: bytes | None = None, db: sqlite3.Connection | None = None) -> Check:
    c = _check_signature(seal, expect_pk)
    if db is not None and c.signature:
        root, n, _, _, _ = vault_state(db)
        if root.hex() == c.signed.get("vault_root"):
            c.notes.append(f"vault matches the seal ({n} entries)")
        else:
            c.problems.append(
                f"vault differs from the seal: sealed {c.signed.get('entries')} entries, vault has {n}"
            )
            c.ok = False
    return c


def make_proof(db: sqlite3.Connection, entry_id: str, seal: dict) -> dict:
    root, n, _, rows, leaves = vault_state(db)
    if root.hex() != seal.get("signed", {}).get("vault_root"):
        raise ValueError("the vault has changed since this seal; run `memvo seal` again first")
    idx = next((i for i, r in enumerate(rows) if r[0] == entry_id), None)
    if idx is None:
        raise ValueError(f"no entry {entry_id}")
    r = rows[idx]
    entry = dict(zip(("id", "account", "day", "amount", "currency", "raw_sha256", "source_sha256"), _leaf_data(r)))
    entry["raw"] = r[7]
    return {
        "format": PROOF_FORMAT,
        "entry": entry,
        "index": idx,
        "size": n,
        "path": [h.hex() for h in merkle_path(idx, leaves)],
        "seal": seal,
    }


def check_proof(proof: dict, expect_pk: bytes | None = None) -> Check:
    c = _check_signature(proof.get("seal") or {}, expect_pk)
    c.kind = "proof"
    try:
        e = proof["entry"]
        data = [e["id"], e["account"], e["day"], e["amount"], e["currency"], e["raw_sha256"], e["source_sha256"]]
        path = [bytes.fromhex(h) for h in proof["path"]]
        idx, size = int(proof["index"]), int(proof["size"])
    except (KeyError, ValueError, TypeError):
        c.problems.append("proof is malformed")
        c.ok = False
        return c
    c.entry = e
    if hashlib.sha256(str(e.get("raw", "")).encode()).hexdigest() != e["raw_sha256"]:
        c.problems.append("the raw text does not match its sha256")
    root = root_from_path(idx, size, leaf_hash(data), path)
    if root is None or root.hex() != c.signed.get("vault_root") or size != c.signed.get("entries"):
        c.problems.append("entry is not part of the sealed vault")
    c.ok = not c.problems
    return c


def check_file(doc: dict, expect_pk: bytes | None = None, db: sqlite3.Connection | None = None) -> Check:
    if doc.get("format") == PROOF_FORMAT:
        return check_proof(doc, expect_pk)
    return check_seal(doc, expect_pk, db)
