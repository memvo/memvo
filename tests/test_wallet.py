"""Block explorer exports. Every address, hash and amount in the fixtures is made up."""

import json
from decimal import Decimal
from pathlib import Path

import pytest

from memvo.audit import audit
from memvo.cli import main
from memvo.importers.wallet_rows import read_wallet
from memvo.mcp import Server
from memvo.money import EXACT, fmt, parse_amount, total, units
from memvo.pq.seal import check_proof, vault_rows
from memvo.reconcile import reconcile
from memvo.vault import Vault, VaultError

ME, SHOP, FRIEND = "0x" + "a1" * 20, "0x" + "b2" * 20, "0x" + "c3" * 20
USDX, LOOKALIKE, NFT = "0x" + "11" * 20, "0x" + "22" * 20, "0x" + "33" * 20
# 1.5 in, then 0.250000000000000001 and 0.12 out, less four fees
NET = "1.129999706584073464"


def _swap(path, old: str, new: str, count: int = -1) -> str:
    text = path.read_bytes().decode()
    assert old in text
    return text.replace(old, new, count)


def test_coin_amounts_are_exact_to_the_last_digit(vault, files):
    r = vault.import_file(files / "wallet-transactions.csv", "eth", currency="ETH")
    assert (r.format, r.added, r.skipped) == ("wallet", 5, [])
    assert any("1 row moved nothing" in n for n in r.notes)
    assert any("internal transactions" in n for n in r.notes)
    acct = vault.accounts()[0]
    assert (acct["kind"], acct["net"]) == ("wallet", NET)
    by_day = {e.day: e for e in vault.entries("eth")}
    assert by_day["2026-10-03"].amount_text == "1.50" and by_day["2026-10-03"].currency == "ETH"
    sent = by_day["2026-10-28"]
    assert sent.amount_text == "-0.250000021000000001"
    assert sent.description == "transfer, value 0.250000000000000001, fee 0.000000021"
    assert audit(vault).ok


def test_failed_and_creating_transactions_cost_the_fee_only(vault, files):
    vault.import_file(files / "wallet-transactions.csv", "eth")
    by_day = {e.day: e for e in vault.entries("eth")}
    assert by_day["2026-11-09"].amount_text == "-0.000000031"
    assert by_day["2026-11-09"].description.startswith("failed buy, value 0, ")
    assert by_day["2026-11-20"].description.startswith("contract creation")
    assert by_day["2026-11-20"].counterparty == "0x" + "d4" * 20


def test_receipt_carries_the_transaction_hash(vault, files):
    vault.import_file(files / "wallet-transactions.csv", "eth")
    tx = "0x" + f"{3:064x}"
    (e,) = vault.search(tx)
    receipt = e.receipt()
    assert receipt["tx_hash"] == tx and "bank_ref" not in receipt and receipt["lines"] == "5"


def test_tokens_are_picked_by_contract_not_symbol(vault, files):
    path = files / "wallet-tokens.csv"
    with pytest.raises(ValueError) as err:
        vault.import_file(path, "usdx")
    assert USDX in str(err.value) and LOOKALIKE in str(err.value)
    r = vault.import_file(path, "usdx", token=USDX)
    assert r.added == 3 and any("2 other tokens" in n for n in r.notes)
    assert vault.accounts()[0]["net"] == "1,000.009999"
    assert {e.currency for e in vault.entries("usdx")} == {"USDX"}
    assert reconcile(vault, "usdx", expected=units(Decimal("1000.009999"))).ok
    assert not reconcile(vault, "usdx", expected=units(Decimal("1000.01"))).ok


def test_one_account_holds_one_asset(vault, files):
    vault.import_file(files / "wallet-tokens.csv", "usdx", token=USDX)
    for path, token in (("wallet-tokens.csv", LOOKALIKE), ("wallet-transactions.csv", None), ("checking.csv", None)):
        with pytest.raises(VaultError, match="separate account"):
            vault.import_file(files / path, "usdx", token=token)
    vault.import_file(files / "checking.csv", "checking")
    with pytest.raises(VaultError, match="already holds a statement"):
        vault.import_file(files / "wallet-transactions.csv", "checking")
    again = vault.import_file(files / "wallet-tokens.csv", "usdx", token=USDX.upper().replace("0X", "0x"))
    assert again.added == 0 and again.already_present == 3


