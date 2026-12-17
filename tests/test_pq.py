import json
from pathlib import Path

import pytest

from memvo.cli import main
from memvo.pq import box, slhdsa
from memvo.pq import seal as sealing

VECTORS = json.loads((Path(__file__).parent / "fixtures" / "slhdsa_acvp.json").read_text())
H = bytes.fromhex


# SLH-DSA against NIST ACVP vectors ------------------------------------------


@pytest.mark.parametrize("t", VECTORS["keyGen"], ids=lambda t: t["set"])
def test_slhdsa_keygen_vectors(t):
    p = slhdsa.PARAMS[t["set"]]
    sk, pk = slhdsa.keygen_internal(p, H(t["skSeed"]), H(t["skPrf"]), H(t["pkSeed"]))
    assert (sk, pk) == (H(t["sk"]), H(t["pk"]))


@pytest.mark.parametrize("t", VECTORS["sigVer"], ids=lambda t: f"{t['set']}-{t['interface']}-{t['tcId']}")
def test_slhdsa_verify_vectors(t):
    p = slhdsa.PARAMS[t["set"]]
    m, sig, pk = H(t["message"]), H(t["signature"]), H(t["pk"])
    if t["interface"] == "internal":
        got = slhdsa.verify_internal(p, m, sig, pk)
    else:
        got = slhdsa.verify(p, m, sig, pk, H(t["context"]))
    assert got is t["testPassed"], t.get("reason")


@pytest.mark.parametrize("t", VECTORS["sigGen"], ids=lambda t: f"{t['set']}-{t['interface']}-{t['tcId']}")
def test_slhdsa_sign_vectors(t):
    p = slhdsa.PARAMS[t["set"]]
    m = H(t["message"])
    if t["interface"] == "external":
        ctx = H(t["context"])
        m = b"\x00" + bytes([len(ctx)]) + ctx + m
    rnd = None if t["deterministic"] else H(t["additionalRandomness"])
    assert slhdsa.sign_internal(p, m, H(t["sk"]), rnd) == H(t["signature"])


def test_slhdsa_round_trip_and_limits():
    p = slhdsa.PARAMS["SLH-DSA-SHAKE-128f"]
    sk, pk = slhdsa.keygen(p)
    sig = slhdsa.sign(p, b"hello", sk, b"ctx")
    assert len(sig) == p.sig_bytes == 17088
    assert slhdsa.verify(p, b"hello", sig, pk, b"ctx")
    assert not slhdsa.verify(p, b"hello", sig, pk, b"other")
    assert not slhdsa.verify(p, b"hello", sig, pk, b"x" * 256)
    assert slhdsa.sign(p, b"a", sk, deterministic=True) == slhdsa.sign(p, b"a", sk, deterministic=True)
    with pytest.raises(ValueError):
        slhdsa.sign(p, b"a", sk, b"x" * 256)
    with pytest.raises(ValueError):
        slhdsa.sign_internal(p, b"a", sk[:-1], None)
    assert slhdsa.PARAMS["SLH-DSA-SHAKE-128s"].sig_bytes == 7856


def test_slhdsa_sha2_round_trip_and_set_separation():
    p = slhdsa.PARAMS["SLH-DSA-SHA2-128s"]
    sk, pk = slhdsa.keygen(p)
    sig = slhdsa.sign(p, b"hello", sk, b"ctx")
    assert len(sig) == p.sig_bytes == 7856
    assert slhdsa.verify(p, b"hello", sig, pk, b"ctx")
    assert not slhdsa.verify(p, b"hullo", sig, pk, b"ctx")
    # same sizes, different hash: a signature from one set must not pass as the other
    assert not slhdsa.verify(slhdsa.PARAMS["SLH-DSA-SHAKE-128s"], b"hello", sig, pk, b"ctx")


# Merkle tree ----------------------------------------------------------------


def test_merkle_paths_every_size():
    for n in range(1, 18):
        leaves = [sealing.leaf_hash([i]) for i in range(n)]
        root = sealing.merkle_root(leaves)
        for m in range(n):
            path = sealing.merkle_path(m, leaves)
            assert sealing.root_from_path(m, n, leaves[m], path) == root
            if path:
                assert sealing.root_from_path(m, n, leaves[m], path[:-1]) != root
            assert sealing.root_from_path(m, n, leaves[(m + 1) % n], path) != root or n == 1
    assert sealing.root_from_path(0, 0, b"x", []) is None
    assert sealing.root_from_path(0, 1, b"x", [b"y"]) is None
    assert sealing.merkle_root([]) == sealing.hashlib.sha256(b"").digest()


# CLI: keys, seal, verify, prove, lock, backup -------------------------------


