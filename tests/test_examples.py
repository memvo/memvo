"""The scripts in examples/, on real signatures made by other software.

signatures/ holds the public .minisig2 file of Minisign's 2.0.1 source release
and a public Aptos testnet transfer (fields that are not signed are left out).
"""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
KEY = "U0ydTozIP3s57PgrY/1q9ZDA1h28+6Yg2Omth5KCXI18cSA/YcLZe3ks"
# SHA-256 of minisign-2.0.1.tar.gz, so the archive itself need not be here
RELEASE = bytes.fromhex("31feace446573e600b9306149728decccdcbc7557c768327e2796323a8661b9e")


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "examples" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_minisign_release_signature(files):
    ms = _load("verify_minisign2")
    text = (files / "signatures" / "minisign-2.0.1.tar.gz.minisig2").read_text(encoding="utf-8")
    ok, comment = ms.check(KEY, RELEASE, text)
    assert ok and "file:minisign-2.0.1.tar.gz" in comment
    changed = bytes([RELEASE[0] ^ 1]) + RELEASE[1:]
    assert not ms.check(KEY, changed, text)[0]
    assert not ms.check(KEY, RELEASE, text.replace("1796762708", "1796762709"))[0]
    with pytest.raises(ValueError, match="not a .minisig2"):
        ms.check(KEY, RELEASE, "")
    with pytest.raises(ValueError, match="not a Minisign 2 public key"):
        ms.check("AAAA", RELEASE, text)


def test_an_aptos_transfer(files, capsys):
    ap = _load("verify_aptos")
    path = files / "signatures" / "aptos-testnet-863486580.json"
    tx = json.loads(path.read_text(encoding="utf-8"))
    assert ap.check(tx, 2)
    assert not ap.check(tx, 1)  # the same bytes on another chain
    for field, value in (("sequence_number", "2"), ("sender", "0x1"), ("gas_unit_price", "101")):
        assert not ap.check({**tx, field: value}, 2), field
    more = {**tx, "payload": {**tx["payload"], "arguments": [tx["payload"]["arguments"][0], "2"]}}
    assert not ap.check(more, 2)
    with pytest.raises(ValueError, match="only plain"):
        ap.check({**tx, "payload": {"function": "0x1::coin::transfer", "arguments": []}}, 2)
    assert ap.main(["2", str(path)]) == 0 and "signed this transfer" in capsys.readouterr().out
    assert ap.main(["1", str(path)]) == 2
    assert ap.main(["2", "missing.json"]) == 1
