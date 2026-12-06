"""Commands for seals, proofs, keys and encryption (`memvo keys`, `seal`, ...)."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sqlite3
import tempfile
from pathlib import Path

from . import __version__
from .pq import box
from .pq import seal as sealing
from .vault import Vault, VaultError, default_vault_path


def _vault_path(args) -> Path:
    return Path(args.vault or default_vault_path())


def _keys(args) -> Path:
    return Path(args.keys) if getattr(args, "keys", None) else box.keys_dir(_vault_path(args))


def _passphrase(confirm: bool = False) -> str:
    env = os.environ.get("MEMVO_PASSPHRASE")
    if env is not None:
        return env
    first = getpass.getpass("Passphrase for the memvo key: ")
    if confirm and getpass.getpass("Same passphrase again: ") != first:
        raise box.BoxError("the two passphrases differ")
    return first


def _emit(args, payload, text: str) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False) if args.json else text)


def _write_new(path: Path, data: bytes, *, force: bool = False) -> None:
    """Write to a temp file in the same folder, then move it in place."""
    if path.exists() and not force:
        raise box.BoxError(f"{path} already exists; pass --force to overwrite it")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".memvo-")
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def _snapshot(vault: Path) -> bytes:
    """A consistent copy of the vault, taken with SQLite's backup API."""
    with Vault(vault) as v:
        fd, tmp = tempfile.mkstemp(dir=vault.parent, prefix=".memvo-snap-")
        os.close(fd)
        try:
            dst = sqlite3.connect(tmp)
            v.db.backup(dst)
            dst.close()
            return Path(tmp).read_bytes()
        finally:
            os.unlink(tmp)


def cmd_keys(args) -> int:
    d = _keys(args)
    if args.action == "new":
        pub = box.generate(d, _passphrase(confirm=True), force=args.force)
        _emit(args, pub.to_json(), "\n".join([
            f"key {pub.id}",
            f"  public  {d / 'memvo.pub'}  (share this; others use it to check your seals)",
            f"  secret  {d / 'memvo.key'}  (encrypted with your passphrase; keep a copy offline)",
            f"  sign    {sealing.ALG}",
            f"  encrypt {box.KEM_ALG}, AES-256-GCM",
            "Without the passphrase, locked vaults and backups cannot be opened. There is no reset.",
        ]))
        return 0
    pub = box.PublicKey.load(d / "memvo.pub")
    _emit(args, pub.to_json(), f"key {pub.id}\n  public  {d / 'memvo.pub'}\n  sign    {sealing.ALG}\n  encrypt {box.KEM_ALG}")
    return 0


def _seals_dir(args) -> Path:
    return _vault_path(args).parent / "seals"


def cmd_seal(args) -> int:
    sk = box.load_secret(_keys(args), _passphrase())
    with Vault(_vault_path(args)) as v:
        doc = sealing.make_seal(v.db, sk.sign_sk, sk.public.sign_pk, sk.public.id, __version__)
    s = doc["signed"]
    out = Path(args.out) if args.out else _seals_dir(args) / f"seal-{s['sealed_at'].replace(':', '')}.json"
    _write_new(out, (json.dumps(doc, indent=2) + "\n").encode(), force=True)
    _emit(args, {"path": str(out), **s}, "\n".join([
        f"sealed {s['entries']} entries from {s['sources']} sources",
        f"  root  {s['vault_root']}",
        f"  key   {s['key']} ({sealing.ALG})",
        f"  file  {out}",
    ]))
    return 0


def _latest_seal(args) -> Path:
    found = sorted(_seals_dir(args).glob("seal-*.json"))
    if not found:
        raise box.BoxError("no seal yet; run `memvo seal` first")
    return found[-1]


def cmd_prove(args) -> int:
    path = Path(args.seal) if args.seal else _latest_seal(args)
    doc = json.loads(path.read_text())
    with Vault(_vault_path(args)) as v:
        proof = sealing.make_proof(v.db, args.entry, doc)
    out = Path(args.out) if args.out else Path(f"{args.entry}.proof.json")
    _write_new(out, (json.dumps(proof, indent=2, ensure_ascii=False) + "\n").encode(), force=True)
    _emit(args, {"path": str(out), "entry": proof["entry"]["id"], "seal": str(path)},
          f"proof for {args.entry} written to {out}\nIt shows this one entry and the vault size, nothing else.")
    return 0


def cmd_verify(args) -> int:
    doc = json.loads(Path(args.file).read_text())
    expect = box.PublicKey.load(Path(args.pub)).sign_pk if args.pub else None
    db = None
    if args.against_vault:
        v = Vault(_vault_path(args))
        db = v.db
    try:
        c = sealing.check_file(doc, expect, db)
    finally:
        if db is not None:
            v.close()
    s = c.signed
    lines = [f"{'OK' if c.ok else 'FAILED'}: {c.kind}, {sealing.ALG} signature {'valid' if c.signature else 'INVALID'}"]
    if s:
        lines.append(f"  sealed {s.get('sealed_at')}  {s.get('entries')} entries  root {str(s.get('vault_root'))[:16]}…")
    if c.entry:
        lines.append(f"  entry  {c.entry['id']}  {c.entry['day']}  {c.entry['account']}  {c.entry['raw']}")
    lines += [f"  {p}" for p in c.problems] + [f"  note: {n}" for n in c.notes]
    _emit(args, c.as_dict(), "\n".join(lines))
    return 0 if c.ok else 2