@pytest.fixture
def pq(tmp_path, monkeypatch, capsys, files):
    monkeypatch.setattr(box, "SCRYPT_N", 2**10)
    monkeypatch.setenv("MEMVO_PASSPHRASE", "correct horse")
    home = tmp_path / "home"
    monkeypatch.setenv("MEMVO_HOME", str(home))

    def run(*argv):
        code = main(list(argv))
        out = capsys.readouterr()
        return code, out.out, out.err

    run("init")
    run("import", str(files / "checking.csv"), "--account", "checking")
    run.home = home
    run.files = files
    return run


def test_keys_seal_verify_prove(pq, tmp_path):
    code, out, _ = pq("keys", "new")
    assert code == 0 and "SLH-DSA-SHAKE-128s" in out and "ML-KEM-768+X25519" in out
    assert pq("keys", "new")[0] == 1  # refuses to overwrite
    assert pq("keys", "show")[0] == 0
    pub = pq.home / "keys" / "memvo.pub"
    key_file = pq.home / "keys" / "memvo.key"
    assert "correct horse" not in key_file.read_text()

    code, out, _ = pq("seal", "--json")
    assert code == 0
    sealed = json.loads(out)
    assert sealed["entries"] == 6 and sealed["key"].startswith("mk_")
    seal_path = Path(sealed["path"])

    code, out, _ = pq("verify", str(seal_path), "--pub", str(pub), "--against-vault")
    assert code == 0 and "vault matches the seal" in out

    rent = json.loads(pq("search", "rent", "--json")[1])[0]["id"]
    proof = tmp_path / "rent.proof.json"
    assert pq("prove", rent, "-o", str(proof))[0] == 0
    code, out, _ = pq("verify", str(proof), "--pub", str(pub))
    assert code == 0 and "RENT OCTOBER" in out
    doc = json.loads(proof.read_text())
    # 6 leaves: the first four sit three levels deep, the last two two levels
    assert len(doc["path"]) == (3 if doc["index"] < 4 else 2)
    assert "STREAMLY" not in proof.read_text()

    # altered amount, altered raw text, foreign key
    for change in (
        lambda d: d["entry"].__setitem__("amount", -1),
        lambda d: d["entry"].__setitem__("raw", d["entry"]["raw"] + " "),
        lambda d: d.__setitem__("path", d["path"][:-1]),
        lambda d: d["seal"]["signed"].__setitem__("entries", 7),
    ):
        bad = json.loads(proof.read_text())
        change(bad)
        p = tmp_path / "bad.json"
        p.write_text(json.dumps(bad))
        assert pq("verify", str(p))[0] == 2
    bad = json.loads(proof.read_text())
    del bad["index"]
    (tmp_path / "bad.json").write_text(json.dumps(bad))
    assert "malformed" in pq("verify", str(tmp_path / "bad.json"))[1]

    other = tmp_path / "other"
    assert pq("keys", "new", "--keys", str(other))[0] == 0
    code, out, _ = pq("verify", str(seal_path), "--pub", str(other / "memvo.pub"))
    assert code == 2 and "different key" in out

    # the vault changes after sealing
    pq("import", str(pq.files / "savings-eu.csv"), "--account", "savings")
    code, out, _ = pq("verify", str(seal_path), "--against-vault")
    assert code == 2 and "vault differs" in out
    code, _, err = pq("prove", rent)
    assert code == 1 and "changed since this seal" in err
    assert pq("seal")[0] == 0
    code, _, err = pq("prove", "e_nope")
    assert code == 1 and "no entry" in err


def test_verify_rejects_bad_seals(pq, tmp_path):
    pq("keys", "new")
    seal_path = Path(json.loads(pq("seal", "--json")[1])["path"])
    doc = json.loads(seal_path.read_text())
    cases = {
        "alg": dict(doc, alg="RSA"),
        "sig": dict(doc, sig="00" + doc["sig"][2:]),
        "hex": dict(doc, sig="zz"),
        "signed": dict(doc, signed=dict(doc["signed"], entries=99)),
    }
    for name, bad in cases.items():
        p = tmp_path / f"{name}.json"
        p.write_text(json.dumps(bad))
        assert pq("verify", str(p))[0] == 2, name
    (tmp_path / "junk.json").write_text("not json")
    assert pq("verify", str(tmp_path / "junk.json"))[0] == 1


def test_prove_needs_a_seal(pq):
    pq("keys", "new")
    code, _, err = pq("prove", "e_x")
    assert code == 1 and "no seal yet" in err


