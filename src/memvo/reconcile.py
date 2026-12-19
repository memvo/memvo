"""Reconcile: compare what the entries add up to with what the statement says.

Two checks:
  1. Running balance. When a source has a balance column, each row's balance
     must equal the previous row's balance plus this row's amount. A break
     means a row is missing, duplicated or misread. Rows are walked in file
     order, and both newest-first and oldest-first exports are handled.
  2. Expected balance. Given a balance the user reads off a statement or a
     wallet, opening + sum(entries up to that day) must equal it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from .money import fmt, total
from .vault import Vault, parse_units, units_of


@dataclass
class Break:
    entry: str
    day: str
    expected: str
    stated: str
    diff: str


@dataclass
class ChainResult:
    source_id: int
    path: str
    rows_checked: int
    order: str
    breaks: list[Break] = field(default_factory=list)


@dataclass
class ReconcileReport:
    account: str
    chains: list[ChainResult]
    expected_from: str | None = None
    computed: str | None = None
    expected: str | None = None
    difference: str | None = None
    as_of: str | None = None

    @property
    def ok(self) -> bool:
        no_breaks = all(not c.breaks for c in self.chains)
        return no_breaks and (self.difference is None or self.difference == fmt(0))

    def as_dict(self) -> dict:
        return {
            "account": self.account,
            "ok": self.ok if self.chains or self.expected is not None else None,
            "as_of": self.as_of,
            "computed": self.computed,
            "expected": self.expected,
            "expected_from": self.expected_from,
            "difference": self.difference,
            "running_balance": [
                {"source": c.source_id, "path": c.path, "rows": c.rows_checked, "order": c.order,
                 "breaks": [b.__dict__ for b in c.breaks]}
                for c in self.chains
            ],
        }


def _chain(rows: list[tuple]) -> tuple[str, list[Break]]:
    """rows: (id, day, amount, balance) in file order, balance not null."""
    def walk(seq):
        out = []
        for prev, cur in zip(seq, seq[1:]):
            want = total(prev[3], cur[2])
            if want != cur[3]:
                out.append(Break(cur[0], cur[1], fmt(want), fmt(cur[3]), fmt(total(cur[3], -want))))
        return out

    forward = walk(rows)
    if not forward:
        return "oldest-first", []
    backward = walk(rows[::-1])
    if len(backward) < len(forward):
        return "newest-first", backward
    return "oldest-first", forward


def reconcile(
    vault: Vault,
    account: str,
    *,
    expected: int | Decimal | None = None,
    as_of: str | None = None,
    opening: int | Decimal = 0,
    use_statement: bool = False,
) -> ReconcileReport:
    """use_statement: take `expected` and `as_of` from the newest imported
    statement that states a ledger balance (OFX <LEDGERBAL>)."""
    if vault.db.execute("SELECT 1 FROM accounts WHERE name=?", (account,)).fetchone() is None:
        raise ValueError(f"no account {account!r}")
    source = None
    if use_statement:
        stated = vault.statement_balance(account)
        if stated is None:
            raise ValueError(f"no imported statement for {account!r} states a balance")
        expected, as_of = stated
        source = "statement"
    chains = []
    for src in vault.sources():
        if src["account"] != account:
            continue
        rows = vault.db.execute(
            "SELECT id, day, amount, balance, exact FROM entries WHERE source_id=? AND balance IS NOT NULL "
            "ORDER BY page, first_line",
            (src["id"],),
        ).fetchall()
        if len(rows) < 2:
            continue
        order, breaks = _chain([(i, d, units_of(a, x), b) for i, d, a, b, x in rows])
        chains.append(ChainResult(src["id"], src["path"], len(rows), order, breaks))

    report = ReconcileReport(account, chains)
    if expected is not None:
        sql, args = "SELECT units_sum(amount, exact) FROM entries WHERE account=?", [account]
        if as_of:
            sql += " AND day <= ?"
            args.append(as_of)
        computed = total(opening, parse_units(vault.db.execute(sql, args).fetchone()[0] or "0"))
        report.computed = fmt(computed)
        report.expected = fmt(expected)
        report.difference = fmt(total(expected, -computed))
        report.as_of = as_of
        report.expected_from = source or "user"
    return report
