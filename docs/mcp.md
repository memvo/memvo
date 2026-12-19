# MCP tools

`memvo mcp` speaks the Model Context Protocol over stdio (JSON-RPC 2.0, one
message per line). Supported protocol versions: `2025-06-18`, `2025-03-26`,
`2024-11-05`.

All tools are read-only and annotated that way. Imports stay a manual step on
the command line. The one write the server can make is to Memvo's own format: a
vault made by an older version is upgraded when it is opened.

| Tool | Input | Returns |
|---|---|---|
| `memvo_search` | `query`, `account`, `period` (YYYY-MM), `since`, `until`, `limit` (1–100, default 10) | Matching entries, best match first (newest first for an empty query), each with a receipt. |
| `memvo_get_entry` | `id` (required) | One entry with its receipt. |
| `memvo_accounts` | none | Accounts with entry count, net total and date range. |
| `memvo_periods` | `account` (optional) | Money in and out per account per month. |
| `memvo_audit` | none | Per-file status (`ok`, `changed`, `missing`), mismatched rows and likely duplicates. |
| `memvo_reconcile` | `account` (required), `expected`, `as_of`, `opening` | Running-balance breaks and the difference from an expected balance. `expected: "statement"` uses the newest OFX or PDF closing balance. `ok` is `null` when there was nothing to check. |
| `memvo_stats` | none | Vault path, counts and date range. |

An account that does not exist, or an argument of the wrong type or format, is
an error with a message, not an empty result.

## Receipts

Every result that mentions an entry carries:

```json
{
  "entry": "e_87f7eaf199f9cde5",
  "source": "/home/me/statements/checking.csv",
  "lines": "7",
  "source_sha256": "7e61003a…",
  "raw_sha256": "6fe2f1f3…",
  "raw": "2026-11-05,\"STREAMLY SUBSCRIPTION, MONTHLY\",-17.99,4131.82"
}
```

Multi-line rows give a range such as `"12-14"`. OFX entries add `bank_ref`, the
bank's FITID. Wallet entries add `tx_hash`. PDF entries add `page`, and `lines` counts printed lines on that
page.

The server's `instructions` ask the agent to cite the receipt before stating
an amount, and to say so when nothing matches instead of estimating.

## LM Studio

LM Studio 0.3.17 and later can run MCP servers. The README button opens
`lmstudio://add_mcp` with this entry, base64-encoded:

```json
{ "command": "memvo", "args": ["mcp"] }
```

LM Studio shows the entry and asks before adding it to its `mcp.json`. In a
chat, open Integrations and turn on `mcp/memvo`. LM Studio asks before each
tool call unless you tell it to always allow one.

Tested on macOS with LM Studio 0.4.31, Qwen3 4B and the `memvo demo` vault,
with `memvo` installed in `~/.local/bin`: asked for October rent, the model
called `memvo_search` and answered 1,450.00 with `checking.csv`, line 6.

If LM Studio cannot start the server, check that it can find `memvo`: run
`which memvo` in a terminal and put that full path in `command`. Small
models may skip the tool and guess. The answer should show a receipt; treat
one without a source line as unchecked.
