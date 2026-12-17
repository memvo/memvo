"""SLH-DSA (FIPS 205) in the standard library only.

SLH-DSA is a stateless hash-based signature scheme. Its security rests on the
hash function alone, which is why it is used here: a seal can be checked with
nothing but Python, and no part of it relies on factoring or discrete logs.

All six SHAKE parameter sets are here, and SLH-DSA-SHA2-128s. Memvo's own
seals use SHAKE-128s. The SHA2 set is for signatures made by other software.

Only the "pure" interface is exposed (no pre-hash). The internal functions are
kept public so the NIST ACVP vectors in the tests can exercise them directly.
Signing is not constant-time; it is meant for a key that lives on the
signer's own machine.
"""

from __future__ import annotations

import hashlib
import hmac
import os
from dataclasses import dataclass

__all__ = ["PARAMS", "Params", "keygen", "sign", "verify", "keygen_internal", "sign_internal", "verify_internal"]

WOTS_HASH, WOTS_PK, TREE, FORS_TREE, FORS_ROOTS, WOTS_PRF, FORS_PRF = range(7)


@dataclass(frozen=True)
class Params:
    name: str
    n: int
    h: int
    d: int
    hp: int
    a: int
    k: int
    m: int

    @property
    def sha2(self) -> bool:
        return "-SHA2-" in self.name

    @property
    def len(self) -> int:
        return 2 * self.n + 3

    @property
    def sig_bytes(self) -> int:
        return (1 + self.k * (1 + self.a) + self.h + self.d * self.len) * self.n

    @property
    def pk_bytes(self) -> int:
        return 2 * self.n


PARAMS = {
    p.name: p
    for p in (
        Params("SLH-DSA-SHAKE-128s", 16, 63, 7, 9, 12, 14, 30),
        Params("SLH-DSA-SHAKE-128f", 16, 66, 22, 3, 6, 33, 34),
        Params("SLH-DSA-SHAKE-192s", 24, 63, 7, 9, 14, 17, 39),
        Params("SLH-DSA-SHAKE-192f", 24, 66, 22, 3, 8, 33, 42),
        Params("SLH-DSA-SHAKE-256s", 32, 64, 8, 8, 14, 22, 47),
        Params("SLH-DSA-SHAKE-256f", 32, 68, 17, 4, 9, 35, 49),
        Params("SLH-DSA-SHA2-128s", 16, 63, 7, 9, 12, 14, 30),
    )
}


def _shake(data: bytes, n: int) -> bytes:
    return hashlib.shake_256(data).digest(n)