def test_refusals_say_why(files):
    coin, tokens = files / "wallet-transactions.csv", (files / "wallet-tokens.csv").read_bytes().decode()
    plain_coin = coin.read_bytes().decode()
    for text, token, why in (
        (tokens, NFT, "no decimals"),
        (tokens, "USDX", "contract address"),
        (tokens, "0x" + "99" * 20, "no transfers"),
        (plain_coin, USDX, "chain's own coin"),
        (plain_coin.replace("ErrCode", "Other", 1), None, "missing columns: ErrCode"),
        (plain_coin.replace("MethodName", "CallType", 1), None, "internal-transactions"),
        (_swap(coin, f"{FRIEND},{ME}", f"{FRIEND},{SHOP}"), None, "covers 2 addresses"),
    ):
        with pytest.raises(ValueError, match=why):
            read_wallet(text, token)


def test_bad_rows_are_listed(files):
    path = files / "wallet-transactions.csv"
    cases = {
        "fee is not final": _swap(path, ",21000000000,ok", ",Max of 5,ok"),
        "amount is not a whole number": _swap(path, ",120000000000000000,", ",1.5,"),
        "no transaction hash": _swap(path, "0x" + f"{3:064x}", "0x3"),
        "neither sent nor received": _swap(path, ",OUT,250", ",,250"),
        "no address": _swap(path, ME, "0xshort", 1),
        "row is shorter": _swap(path, ",ok,,2000.00,2001.5,1999.25,buy", "", 1),
        "not a date": _swap(path, "2026-11-02", "2026-13-02"),
    }
    for why, text in cases.items():
        result = read_wallet(text)
        assert any(why in reason for _, reason in result.skipped), (why, result.skipped)


def test_sending_to_yourself_costs_the_fee(files):
    text = _swap(files / "wallet-transactions.csv", FRIEND, ME)
    row = next(r for r in read_wallet(text).rows if r.when.isoformat() == "2026-10-28")
    assert row.amount == Decimal("-0.000000021")


def test_long_exports_and_multipliers_are_flagged(files):
    head, *body = (files / "wallet-tokens.csv").read_bytes().decode().splitlines()
    r = read_wallet("\n".join([head, *([body[0]] * 10_000)]), USDX)
    assert any("may be incomplete" in n for n in r.notes)
    r = read_wallet("\n".join([head, body[0].replace(",1250000000,,", ",1250000000,2,")]), USDX)
    assert any("display multiplier" in n for n in r.notes)


def test_amounts_beyond_64_bits(files, vault, tmp_path):
    huge = str(2**256 - 1)
    path = tmp_path / "huge.csv"
    path.write_bytes(_swap(files / "wallet-tokens.csv", "1250000000", huge).encode())
    vault.import_file(path, "usdx", token=USDX)
    assert vault.entries("usdx")[0].amount_text.replace(",", "").replace(".", "") == huge
    want = total(units(EXACT.scaleb(Decimal(huge), -6)), units(Decimal("-249.990001")))
    assert vault.accounts()[0]["net"] == fmt(want)


def test_tiny_outgoing_amounts_keep_their_sign(files, vault):
    vault.import_file(files / "wallet-transactions.csv", "eth")
    nov = next(p for p in vault.periods("eth") if p["period"] == "2026-11")
    assert nov["in"] == "0.00" and nov["out"] == "-0.120000272415926535"


def test_a_statement_with_fine_amounts_imports(tmp_path, vault):
    path = tmp_path / "exchange.csv"
    path.write_text("date,amount,description\n2026-11-01,0.12345678,BUY\n2026-11-02,-0.02345678,SELL\n")
    vault.import_file(path, "exchange")
    assert vault.accounts()[0]["net"] == "0.10"


def test_units_match_the_old_integers():
    for text in ("0", "-17.99", "4131.82", "0.0001", "-0.5"):
        assert units(parse_amount(text)) == int(Decimal(text) * 10_000)
        assert isinstance(units(parse_amount(text)), int)
    assert fmt(units(Decimal("1E-18"))) == "0.000000000000000001"


