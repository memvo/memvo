"""Keys and encryption for vaults and backups.

Needs the optional `cryptography` package (`pip install 'memvo[pq]'`), which
provides ML-KEM-768 (FIPS 203), X25519 and AES-256-GCM through OpenSSL.

A file is encrypted with a fresh AES-256-GCM key. That key comes from a
hybrid key exchange: ML-KEM-768 and X25519 are both run, and their shared
secrets are hashed together with SHA3-256, so the file stays closed unless
both are broken. The secret key file is itself encrypted with a key derived
from a passphrase by scrypt.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
from dataclasses import dataclass
from pathlib import Path

from . import slhdsa
from .seal import ALG as SIGN_ALG
from .seal import PARAMS as SIGN_PARAMS
from .seal import canonical

PUB_FORMAT = "memvo-pubkey/1"
KEY_FORMAT = "memvo-seckey/1"
BOX_MAGIC = b"memvo-pq/1\n"
KEM_ALG = "ML-KEM-768+X25519"
_LABEL = b"memvo-pq/1 kem"

# scrypt cost; tests lower it. 2**17 * 8 * 128 bytes = 128 MiB of memory.
SCRYPT_N = 2**17


class CryptoUnavailable(RuntimeError):
    pass


class BoxError(ValueError):
    pass


def _lib():
    try:
        from cryptography.hazmat.primitives.asymmetric import mlkem, x25519
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as exc:  # pragma: no cover - exercised by monkeypatching in tests
        raise CryptoUnavailable(
            "this needs the optional crypto package: pip install 'memvo[pq]'"
        ) from exc
    return mlkem, x25519, AESGCM


def available() -> bool:
    try:
        _lib()
    except CryptoUnavailable:
        return False
    return True


@dataclass
class PublicKey:
    sign_pk: bytes
    mlkem_pk: bytes
    x25519_pk: bytes

    @property
    def body(self) -> dict:
        return {
            "sign": {"alg": SIGN_ALG, "pk": self.sign_pk.hex()},
            "kem": {"alg": KEM_ALG, "mlkem768": self.mlkem_pk.hex(), "x25519": self.x25519_pk.hex()},
        }

    @property
    def id(self) -> str:
        return "mk_" + hashlib.sha256(canonical(self.body)).hexdigest()[:16]

    def to_json(self) -> dict:
        return {"format": PUB_FORMAT, "id": self.id, **self.body}

    @classmethod
    def from_json(cls, doc: dict) -> "PublicKey":
        try:
            if doc["format"] != PUB_FORMAT or doc["sign"]["alg"] != SIGN_ALG or doc["kem"]["alg"] != KEM_ALG:
                raise BoxError("not a memvo public key, or one from a newer version")
            k = cls(bytes.fromhex(doc["sign"]["pk"]), bytes.fromhex(doc["kem"]["mlkem768"]),
                    bytes.fromhex(doc["kem"]["x25519"]))
        except (KeyError, TypeError, ValueError) as exc:
            if isinstance(exc, BoxError):
                raise
            raise BoxError("public key file is malformed") from exc
        if doc.get("id") != k.id:
            raise BoxError("public key id does not match its contents")
        return k

    @classmethod
    def load(cls, path: Path) -> "PublicKey":
        return cls.from_json(json.loads(Path(path).read_text()))


@dataclass
class SecretKey:
    public: PublicKey
    sign_sk: bytes
    mlkem_seed: bytes
    x25519_sk: bytes


def keys_dir(vault_path: Path) -> Path:
    return Path(vault_path).parent / "keys"


def _kdf(passphrase: str, salt: bytes, n: int) -> bytes:
    return hashlib.scrypt(passphrase.encode(), salt=salt, n=n, r=8, p=1, maxmem=256 * 1024 * 1024, dklen=32)


def _write_private(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, stat.S_IRUSR | stat.S_IWUSR)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def generate(directory: Path, passphrase: str, *, force: bool = False) -> PublicKey:
    mlkem, x25519, AESGCM = _lib()
    if not passphrase:
        raise BoxError("a passphrase is required to protect the secret key")
    directory = Path(directory)
    pub_path, key_path = directory / "memvo.pub", directory / "memvo.key"
    if key_path.exists() and not force:
        raise BoxError(f"a key already exists at {key_path}; pass --force to replace it (old backups will not open)")
    directory.mkdir(parents=True, exist_ok=True)

    sign_sk, sign_pk = slhdsa.keygen(SIGN_PARAMS)
    seed = os.urandom(64)
    kem = mlkem.MLKEM768PrivateKey.from_seed_bytes(seed)
    xk = x25519.X25519PrivateKey.generate()
    pub = PublicKey(sign_pk, kem.public_key().public_bytes_raw(), xk.public_key().public_bytes_raw())

    secret = canonical({"sign_sk": sign_sk.hex(), "mlkem_seed": seed.hex(), "x25519_sk": xk.private_bytes_raw().hex()})
    salt, nonce = os.urandom(16), os.urandom(12)
    ct = AESGCM(_kdf(passphrase, salt, SCRYPT_N)).encrypt(nonce, secret, pub.id.encode())
    doc = {
        "format": KEY_FORMAT, "id": pub.id,
        "kdf": {"alg": "scrypt", "n": SCRYPT_N, "r": 8, "p": 1, "salt": salt.hex()},
        "aead": "AES-256-GCM", "nonce": nonce.hex(), "ct": ct.hex(),
    }
    _write_private(key_path, json.dumps(doc, indent=2).encode())
    pub_path.write_text(json.dumps(pub.to_json(), indent=2) + "\n")
    return pub


def load_secret(directory: Path, passphrase: str) -> SecretKey:
    mlkem, x25519, AESGCM = _lib()
    directory = Path(directory)
    key_path = directory / "memvo.key"
    if not key_path.exists():
        raise BoxError(f"no key at {key_path}; run `memvo keys new` first")
    pub = PublicKey.load(directory / "memvo.pub")
    doc = json.loads(key_path.read_text())
    if doc.get("format") != KEY_FORMAT or doc.get("id") != pub.id:
        raise BoxError("memvo.key does not belong to memvo.pub")
    kdf = doc["kdf"]
    key = _kdf(passphrase, bytes.fromhex(kdf["salt"]), int(kdf["n"]))
    try:
        secret = json.loads(AESGCM(key).decrypt(bytes.fromhex(doc["nonce"]), bytes.fromhex(doc["ct"]), pub.id.encode()))
    except Exception as exc:
        raise BoxError("wrong passphrase, or the key file was altered") from exc
    return SecretKey(pub, bytes.fromhex(secret["sign_sk"]), bytes.fromhex(secret["mlkem_seed"]),
                     bytes.fromhex(secret["x25519_sk"]))


def _combine(ss_m: bytes, ss_x: bytes, ct_m: bytes, ct_x: bytes, pk_x: bytes) -> bytes:
    return hashlib.sha3_256(_LABEL + ss_m + ss_x + ct_m + ct_x + pk_x).digest()


def seal_bytes(data: bytes, to: PublicKey, kind: str) -> bytes:
    mlkem, x25519, AESGCM = _lib()
    ss_m, ct_m = mlkem.MLKEM768PublicKey.from_public_bytes(to.mlkem_pk).encapsulate()
    eph = x25519.X25519PrivateKey.generate()
    ct_x = eph.public_key().public_bytes_raw()
    ss_x = eph.exchange(x25519.X25519PublicKey.from_public_bytes(to.x25519_pk))
    nonce = os.urandom(12)
    header = canonical({
        "kind": kind, "kem": KEM_ALG, "aead": "AES-256-GCM", "to": to.id,
        "mlkem_ct": ct_m.hex(), "x25519_epk": ct_x.hex(), "nonce": nonce.hex(),
    })
    key = _combine(ss_m, ss_x, ct_m, ct_x, to.x25519_pk)
    return BOX_MAGIC + header + b"\n" + AESGCM(key).encrypt(nonce, data, BOX_MAGIC + header)


def read_header(blob: bytes) -> dict:
    if not blob.startswith(BOX_MAGIC):
        raise BoxError("not a memvo encrypted file")
    end = blob.find(b"\n", len(BOX_MAGIC))
    if end < 0:
        raise BoxError("encrypted file is truncated")
    try:
        return json.loads(blob[len(BOX_MAGIC):end])
    except ValueError as exc:
        raise BoxError("encrypted file header is malformed") from exc


def open_bytes(blob: bytes, sk: SecretKey) -> tuple[dict, bytes]:
    mlkem, x25519, AESGCM = _lib()
    head = read_header(blob)
    end = blob.find(b"\n", len(BOX_MAGIC))
    if head.get("to") != sk.public.id:
        raise BoxError(f"this file was encrypted to key {head.get('to')}, not {sk.public.id}")
    try:
        ct_m, ct_x = bytes.fromhex(head["mlkem_ct"]), bytes.fromhex(head["x25519_epk"])
        ss_m = mlkem.MLKEM768PrivateKey.from_seed_bytes(sk.mlkem_seed).decapsulate(ct_m)
        ss_x = x25519.X25519PrivateKey.from_private_bytes(sk.x25519_sk).exchange(
            x25519.X25519PublicKey.from_public_bytes(ct_x))
        key = _combine(ss_m, ss_x, ct_m, ct_x, sk.public.x25519_pk)
        data = AESGCM(key).decrypt(bytes.fromhex(head["nonce"]), blob[end + 1:], blob[:end])
    except Exception as exc:
        raise BoxError("the file was altered or is damaged; it cannot be decrypted") from exc
    return head, data
