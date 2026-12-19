"""MCP server over stdio (JSON-RPC 2.0, one message per line).

Read-only by design: an agent can search, inspect, audit and reconcile, but
cannot import, edit or delete. Imports stay a deliberate human step.
Every tool result that mentions an entry includes its receipt, so the agent
can quote the source line instead of paraphrasing.
"""

from __future__ import annotations

import json
import re
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, TextIO

from . import __version__
from .audit import audit
from .money import AmountError, parse_amount, units
from .reconcile import reconcile
from .vault import Vault, VaultError

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")

INSTRUCTIONS = (
    "Memvo holds the user's financial records as verbatim rows from their own statement files. "
    "Before stating any amount, date or payee, find it with memvo_search and cite the receipt "
    "(source file and line). If nothing matches, say so; do not estimate."
)

_READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}


def _date(description: str) -> dict[str, str]:
    return {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$", "description": description}


def _tool(name: str, title: str, description: str, required: tuple[str, ...] = (), **properties) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    return {"name": name, "title": title, "description": description, "inputSchema": schema,
            "annotations": {"title": title, **_READ_ONLY}}


TOOLS: list[dict[str, Any]] = [
    _tool(
        "memvo_search", "Search transactions",
        "Find stored transactions by words, account or date. Use it first for any question about a payment, "
        "payee, amount or date. For monthly totals use memvo_periods; for one known id use memvo_get_entry. "
        "Words match from their start, in the raw line, description and counterparty. Entries with all the "
        "words come first; if none has them all, entries with any of them are returned. Best match first, or "
        "newest first without a query. There is no paging: narrow the dates if you reach the limit. Each entry "
        "has its id, date, signed amount (negative is money out) and a receipt with the source file, line "
        "range, file SHA-256 and raw line. Read-only.",
        query={"type": "string", "description": "Words to look for, e.g. \"rent\". Leave out to list the latest "
               "entries. An amount matches only as the file writes it, e.g. \"1450.00\"."},
        account={"type": "string", "description": "Exact account name from memvo_accounts. Default: all accounts."},
        period={"type": "string", "pattern": r"^\d{4}-\d{2}$", "description": "One month, YYYY-MM."},
        since=_date("First day to include, YYYY-MM-DD."),
        until=_date("Last day to include, YYYY-MM-DD."),
        limit={"type": "integer", "minimum": 1, "maximum": 100, "default": 10,
               "description": "Most entries to return, 1 to 100."},
    ),
    _tool(
        "memvo_get_entry", "Get one transaction",
        "Fetch one stored transaction by its id, with its receipt: source file, line range, file SHA-256 and "
        "raw line. Use it to quote or re-check an entry you already have an id for; to find entries, use "
        "memvo_search. An unknown id is an error. Read-only.",
        required=("id",),
        id={"type": "string", "description": "Entry id starting with e_, as returned by memvo_search, "
            "memvo_reconcile or memvo_audit."},
    ),
    _tool(
        "memvo_accounts", "List accounts",
        "List every account with its kind, currency, number of entries, net total, and first and last date. Use "
        "it to get the exact account names other tools take. The net total is the sum of imported entries, not "
        "the bank balance, unless the import starts at zero; check a balance with memvo_reconcile. Sorted by "
        "name. Read-only.",
    ),
    _tool(
        "memvo_periods", "Monthly totals",
        "Add up money in and money out for each account and calendar month. Use it for totals and trends, such "
        "as spending in a month; use memvo_search for the transactions behind a total. Returns one row per "
        "account and month with the number of entries, in and out (out is negative), oldest month first. Months "
        "without entries are left out, and transfers between the user's own accounts count on both sides. "
        "Read-only.",
        account={"type": "string", "description": "Exact account name from memvo_accounts. Default: all accounts."},
    ),
    _tool(
        "memvo_audit", "Audit source files",
        "Check that stored entries still match the files they came from. Re-reads and re-hashes every source "
        "file, so it can take a while on a large vault. Use it when the user asks whether the records can be "
        "trusted or a file changed; to check balances, use memvo_reconcile. Returns ok, a status per file (ok, "
        "changed or missing) with the ids of entries that differ, and possible duplicates across overlapping "
        "exports, which do not affect ok. It reports problems and repairs nothing. Read-only.",
    ),
    _tool(
        "memvo_reconcile", "Reconcile a balance",
        "Check one account's balances. Walks the running balance column of each imported statement and lists "
        "the rows where it breaks, which points to a missing, repeated or misread row. With expected, it also "
        "compares that balance with opening plus the sum of entries, and returns computed, expected and "
        "difference. ok is null when there was nothing to check: no balance column and no expected. To check "
        "that files are unchanged, use memvo_audit. Read-only.",
        required=("account",),
        account={"type": "string", "description": "Exact account name from memvo_accounts."},
        expected={"type": "string", "description": "Balance to compare with, e.g. \"4131.82\" or "
                  "\"1.955.000,00\", or \"statement\" for the closing balance and date of the newest imported "
                  "OFX or PDF statement that states one."},
        as_of=_date("Count entries up to and including this day, YYYY-MM-DD. Needs expected; ignored when it "
                    "is \"statement\". Default: all entries."),
        opening={"type": "string", "description": "Balance before the first imported entry, e.g. \"250.00\". "
                 "Needs expected. Default: 0."},
    ),
    _tool(
        "memvo_stats", "Vault summary",
        "Summarise the whole vault: its path, the number of accounts, source files and entries, and the first "
        "and last date. Use it to see whether there is data and which dates it covers. For figures per account "
        "use memvo_accounts; per month, memvo_periods. Read-only.",
    ),
]


class ToolError(Exception):
    pass


def _check(args: dict, schema: dict) -> None:
    """Check arguments against the tool's own schema: a wrong one gets an answer, not an empty result."""
    props = schema["properties"]
    missing = [k for k in schema.get("required", []) if k not in args]
    unknown = [k for k in args if k not in props]
    if missing or unknown:
        raise ToolError(f"missing {missing} unknown {unknown}".replace(" []", " none"))
    for key, value in args.items():
        rule = props[key]
        if rule["type"] == "integer":
            if type(value) is not int or not rule["minimum"] <= value <= rule["maximum"]:
                raise ToolError(f"{key} must be between {rule['minimum']} and {rule['maximum']}")
        elif not isinstance(value, str):
            raise ToolError(f"{key} must be a string")
        elif "pattern" in rule and not re.fullmatch(rule["pattern"], value):
            raise ToolError(f"{key} must look like {'YYYY-MM' if key == 'period' else 'YYYY-MM-DD'}")


def _check_account(v: Vault, name: str | None) -> None:
    names = [a["name"] for a in v.accounts()] if name is not None else []
    if name is not None and name not in names:
        raise ToolError(f"no account {name!r}; accounts: {', '.join(names) or 'none'}")


def _money(value: str | None, name: str) -> int | Decimal | None:
    if value is None:
        return None
    try:
        return units(parse_amount(value))
    except AmountError as exc:
        raise ToolError(f"{name}: {exc}") from exc


class Server:
    def __init__(self, vault_path: Path | str):
        self.vault_path = Path(vault_path)
        self.handlers: dict[str, Callable[[Vault, dict], Any]] = {
            "memvo_search": self._search,
            "memvo_get_entry": self._get,
            "memvo_accounts": lambda v, a: v.accounts(),
            "memvo_periods": lambda v, a: v.periods(a.get("account")),
            "memvo_audit": lambda v, a: audit(v).as_dict(),
            "memvo_reconcile": self._reconcile,
            "memvo_stats": lambda v, a: v.stats(),
        }

    @staticmethod
    def _search(v: Vault, a: dict) -> list[dict]:
        hits = v.search(
            a.get("query", ""), account=a.get("account"), period=a.get("period"),
            since=a.get("since"), until=a.get("until"), limit=a.get("limit", 10),
        )
        return [e.as_dict() for e in hits]

    @staticmethod
    def _get(v: Vault, a: dict) -> dict:
        e = v.get(a["id"])
        if e is None:
            raise ToolError(f"no entry {a['id']}")
        return e.as_dict()

    @staticmethod
    def _reconcile(v: Vault, a: dict) -> dict:
        use_statement = a.get("expected") == "statement"
        try:
            rep = reconcile(
                v, a["account"],
                expected=None if use_statement else _money(a.get("expected"), "expected"),
                as_of=a.get("as_of"), opening=_money(a.get("opening"), "opening") or 0,
                use_statement=use_statement,
            )
        except ValueError as exc:
            raise ToolError(str(exc)) from exc
        return rep.as_dict()

    def call_tool(self, name: str, args: dict) -> dict:
        handler = self.handlers.get(name)
        if handler is None:
            raise KeyError(name)
        tool = next(t for t in TOOLS if t["name"] == name)
        try:
            _check(args, tool["inputSchema"])
            if not self.vault_path.exists():
                raise ToolError(f"no vault at {self.vault_path}; run `memvo init` and import a statement")
            with Vault(self.vault_path) as v:
                _check_account(v, args.get("account"))
                data = handler(v, args)
        except (ToolError, VaultError) as exc:
            return {"content": [{"type": "text", "text": str(exc)}], "isError": True}
        text = json.dumps(data, ensure_ascii=False, indent=2)
        result: dict[str, Any] = {"content": [{"type": "text", "text": text}], "isError": False}
        result["structuredContent"] = data if isinstance(data, dict) else {"results": data}
        return result

    def handle(self, msg: Any) -> dict | None:
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or "method" not in msg:
            return _error(msg.get("id") if isinstance(msg, dict) else None, -32600, "invalid request")
        method, mid, params = msg["method"], msg.get("id"), msg.get("params") or {}
        if "id" not in msg:
            return None  # notifications (initialized, cancelled) need no reply
        if method == "initialize":
            asked = params.get("protocolVersion")
            version = asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
            return _ok(mid, {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "memvo", "version": __version__},
                "instructions": INSTRUCTIONS,
            })
        if method == "ping":
            return _ok(mid, {})
        if method == "tools/list":
            return _ok(mid, {"tools": TOOLS})
        if method == "tools/call":
            name, args = params.get("name"), params.get("arguments") or {}
            if not isinstance(args, dict):
                return _error(mid, -32602, "arguments must be an object")
            try:
                return _ok(mid, self.call_tool(name, args))
            except KeyError:
                return _error(mid, -32602, f"unknown tool {name!r}")
        return _error(mid, -32601, f"method not found: {method}")

    def serve(self, stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> None:
        for line in stdin:
            if not line.strip():
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                reply: dict | None = _error(None, -32700, "parse error")
            else:
                reply = self.handle(msg)
            if reply is not None:
                stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
                stdout.flush()


def _ok(mid, result) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _error(mid, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}