def _mgf1(seed: bytes, n: int) -> bytes:
    blocks = (hashlib.sha256(seed + i.to_bytes(4, "big")).digest() for i in range((n + 31) // 32))
    return b"".join(blocks)[:n]


def _prf_msg(p: Params, sk_prf: bytes, opt_rand: bytes, m: bytes) -> bytes:
    if p.sha2:
        return hmac.new(sk_prf, opt_rand + m, hashlib.sha256).digest()[:p.n]
    return _shake(sk_prf + opt_rand + m, p.n)


def _h_msg(p: Params, r: bytes, pk_seed: bytes, pk_root: bytes, m: bytes) -> bytes:
    if p.sha2:
        inner = hashlib.sha256(r + pk_seed + pk_root + m).digest()
        return _mgf1(r + pk_seed + inner, p.m)
    return _shake(r + pk_seed + pk_root + m, p.m)


class _Adrs:
    """The 32-byte address: layer(4) tree(12) type(4) then three 4-byte words."""

    __slots__ = ("b",)

    def __init__(self, b: bytes | bytearray | None = None) -> None:
        self.b = bytearray(b) if b is not None else bytearray(32)

    def copy(self) -> "_Adrs":
        return _Adrs(self.b)

    def _set(self, off: int, size: int, v: int) -> None:
        self.b[off:off + size] = v.to_bytes(size, "big")

    def layer(self, v: int) -> None:
        self._set(0, 4, v)

    def tree(self, v: int) -> None:
        self._set(4, 12, v)

    def type_clear(self, t: int) -> None:
        self._set(16, 4, t)
        self.b[20:32] = bytes(12)

    def keypair(self, v: int) -> None:
        self._set(20, 4, v)

    def get_keypair(self) -> int:
        return int.from_bytes(self.b[20:24], "big")

    def chain(self, v: int) -> None:
        self._set(24, 4, v)

    tree_height = chain

    def hash(self, v: int) -> None:
        self._set(28, 4, v)

    tree_index = hash

    def get_tree_index(self) -> int:
        return int.from_bytes(self.b[28:32], "big")


def _base_2b(x: bytes, b: int, out_len: int) -> list[int]:
    out, i, bits, total = [], 0, 0, 0
    mask = (1 << b) - 1
    for _ in range(out_len):
        while bits < b:
            total = (total << 8) | x[i]
            i += 1
            bits += 8
        bits -= b
        out.append((total >> bits) & mask)
    return out


class _Ctx:
    """Per-key hashing context so PK.seed and SK.seed are not passed everywhere."""

    def __init__(self, p: Params, pk_seed: bytes, sk_seed: bytes | None = None) -> None:
        self.p = p
        self.pk_seed = pk_seed
        self.sk_seed = sk_seed
        # SHA2 pads PK.seed to one 64-byte block, so that block is hashed once.
        self._block = hashlib.sha256(pk_seed + bytes(64 - p.n)) if p.sha2 else None

    def _prefix(self, b: bytes | bytearray) -> bytes:
        """What goes before the data: PK.seed and the address, or the 22-byte ADRSc for SHA2."""
        if self._block is not None:
            return bytes(b[3:4] + b[8:16] + b[19:20] + b[20:])
        return self.pk_seed + bytes(b)

    def _hash(self, data: bytes) -> bytes:
        if self._block is None:
            return _shake(data, self.p.n)
        h = self._block.copy()
        h.update(data)
        return h.digest()[:self.p.n]

    def f(self, adrs: _Adrs, m: bytes) -> bytes:
        return self._hash(self._prefix(adrs.b) + m)

    h = f
    t = f

    def prf(self, adrs: _Adrs) -> bytes:
        return self.f(adrs, self.sk_seed)

    # WOTS+ -------------------------------------------------------------

    def _chain(self, x: bytes, i: int, s: int, adrs: _Adrs) -> bytes:
        pre = self._prefix(adrs.b[:28])
        for j in range(i, i + s):
            x = self._hash(pre + j.to_bytes(4, "big") + x)
        return x

    def _wots_msg(self, m: bytes) -> list[int]:
        p = self.p
        msg = _base_2b(m, 4, 2 * p.n)
        csum = sum(15 - v for v in msg) << 4
        return msg + _base_2b(csum.to_bytes(2, "big"), 4, 3)

    def _wots_sk(self, adrs: _Adrs, i: int) -> bytes:
        sk = adrs.copy()
        sk.type_clear(WOTS_PRF)
        sk.keypair(adrs.get_keypair())
        sk.chain(i)
        return self.prf(sk)

    def _wots_pk(self, adrs: _Adrs, tops: list[bytes]) -> bytes:
        pk = adrs.copy()
        pk.type_clear(WOTS_PK)
        pk.keypair(adrs.get_keypair())
        return self.t(pk, b"".join(tops))

    def wots_pkgen(self, adrs: _Adrs) -> bytes:
        tops = []
        for i in range(self.p.len):
            sk = self._wots_sk(adrs, i)
            adrs.chain(i)
            tops.append(self._chain(sk, 0, 15, adrs))
        return self._wots_pk(adrs, tops)

    def wots_sign(self, m: bytes, adrs: _Adrs) -> bytes:
        sig = []
        for i, v in enumerate(self._wots_msg(m)):
            sk = self._wots_sk(adrs, i)
            adrs.chain(i)
            sig.append(self._chain(sk, 0, v, adrs))
        return b"".join(sig)

    def wots_pk_from_sig(self, sig: bytes, m: bytes, adrs: _Adrs) -> bytes:
        n, tops = self.p.n, []
        for i, v in enumerate(self._wots_msg(m)):
            adrs.chain(i)
            tops.append(self._chain(sig[i * n:(i + 1) * n], v, 15 - v, adrs))
        return self._wots_pk(adrs, tops)

    # XMSS --------------------------------------------------------------

    def _xmss_levels(self, adrs: _Adrs) -> list[list[bytes]]:
        """Every node of one XMSS tree, bottom level first."""
        leaves = []
        for i in range(1 << self.p.hp):
            adrs.type_clear(WOTS_HASH)
            adrs.keypair(i)
            leaves.append(self.wots_pkgen(adrs))
        levels = [leaves]
        adrs.type_clear(TREE)
        for z in range(1, self.p.hp + 1):
            prev, cur = levels[-1], []
            adrs.tree_height(z)
            for i in range(len(prev) // 2):
                adrs.tree_index(i)
                cur.append(self.h(adrs, prev[2 * i] + prev[2 * i + 1]))
            levels.append(cur)
        return levels

    def xmss_root(self, adrs: _Adrs) -> bytes:
        return self._xmss_levels(adrs)[-1][0]

    def xmss_sign(self, m: bytes, idx: int, adrs: _Adrs) -> tuple[bytes, bytes]:
        """Returns (signature, root of this tree)."""
        levels = self._xmss_levels(adrs)
        auth = b"".join(levels[j][(idx >> j) ^ 1] for j in range(self.p.hp))
        adrs.type_clear(WOTS_HASH)
        adrs.keypair(idx)
        return self.wots_sign(m, adrs) + auth, levels[-1][0]

    def xmss_pk_from_sig(self, idx: int, sig: bytes, m: bytes, adrs: _Adrs) -> bytes:
        p, n = self.p, self.p.n
        wl = p.len * n
        adrs.type_clear(WOTS_HASH)
        adrs.keypair(idx)
        node = self.wots_pk_from_sig(sig[:wl], m, adrs)
        adrs.type_clear(TREE)
        adrs.tree_index(idx)
        for k in range(p.hp):
            auth = sig[wl + k * n:wl + (k + 1) * n]
            adrs.tree_height(k + 1)
            if (idx >> k) & 1 == 0:
                adrs.tree_index(adrs.get_tree_index() // 2)
                node = self.h(adrs, node + auth)
            else:
                adrs.tree_index((adrs.get_tree_index() - 1) // 2)
                node = self.h(adrs, auth + node)
        return node

    # Hypertree ---------------------------------------------------------

    def ht_sign(self, m: bytes, idx_tree: int, idx_leaf: int) -> bytes:
        p = self.p
        adrs = _Adrs()
        adrs.tree(idx_tree)
        sig, root = self.xmss_sign(m, idx_leaf, adrs)
        out = [sig]
        for j in range(1, p.d):
            idx_leaf = idx_tree & ((1 << p.hp) - 1)
            idx_tree >>= p.hp
            adrs.layer(j)
            adrs.tree(idx_tree)
            sig, root = self.xmss_sign(root, idx_leaf, adrs)
            out.append(sig)
        return b"".join(out)

    def ht_verify(self, m: bytes, sig: bytes, idx_tree: int, idx_leaf: int, pk_root: bytes) -> bool:
        p = self.p
        step = (p.len + p.hp) * p.n
        adrs = _Adrs()
        adrs.tree(idx_tree)
        node = self.xmss_pk_from_sig(idx_leaf, sig[:step], m, adrs)
        for j in range(1, p.d):
            idx_leaf = idx_tree & ((1 << p.hp) - 1)
            idx_tree >>= p.hp
            adrs.layer(j)
            adrs.tree(idx_tree)
            node = self.xmss_pk_from_sig(idx_leaf, sig[j * step:(j + 1) * step], node, adrs)
        return node == pk_root

    # FORS --------------------------------------------------------------

    def _fors_sk(self, adrs: _Adrs, idx: int) -> bytes:
        sk = adrs.copy()
        sk.type_clear(FORS_PRF)
        sk.keypair(adrs.get_keypair())
        sk.tree_index(idx)
        return self.prf(sk)

    def fors_sign(self, md: bytes, adrs: _Adrs) -> bytes:
        p = self.p
        out = []
        for i, leaf in enumerate(_base_2b(md, p.a, p.k)):
            base = i << p.a
            sks = [self._fors_sk(adrs, base + j) for j in range(1 << p.a)]
            adrs.tree_height(0)
            level = []
            for j, sk in enumerate(sks):
                adrs.tree_index(base + j)
                level.append(self.f(adrs, sk))
            auth = []
            for z in range(1, p.a + 1):
                auth.append(level[(leaf >> (z - 1)) ^ 1])
                adrs.tree_height(z)
                off, nxt = (i << (p.a - z)), []
                for j in range(len(level) // 2):
                    adrs.tree_index(off + j)
                    nxt.append(self.h(adrs, level[2 * j] + level[2 * j + 1]))
                level = nxt
            out.append(sks[leaf] + b"".join(auth))
        return b"".join(out)

    def fors_pk_from_sig(self, sig: bytes, md: bytes, adrs: _Adrs) -> bytes:
        p, n = self.p, self.p.n
        roots = []
        for i, leaf in enumerate(_base_2b(md, p.a, p.k)):
            part = sig[i * (p.a + 1) * n:(i + 1) * (p.a + 1) * n]
            adrs.tree_height(0)
            adrs.tree_index((i << p.a) + leaf)
            node = self.f(adrs, part[:n])
            for j in range(p.a):
                auth = part[(j + 1) * n:(j + 2) * n]
                adrs.tree_height(j + 1)
                if (leaf >> j) & 1 == 0:
                    adrs.tree_index(adrs.get_tree_index() // 2)
                    node = self.h(adrs, node + auth)
                else:
                    adrs.tree_index((adrs.get_tree_index() - 1) // 2)
                    node = self.h(adrs, auth + node)
            roots.append(node)
        pk = adrs.copy()
        pk.type_clear(FORS_ROOTS)
        pk.keypair(adrs.get_keypair())
        return self.t(pk, b"".join(roots))


def _split_digest(p: Params, digest: bytes) -> tuple[bytes, int, int]:
    md_len = (p.k * p.a + 7) // 8
    tree_len = (p.h - p.hp + 7) // 8
    leaf_len = (p.hp + 7) // 8
    md = digest[:md_len]
    idx_tree = int.from_bytes(digest[md_len:md_len + tree_len], "big") % (1 << (p.h - p.hp))
    idx_leaf = int.from_bytes(digest[md_len + tree_len:md_len + tree_len + leaf_len], "big") % (1 << p.hp)
    return md, idx_tree, idx_leaf


def keygen_internal(p: Params, sk_seed: bytes, sk_prf: bytes, pk_seed: bytes) -> tuple[bytes, bytes]:
    """Returns (secret key, public key) as FIPS 205 byte strings."""
    adrs = _Adrs()
    adrs.layer(p.d - 1)
    root = _Ctx(p, pk_seed, sk_seed).xmss_root(adrs)
    return sk_seed + sk_prf + pk_seed + root, pk_seed + root


def sign_internal(p: Params, m: bytes, sk: bytes, addrnd: bytes | None) -> bytes:
    n = p.n
    if len(sk) != 4 * n:
        raise ValueError("wrong secret key length")
    sk_seed, sk_prf, pk_seed, pk_root = (sk[i * n:(i + 1) * n] for i in range(4))
    ctx = _Ctx(p, pk_seed, sk_seed)
    r = _prf_msg(p, sk_prf, addrnd if addrnd is not None else pk_seed, m)
    md, idx_tree, idx_leaf = _split_digest(p, _h_msg(p, r, pk_seed, pk_root, m))
    adrs = _Adrs()
    adrs.tree(idx_tree)
    adrs.type_clear(FORS_TREE)
    adrs.keypair(idx_leaf)
    sig_fors = ctx.fors_sign(md, adrs)
    pk_fors = ctx.fors_pk_from_sig(sig_fors, md, adrs)
    return r + sig_fors + ctx.ht_sign(pk_fors, idx_tree, idx_leaf)


def verify_internal(p: Params, m: bytes, sig: bytes, pk: bytes) -> bool:
    n = p.n
    if len(sig) != p.sig_bytes or len(pk) != p.pk_bytes:
        return False
    pk_seed, pk_root = pk[:n], pk[n:]
    ctx = _Ctx(p, pk_seed)
    r = sig[:n]
    fors_len = p.k * (1 + p.a) * n
    sig_fors, sig_ht = sig[n:n + fors_len], sig[n + fors_len:]
    md, idx_tree, idx_leaf = _split_digest(p, _h_msg(p, r, pk_seed, pk_root, m))
    adrs = _Adrs()
    adrs.tree(idx_tree)
    adrs.type_clear(FORS_TREE)
    adrs.keypair(idx_leaf)
    pk_fors = ctx.fors_pk_from_sig(sig_fors, md, adrs)
    return ctx.ht_verify(pk_fors, sig_ht, idx_tree, idx_leaf, pk_root)


def _wrap(m: bytes, context: bytes) -> bytes:
    if len(context) > 255:
        raise ValueError("context is longer than 255 bytes")
    return b"\x00" + bytes([len(context)]) + context + m


def keygen(p: Params) -> tuple[bytes, bytes]:
    return keygen_internal(p, os.urandom(p.n), os.urandom(p.n), os.urandom(p.n))


def sign(p: Params, m: bytes, sk: bytes, context: bytes = b"", deterministic: bool = False) -> bytes:
    return sign_internal(p, _wrap(m, context), sk, None if deterministic else os.urandom(p.n))


def verify(p: Params, m: bytes, sig: bytes, pk: bytes, context: bytes = b"") -> bool:
    if len(context) > 255:
        return False
    return verify_internal(p, _wrap(m, context), sig, pk)