def test_lock_unlock_backup_restore(pq, tmp_path, monkeypatch):
    assert pq("lock")[0] == 1  # no key yet
    pq("keys", "new")
    vault = pq.home / "vault.db"

    backup = tmp_path / "b.mvx"
    code, out, _ = pq("backup", str(backup))
    assert code == 0 and backup.read_bytes().startswith(box.BOX_MAGIC)
    assert b"RENT OCTOBER" not in backup.read_bytes()
    assert pq("backup", str(backup))[0] == 1  # exists

    code, out, _ = pq("lock")
    assert code == 0 and not vault.exists()
    code, _, err = pq("search", "rent")
    assert code == 1 and "locked" in err
    assert pq("lock")[0] == 1

    monkeypatch.setenv("MEMVO_PASSPHRASE", "wrong")
    code, _, err = pq("unlock")
    assert code == 1 and "wrong passphrase" in err
    monkeypatch.setenv("MEMVO_PASSPHRASE", "correct horse")
    assert pq("unlock")[0] == 0
    assert "RENT" in pq("search", "rent")[1]
    assert pq("unlock")[0] == 1  # nothing locked

    code, _, err = pq("restore", str(backup))
    assert code == 1 and "already exists" in err
    pq("import", str(pq.files / "savings-eu.csv"), "--account", "savings")
    code, out, _ = pq("restore", str(backup), "--force", "--json")
    assert code == 0 and json.loads(out)["entries"] == 6

    # a backup cannot be unlocked as a vault, and a tampered file is refused
    (pq.home / "vault.db.mvx").write_bytes(backup.read_bytes())
    vault.rename(tmp_path / "moved.db")
    code, _, err = pq("unlock")
    assert code == 1 and "use `memvo restore`" in err
    blob = bytearray(backup.read_bytes())
    blob[-1] ^= 1
    (tmp_path / "t.mvx").write_bytes(bytes(blob))
    code, _, err = pq("restore", str(tmp_path / "t.mvx"), "--force")
    assert code == 1 and "altered" in err


def test_backup_to_someone_else(pq, tmp_path, monkeypatch):
    pq("keys", "new")
    other = tmp_path / "accountant"
    monkeypatch.setenv("MEMVO_PASSPHRASE", "their pass")
    pq("keys", "new", "--keys", str(other))
    monkeypatch.setenv("MEMVO_PASSPHRASE", "correct horse")
    out_file = tmp_path / "for-accountant.mvx"
    assert pq("backup", str(out_file), "--to", str(other / "memvo.pub"))[0] == 0
    code, _, err = pq("restore", str(out_file), "--force")
    assert code == 1 and "encrypted to key" in err
    monkeypatch.setenv("MEMVO_PASSPHRASE", "their pass")
    monkeypatch.setenv("MEMVO_HOME", str(tmp_path / "accountant-home"))
    code, out, _ = pq("restore", str(out_file), "--keys", str(other))
    assert code == 0 and "6 entries" in out


def test_key_file_checks(pq, tmp_path):
    pq("keys", "new")
    pub = pq.home / "keys" / "memvo.pub"
    doc = json.loads(pub.read_text())
    for bad, msg in (
        (dict(doc, id="mk_0"), "does not match"),
        (dict(doc, format="x"), "not a memvo public key"),
        ({"format": box.PUB_FORMAT}, "malformed"),
    ):
        p = tmp_path / "p.pub"
        p.write_text(json.dumps(bad))
        code, _, err = pq("backup", str(tmp_path / "x.mvx"), "--to", str(p), "--force")
        assert code == 1 and msg in err
    with pytest.raises(box.BoxError):
        box.read_header(b"nope")
    with pytest.raises(box.BoxError):
        box.read_header(box.BOX_MAGIC + b"{")
    with pytest.raises(box.BoxError):
        box.read_header(box.BOX_MAGIC + b"{bad\n")
    with pytest.raises(box.BoxError):
        box.generate(tmp_path / "k", "")
    other = tmp_path / "o"
    box.generate(other, "x")
    (pq.home / "keys" / "memvo.pub").write_text((other / "memvo.pub").read_text())
    code, _, err = pq("seal")
    assert code == 1 and "does not belong" in err
    code, _, err = pq("seal", "--keys", str(tmp_path / "none"))
    assert code == 1 and "memvo keys new" in err


def test_without_cryptography_verify_still_works(pq, monkeypatch):
    pq("keys", "new")
    seal_path = Path(json.loads(pq("seal", "--json")[1])["path"])

    def missing():
        raise box.CryptoUnavailable("this needs the optional crypto package: pip install 'memvo[pq]'")

    monkeypatch.setattr(box, "_lib", missing)
    assert not box.available()
    assert pq("verify", str(seal_path), "--against-vault")[0] == 0
    code, _, err = pq("lock")
    assert code == 1 and "memvo[pq]" in err


def test_passphrase_prompt(monkeypatch, tmp_path):
    from memvo import cli_pq

    monkeypatch.delenv("MEMVO_PASSPHRASE", raising=False)
    answers = iter(["a", "b", "same", "same"])
    monkeypatch.setattr(cli_pq.getpass, "getpass", lambda prompt: next(answers))
    with pytest.raises(box.BoxError):
        cli_pq._passphrase(confirm=True)
    assert cli_pq._passphrase(confirm=True) == "same"
    assert box.available()
