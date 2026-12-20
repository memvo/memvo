<p align="center">
  <a href="https://memvo.pro"><img src="https://raw.githubusercontent.com/memvo/memvo/main/.github/assets/banner.jpg" alt="Your bank statements, remembered." width="100%"></a>
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/memvo/memvo/main/.github/assets/avatar.png" alt="" width="96" height="96">
</p>

<h1 align="center">Memvo</h1>

<p align="center">
  <strong>The first post-quantum vault for your bank statements.</strong><br>
  It stays on your machine, word for word, and you hold the key.
</p>

<p align="center">
  <a href="https://github.com/memvo/memvo/actions/workflows/ci.yml"><img src="https://github.com/memvo/memvo/actions/workflows/ci.yml/badge.svg" alt="ci"></a>
  <a href="https://pypi.org/project/memvo/"><img src="https://img.shields.io/pypi/v/memvo" alt="PyPI version"></a>
  <a href="https://pypi.org/project/memvo/"><img src="https://img.shields.io/pypi/pyversions/memvo" alt="Python versions"></a>
  <a href="https://scorecard.dev/viewer/?uri=github.com/memvo/memvo"><img src="https://api.scorecard.dev/projects/github.com/memvo/memvo/badge" alt="OpenSSF Scorecard"></a>
  <a href="https://github.com/memvo/memvo/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="License: MIT"></a>
</p>

<p align="center">
  <a href="https://memvo.pro">Website</a> ·
  <a href="https://memvo.pro/docs">Docs</a> ·
  <a href="https://github.com/memvo/memvo/blob/main/docs/threat-model.md">Threat model</a> ·
  <a href="https://github.com/memvo/memvo/blob/main/ROADMAP.md">Roadmap</a> ·
  <a href="https://x.com/MEMVOpro">X</a>
</p>

<p align="center">
  <strong>$MEMVO</strong> on Robinhood Chain:
  <a href="https://robinhoodchain.blockscout.com/token/0x13d0D673D797a3e2285Cb46a251351C94BcF7F5e"><code>0x13d0D673D797a3e2285Cb46a251351C94BcF7F5e</code></a>
</p>

Import your bank statements once, then ask about your money and get the exact
line each answer came from.

- **Word for word.** Every transaction is kept verbatim, next to the SHA-256
  of the file it was read from. Nothing is summarised or guessed.
- **On your machine.** The vault is one SQLite file. Memvo makes no network
  calls.
- **Checkable.** `memvo audit` re-reads the source files and names the one
  that changed.
- **Read-only for agents.** An AI agent can search the vault over MCP. It
  cannot change it.