def test_migrates_v3_vault_without_changing_what_a_seal_covers(tmp_path, files):
    path = tmp_path / "old.db"
    with Vault.init(path) as v:
        v.import_file(files / "checking.csv", "checking")
        before = vault_rows(v.db)
        v.db.execute("ALTER TABLE entries DROP COLUMN exact")
        v.db.execute("ALTER TABLE sources DROP COLUMN asset")
        v.db.execute("UPDATE meta SET value='3' WHERE key='schema'")
        v.db.commit()
    with Vault(path) as v:
        assert vault_rows(v.db) == before and all(isinstance(r[3], int) for r in before)
        assert v.import_file(files / "wallet-transactions.csv", "eth").added == 5
        assert audit(v).ok


def test_seal_covers_every_digit(vault, files):
    pytest.importorskip("cryptography")
    from memvo.pq.seal import PARAMS, make_proof, make_seal, slhdsa

    vault.import_file(files / "wallet-transactions.csv", "eth")
    sk, pk = slhdsa.keygen(PARAMS)
    seal = make_seal(vault.db, sk, pk, "k", "test")
    entry = next(e for e in vault.entries("eth") if e.day == "2026-10-28")
    proof = make_proof(vault.db, entry.id, seal)
    assert proof["entry"]["amount"] == "-0.250000021000000001" and check_proof(proof, pk).ok
    proof["entry"]["amount"] = "-0.250000021000000002"
    assert not check_proof(proof, pk).ok


def test_cli_and_agent(tmp_path, files, capsys):
    db, path = str(tmp_path / "v.db"), str(files / "wallet-transactions.csv")
    main(["init", "--vault", db])
    assert main(["import", "--vault", db, path, "--account", "eth", "--currency", "ETH"]) == 0
    out = capsys.readouterr().out
    assert "5 entries added" in out and "(wallet)" in out and "note: " in out
    assert main(["import", "--vault", db, path, "--account", "x", "--map", "date=TxHash"]) == 1
    assert main(["import", "--vault", db, str(files / "checking.csv"), "--account", "x", "--token", USDX]) == 1
    capsys.readouterr()
    assert main(["reconcile", "--vault", db, "--account", "eth", "--expect", NET]) == 0
    assert "difference 0.00" in capsys.readouterr().out
    with Vault(db) as v:
        entry = v.entries("eth")[0]
    main(["show", "--vault", db, entry.id])
    assert f"tx      {entry.ref}" in capsys.readouterr().out
    res = Server(db).call_tool("memvo_reconcile", {"account": "eth", "expected": NET})
    assert json.loads(res["content"][0]["text"])["ok"] is True


def test_control_characters_do_not_reach_the_terminal(tmp_path, capsys):
    db, path = str(tmp_path / "v.db"), tmp_path / "s.csv"
    path.write_text("date,amount,description\n2026-11-01,1.00,\x1b[2Jcafé\u202e\n", encoding="utf-8")
    main(["init", "--vault", db])
    main(["import", "--vault", db, str(path), "--account", "a"])
    capsys.readouterr()
    main(["search", "--vault", db])
    out = capsys.readouterr().out
    assert "\x1b" not in out and "\u202e" not in out and "café" in out


def test_the_payout_guide_matches_what_the_commands_print(files, tmp_path, capsys, monkeypatch):
    """docs/payouts.md shows real output for this fixture."""
    guide = (Path(__file__).parents[1] / "docs" / "payouts.md").read_text(encoding="utf-8")
    src = tmp_path / "payouts.csv"
    src.write_bytes((files / "wallet-payouts.csv").read_bytes())
    monkeypatch.setenv("MEMVO_HOME", str(tmp_path / "home"))
    main(["init"])
    capsys.readouterr()
    aapl, nvda = "0x" + "44" * 20, "0x" + "55" * 20
    for args in (
        ["import", str(src), "--account", "aapl"],
        ["import", str(src), "--account", "aapl", "--token", aapl],
        ["import", str(src), "--account", "nvda", "--token", nvda],
        ["search", "0x" + "d4" * 20],
        ["reconcile", "--account", "aapl", "--expect", "0.001557202606857437"],
    ):
        main(args)
        shown = capsys.readouterr()
        lines = (shown.out + shown.err).strip().splitlines()
        assert lines
        for line in lines:
            assert line.rstrip() in guide, line