def _locked(vault: Path) -> Path:
    return vault.with_name(vault.name + ".mvx")


def cmd_lock(args) -> int:
    vault = _vault_path(args)
    if not vault.exists():
        raise VaultError(f"no vault at {vault}")
    for side in ("-journal", "-wal"):
        if vault.with_name(vault.name + side).exists():
            raise box.BoxError(f"{vault.name}{side} exists; close other memvo processes first")
    pub = box.PublicKey.load(_keys(args) / "memvo.pub")
    blob = box.seal_bytes(_snapshot(vault), pub, "vault")
    _write_new(_locked(vault), blob, force=True)
    vault.unlink()
    _emit(args, {"locked": str(_locked(vault)), "key": pub.id}, "\n".join([
        f"vault encrypted to {_locked(vault)} (key {pub.id}) and the plain file removed",
        "Removing a file does not wipe it from disk; use full-disk encryption as well.",
        "Run `memvo unlock` to open it again.",
    ]))
    return 0


def cmd_unlock(args) -> int:
    vault = _vault_path(args)
    locked = _locked(vault)
    if not locked.exists():
        raise VaultError(f"no locked vault at {locked}")
    if vault.exists():
        raise box.BoxError(f"{vault} already exists; move it away before unlocking")
    sk = box.load_secret(_keys(args), _passphrase())
    head, data = box.open_bytes(locked.read_bytes(), sk)
    if head.get("kind") != "vault":
        raise box.BoxError("this is a backup, not a locked vault; use `memvo restore`")
    _write_new(vault, data)
    os.chmod(vault, 0o600)
    locked.unlink()
    _emit(args, {"vault": str(vault)}, f"vault unlocked at {vault}")
    return 0


def cmd_backup(args) -> int:
    vault = _vault_path(args)
    pub = box.PublicKey.load(Path(args.to) if args.to else _keys(args) / "memvo.pub")
    blob = box.seal_bytes(_snapshot(vault), pub, "backup")
    out = Path(args.out)
    _write_new(out, blob, force=args.force)
    _emit(args, {"path": str(out), "to": pub.id, "bytes": len(blob)},
          f"encrypted backup written to {out} ({len(blob):,} bytes), readable only with key {pub.id}")
    return 0


def cmd_restore(args) -> int:
    vault = _vault_path(args)
    if vault.exists() and not args.force:
        raise box.BoxError(f"{vault} already exists; pass --force to replace it")
    sk = box.load_secret(_keys(args), _passphrase())
    head, data = box.open_bytes(Path(args.file).read_bytes(), sk)
    _write_new(vault, data, force=True)
    os.chmod(vault, 0o600)
    with Vault(vault) as v:
        stats = v.stats()
    _emit(args, {"vault": str(vault), "kind": head.get("kind"), **stats},
          f"restored {stats.get('entries')} entries into {vault}")
    return 0


def add_parsers(sub, common) -> None:
    keyed = argparse.ArgumentParser(add_help=False)
    keyed.add_argument("--keys", help="key folder (default: keys/ next to the vault)")

    s = sub.add_parser("keys", parents=[common, keyed], help="create or show your post-quantum key pair")
    s.add_argument("action", choices=["new", "show"])
    s.add_argument("--force", action="store_true", help="replace an existing key")
    s.set_defaults(fn=cmd_keys)

    s = sub.add_parser("seal", parents=[common, keyed], help="sign the vault's current state (SLH-DSA)")
    s.add_argument("-o", "--out", help="where to write the seal (default: seals/ next to the vault)")
    s.set_defaults(fn=cmd_seal)

    s = sub.add_parser("verify", parents=[common], help="check a seal or proof; needs no key and no extras")
    s.add_argument("file")
    s.add_argument("--pub", help="the signer's memvo.pub, to check who signed it")
    s.add_argument("--against-vault", action="store_true", help="also check that the vault still matches the seal")
    s.set_defaults(fn=cmd_verify)

    s = sub.add_parser("prove", parents=[common], help="export one entry with its proof against a seal")
    s.add_argument("entry")
    s.add_argument("--seal", help="seal file (default: the newest one)")
    s.add_argument("-o", "--out", help="proof file (default: ENTRY.proof.json)")
    s.set_defaults(fn=cmd_prove)

    sub.add_parser("lock", parents=[common, keyed], help="encrypt the vault (ML-KEM-768 + X25519, AES-256-GCM)").set_defaults(fn=cmd_lock)
    sub.add_parser("unlock", parents=[common, keyed], help="decrypt a locked vault").set_defaults(fn=cmd_unlock)

    s = sub.add_parser("backup", parents=[common, keyed], help="write an encrypted copy of the vault")
    s.add_argument("out")
    s.add_argument("--to", help="encrypt to someone else's memvo.pub instead of your own")
    s.add_argument("--force", action="store_true")
    s.set_defaults(fn=cmd_backup)

    s = sub.add_parser("restore", parents=[common, keyed], help="decrypt a backup into the vault path")
    s.add_argument("file")
    s.add_argument("--force", action="store_true", help="replace an existing vault")
    s.set_defaults(fn=cmd_restore)