- **Post-quantum.** Sign the vault with SLH-DSA and encrypt it with ML-KEM-768
  plus X25519, when you ask for it. What "first" means, and how we checked:
  [memvo.pro/security](https://memvo.pro/security#first).

> **Status: pre-alpha.** The output below is from `tests/fixtures/checking.csv`. CSV, OFX/QFX and
> text-based PDF import, search, audit and reconcile work and are tested, agents can read the
> vault over MCP, wallet history can be imported from a block explorer's CSV, and vaults can be
> sealed and encrypted with post-quantum algorithms. The cryptography has not had an outside
> audit. See [Status](#status).

**Contents:** [Why](#why) · [Install](#install) · [Use](#use) · [Vault layout](#how-the-vault-is-laid-out) · [Seals and encryption](#seals-and-encryption-post-quantum) · [Agents (MCP)](#agents-mcp) · [Status](#status) · [Development](#development) · [Privacy](#privacy) · [Token](#token)

## Why

Ask an assistant "what did I pay for that subscription in October?" and it
will often answer with a number it cannot show you. Memvo is built the other
way round: an answer is a stored row plus a receipt, or it is nothing.

```text
$ memvo search streamly
2026-11-05          -17.99  checking     STREAMLY SUBSCRIPTION, MONTHLY
    e_87f7eaf199f9cde5  checking.csv:7
2026-10-05          -15.99  checking     STREAMLY SUBSCRIPTION, MONTHLY
    e_477cc512787183fc  checking.csv:4
```

```text
$ memvo show e_87f7eaf199f9cde5
e_87f7eaf199f9cde5
2026-11-05  -17.99    checking
STREAMLY SUBSCRIPTION, MONTHLY

receipt
  source  /home/me/statements/checking.csv (line 7)
  file    sha256 7e61003a02cb6628f28bcbd0e17aba1cef8d823813df4f95324ecfc53c8bdbdb
  row     sha256 6fe2f1f304317c9b9e6e96db7823ae80c72b38804c7ced445335d126a9a81ac5
  raw     2026-11-05,"STREAMLY SUBSCRIPTION, MONTHLY",-17.99,4131.82
```

## Install

Requires Python 3.10 or newer. No other dependencies.

```bash
pip install memvo   # pre-alpha
memvo init
```

The vault lives at `~/.memvo/vault.db`, or `$MEMVO_HOME/vault.db`, or wherever
`--vault` points.

To see it work before importing anything of your own:

```bash
memvo demo
```

It imports three made-up statements (CSV, QFX and PDF) into a throwaway
folder, searches, shows the receipt of a PDF entry, reconciles all three
accounts, then edits one line of the sample CSV and lets `audit` catch it. Your own vault is never opened. `--keep DIR` keeps the
files.

### Verify the package

Releases are built and uploaded by
[`publish.yml`](.github/workflows/publish.yml) through PyPI trusted
publishing, and each file carries a signed provenance attestation that names
this repository and workflow:

```bash
curl -s https://pypi.org/integrity/memvo/0.3.1a1/memvo-0.3.1a1-py3-none-any.whl/provenance
```

## Use

```bash
memvo import ~/Downloads/checking.csv --account checking
memvo import export-eu.csv --account savings        # ; separators, 1.234,56 amounts, debit/credit columns
memvo import export.csv --account broker --kind broker --map amount=Net
memvo import download.qfx --account card            # OFX/QFX is recognised from the content
memvo import november.pdf --account savings          # text-based PDF statements
memvo import transactions.csv --account eth --currency ETH    # wallet history from a block explorer

memvo search rent                       # every hit carries its receipt
memvo search coffee --period 2026-11
memvo show e_87f7eaf199f9cde5

memvo accounts
memvo periods --account checking

memvo audit                             # re-hash every source, check every row
memvo reconcile --account checking --expect 4131.82
memvo reconcile --account checking --expect statement   # closing balance of the newest OFX or PDF
```

Add `--json` to any command for machine-readable output.

### Import

Column detection reads the header and recognises common names in English,
Dutch, French, German, Indonesian, Italian, Portuguese and Spanish (`Date`,
`Buchungstag`, `Fecha`, `Libellé`, `Importo`, …), with or without accents. Month
names work in the same languages. Use `--map role=Column` when it guesses
wrong. An export whose amounts have no sign and a separate direction column
(`Af Bij`, `Soll/Haben`) is refused with a message, not read with wrong signs. Separators are sniffed (`,` `;` tab `|`). Amount formats
handled: `1,234.56`, `1.234,56`, `1 234,56`, `(12.50)`, `12.50-`,
`EUR 1.500,00`. Day-first versus month-first is decided once per file by
looking at all its dates.

Rows that cannot be parsed are listed with their line number and reason. They
are never guessed.

OFX and QFX files (the "Download for Quicken/Money" option many banks offer)
are read in both the old SGML form and the XML form. Each `<STMTTRN>` block is
stored verbatim as one entry, its `FITID` is kept as the bank reference, and
the statement's ledger balance is remembered for `reconcile --expect statement`.
Overlapping downloads are matched on `FITID`. Files that are not UTF-8 are read
as Windows-1252.

No OFX download from your bank? If an
[ofxstatement](https://github.com/kedder/ofxstatement) plugin exists for it,
convert the bank's own export to OFX and import that:
[docs/ofxstatement.md](docs/ofxstatement.md).

Text-based PDF statements are read with the standard library: no PDF
package is installed. A row is a printed line that starts with a date and
ends with amounts. Which amount is the debit, credit or balance comes from
the column header above it (`Debit`, `Credit`, `Amount`, `Balance`, or their
names in the languages above), from a `DB`/`DR`/`CR` marker, or from the running balance.
Text-only lines under a row, such as a reference, are joined to it. Dates
without a year (`05/11`, `05 Nov`) take it from the full dates printed
elsewhere on the statement. The opening and closing balances are read too.

```text
$ memvo import november.pdf --account savings     # tests/fixtures/pdf/statement-chrome.pdf
savings: 11 entries added from november.pdf (pdf)
source sha256 35e096770fcd6bd4…
statement balance 5,610.25 as of 2026-11-28
opening balance 4,150.00 (pass --opening 4,150.00 to reconcile)
```

The receipt of a PDF entry names the page and the printed lines. Encrypted
PDFs must be saved unprotected first, and scanned PDFs (pictures of text) are
reported page by page, not read.

### Wallet history

The CSV files a Blockscout explorer offers for a public address are read too:
its transactions, and its token transfers. You download the file, so Memvo
stays offline, and it never asks for a private key or seed phrase. The
receipt adds the transaction hash.

Token symbols can be faked, so a token is picked by its contract:

```bash
memvo import token-transfers.csv --account usdc                  # lists the tokens in the file
memvo import token-transfers.csv --account usdc --token 0x...    # imports one of them
```

Amounts keep all 18 decimals. Coins paid out by a contract (internal
transactions) are not read yet. The steps, and what is left out:
[docs/wallet.md](docs/wallet.md). Paid in stock tokens on Robinhood Chain?
There is a guide for that: [docs/payouts.md](docs/payouts.md).

### Audit

`memvo audit` re-reads every imported file. If the file hash still matches,
each entry's raw text is compared with the bytes on disk; a PDF entry is
compared with a fresh extraction of its page. A file that changed
or disappeared is reported as `CHANGED` or `MISSING`; its entries are kept as
they were imported. It also lists likely duplicates across overlapping
exports (same account, day, amount and text in two different files).

Exit code is `0` when everything matches and `2` when it does not, so it can
run in a cron job or CI.

### Reconcile

- **Running balance.** If a statement has a balance column, every row must
  satisfy `previous balance + amount = balance`. A break points at a missing,
  duplicated or misread row. Newest-first and oldest-first files both work.
- **Expected balance.** `--expect` compares the sum of entries (plus
  `--opening`, up to `--as-of`) with a figure you read off a statement or a
  wallet. `--expect statement` takes that figure from the newest imported
  OFX ledger balance or PDF closing balance.

## How the vault is laid out

```text
vault ── accounts ── periods (YYYY-MM) ── entries ── receipt
           checking     2026-10              raw line, line range,
           savings      2026-11              file sha256, row sha256
           broker
```

- **Entries are verbatim.** The `raw` field is the exact text from the file,
  including quoted fields that span several lines.
- **IDs are deterministic.** An entry id is derived from the file hash, the
  line number and the raw text, so importing the same file twice adds
  nothing.
- **Amounts are exact.** Stored as integers scaled by 10,000. An amount with
  more than four decimals is stored digit for digit. No floats, no rounding.

## Seals and encryption (post-quantum)

Memvo can sign the state of a vault and encrypt it, with algorithms chosen to
hold up against a future quantum computer. Checking a seal needs nothing but
Python. Signing and encryption need one extra package:

```bash
pip install 'memvo[pq]'     # adds cryptography>=47 (OpenSSL's ML-KEM, X25519, AES-GCM)
memvo keys new              # asks for a passphrase that protects the secret key
```

| Job | Algorithm | Standard |
|---|---|---|
| Sign a seal | SLH-DSA-SHAKE-128s | FIPS 205 |
| Encrypt a vault or backup | ML-KEM-768 and X25519, then AES-256-GCM | FIPS 203, RFC 7748, SP 800-38D |
| Protect the secret key | scrypt, then AES-256-GCM | RFC 7914 |
| Link entries to a seal | SHA-256 Merkle tree | RFC 9162 layout |

### Seal and prove

```bash
memvo seal                                  # Merkle root of every entry, signed
memvo verify ~/.memvo/seals/seal-….json --against-vault
memvo prove e_87f7eaf199f9cde5 -o rent.proof.json
```

```text
$ memvo verify rent.proof.json --pub memvo.pub
OK: proof, SLH-DSA-SHAKE-128s signature valid
  sealed 2026-12-06T08:45:55Z  6 entries  root c8545461d1a08e1b…
  entry  e_21791a46f6caff03  2026-10-20  checking  2026-10-20,RENT OCTOBER,-1450.00,4149.81
```

A seal commits to every entry (id, account, day, amount, currency, the
SHA-256 of its raw text and of its source file). A proof hands one entry to
someone else, such as an accountant or a landlord, with its Merkle path and
the seal. They learn that one row and how many entries the vault had, and
nothing about the others. `memvo verify` checks seals and proofs without a
key and without the extra package. Pass `--pub` with the signer's
`memvo.pub` to check who signed it.

SLH-DSA is a hash-based signature: the security of a seal rests on
SHAKE256 alone. The implementation is in the standard library
(`src/memvo/pq/slhdsa.py`) and is tested against NIST's ACVP vectors for all
six SHAKE parameter sets and for SLH-DSA-SHA2-128s. Signing a seal takes about
two seconds; checking one takes milliseconds.

Seals always use SHAKE-128s. SHA2-128s is in the Python module, to check
signatures made by other software. It needs the exact bytes that were signed:

```python
from memvo.pq import slhdsa

slhdsa.verify(slhdsa.PARAMS["SLH-DSA-SHA2-128s"], message, signature, public_key)
```

Two worked examples, a Minisign 2 release and a transfer on the Aptos testnet:
[docs/signatures.md](docs/signatures.md).

### Lock, backup and restore

```bash
memvo lock                                  # vault.db -> vault.db.mvx, plain file removed
memvo unlock                                # asks for the passphrase
memvo backup ~/backup/vault.mvx             # encrypted copy, the vault stays open
memvo backup for-accountant.mvx --to their-memvo.pub
memvo restore ~/backup/vault.mvx
```

Each file gets a fresh AES-256-GCM key. That key comes from running both
ML-KEM-768 and X25519 and hashing the two shared secrets together with
SHA3-256, so a file stays closed unless both are broken. Locking needs only
the public key; opening needs the passphrase. There is no reset: lose the
passphrase and locked files stay locked.

## Agents (MCP)

`memvo mcp` runs a Model Context Protocol server on stdio ([tool reference](docs/mcp.md)). Register it in any
MCP client:

```json
{
  "mcpServers": {
    "memvo": { "command": "memvo", "args": ["mcp"] }
  }
}
```

In LM Studio (0.3.17 or later), the button below adds the same entry:

[![Add MCP Server memvo to LM Studio](https://files.lmstudio.ai/deeplink/mcp-install-light.svg)](https://lmstudio.ai/install-mcp?name=memvo&config=eyJjb21tYW5kIjoibWVtdm8iLCJhcmdzIjpbIm1jcCJdfQ%3D%3D)

Then turn on `mcp/memvo` under Integrations in a chat ([notes](docs/mcp.md#lm-studio)).

To use Memvo's tools with a hosted model through [Moth](https://docs.runmoth.ai),
see [docs/moth.md](docs/moth.md). Rows the model looks up leave your machine.

Memvo is listed on Glama and mcpservers.org:

[![Memvo MCP server on Glama](https://glama.ai/mcp/servers/memvo/memvo/badges/score.svg)](https://glama.ai/mcp/servers/memvo/memvo)
[![Listed on mcpservers.org](https://mcpservers.org/badge.svg)](https://mcpservers.org/servers/memvo/memvo)

Tools: `memvo_search`, `memvo_get_entry`, `memvo_accounts`, `memvo_periods`,
`memvo_audit`, `memvo_reconcile`, `memvo_stats`.

The server is read-only. An agent can search, inspect and check, but it
cannot import, edit or delete anything; importing stays a step you take
yourself. Every result that mentions an entry carries its receipt, and the
server tells the client to cite the source line instead of estimating.

## Status

| Feature | State |
|---|---|
| CSV import (bank, card, broker) | Live |
| Search with receipts | Live |
| Audit against source files | Live |
| Reconcile (running and expected balance) | Live |
| MCP server for agents (read-only) | Live |
| OFX / QFX import (1.x SGML and 2.x XML) | Live |
| Guided demo (`memvo demo`) | Live |
| Listed in the MCP Registry (`pro.memvo/memvo`) | Live |
| PDF statement import (text-based) | Live |
| Post-quantum seals and proofs (SLH-DSA) | Live |
| Post-quantum encryption: lock, backup (ML-KEM-768 + X25519) | Live |
| Wallet history from a block explorer CSV (Blockscout) | Live |

What comes next, and what will not be built: [ROADMAP.md](ROADMAP.md).

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
pytest --cov
```

Coverage must stay at or above 90%, and the suite fails on any network
access. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Privacy

Memvo makes no network calls. Nothing is uploaded, and there is no
telemetry. Delete the vault file and the data is gone. `memvo lock` keeps it
encrypted while you are not using it. The
[threat model](docs/threat-model.md) lists each claim and how to check it.

## Token

$MEMVO is the coin of Memvo, on Robinhood Chain (chain ID 4663). This is its
only contract address, also published at
[memvo.pro](https://memvo.pro/#token):

```text
0x13d0D673D797a3e2285Cb46a251351C94BcF7F5e
```

The software does not need the coin: Memvo is free, MIT licensed and works the
same without it. Holders vote on the order of the Later items in the
[roadmap](https://github.com/memvo/memvo/blob/main/ROADMAP.md) at
[memvo.pro/vote](https://memvo.pro/vote). The coin is not a share in a company,
pays no income, and can lose all its value.

Memvo is agent 27094 in the ERC-8004 registry on Robinhood Chain, owned by the
wallet that launched the coin. The entry points to
[this file](https://memvo.pro/.well-known/agent-registration.json).

## License

MIT

<!-- mcp-name: pro.memvo/memvo -->
