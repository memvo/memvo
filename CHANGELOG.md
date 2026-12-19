# Changelog

## Unreleased

- Docs: [docs/payouts.md](docs/payouts.md), how to keep payouts in stock tokens
  on Robinhood Chain and check them against the balance.
- Docs: [docs/signatures.md](docs/signatures.md) and two scripts in `examples/`
  that check a Minisign 2 file signature and an Aptos transfer with Memvo's
  SLH-DSA code.

## 0.3.1a1 (2026-12-19)

- MCP: every tool and parameter now says what it does, what it returns and when
  to use another tool, and all seven are annotated as read-only.
- MCP: an account that does not exist is an error that lists the accounts.
  `memvo_reconcile` used to answer `ok: true` for it, and search and periods
  came back empty.
- MCP: a wrong argument type, or a vault from a newer Memvo, gets an error
  message. Both used to stop the server.
- Importing a file into a second account is refused with a message. It used to
  stop with a database error.
- Reconcile: `memvo reconcile` refuses an unknown account, and `ok` is `null`
  when there was nothing to check. An `as_of` day before the first entry no
  longer crashes.

## 0.3.0a1 (2026-12-19)

- Wallet history: `memvo import` reads the transactions and token-transfers
  CSV files of a Blockscout explorer, with the transaction hash in the receipt.
  Tokens are picked by contract (`--token`), never by symbol. Steps and limits:
  [docs/wallet.md](docs/wallet.md).
- Amounts with more than four decimals are kept and added up digit for digit,
  in every format. They used to be refused.
- `--currency` on `memvo import`, for files that do not state one.
- Control characters in statement text are no longer printed to the terminal.
- Vault schema 4. Older vaults are upgraded when opened, and seals made by
  earlier versions still verify. An older Memvo cannot open an upgraded vault.

- Docs: [docs/moth.md](docs/moth.md), Memvo's tools with Moth models, tested
  with deepseek-v4.1-flash.

- Docs: one-click install for LM Studio, tested with LM Studio 0.4.31.

- Docs: [docs/ofxstatement.md](docs/ofxstatement.md), how to import from any
  bank that has an ofxstatement plugin, tested with ofxstatement 0.9.4.

## 0.2.3a1 (2026-12-17)

- SLH-DSA-SHA2-128s in `memvo.pq.slhdsa`: key generation, signing and
  verification, tested against NIST ACVP vectors. Use it from Python to check
  signatures made by other software. Seals still use SLH-DSA-SHAKE-128s.

## 0.2.2a1 (2026-12-17)

- Statements in Dutch, French, German, Italian, Portuguese and Spanish: column
  names, month names, and opening and closing balance lines, in CSV and PDF.
  Accents are optional.
- A CSV with unsigned amounts and a separate direction column (`Af Bij`,
  `Soll/Haben`) is refused with a message instead of being read with wrong
  signs.
- CSV: files where decimal commas outnumber the separator (`05/11/2026;12,50`)
  are split on the separator used in the header.
- PDF: a row whose description contains column names, such as "MOBILE DATA
  CHARGES", is no longer mistaken for a table header.

## 0.2.1a1 (2026-12-06)

- SLH-DSA (FIPS 205) in the standard library (`memvo.pq.slhdsa`), all six
  SHAKE parameter sets, tested against NIST ACVP key generation, signing and
  verification vectors.
- `memvo seal` signs a SHA-256 Merkle root of every entry with
  SLH-DSA-SHAKE-128s. `memvo verify` checks a seal, optionally against the
  current vault, with no key and no extra package.
- `memvo prove ENTRY` writes one entry with its Merkle path and the seal, so
  a single row can be shown to someone without the rest of the vault.
- `memvo keys new|show`: a key pair for signing and for ML-KEM-768 + X25519
  key exchange. The secret key is encrypted with scrypt and AES-256-GCM.
- `memvo lock` / `unlock` encrypt the vault in place; `memvo backup` /
  `restore` write and read encrypted copies, also to someone else's public
  key. Files use AES-256-GCM with a key derived from both ML-KEM-768 and
  X25519.
- Optional extra `memvo[pq]` (`cryptography>=47`) for signing and
  encryption. The core package still has no dependencies.

## 0.2.0a1 (2026-11-22)

- PDF text layer reader (`memvo.importers.pdf_text`), standard library only:
  object streams, Flate/ASCIIHex/ASCII85 streams, simple and composite fonts
  with ToUnicode, form XObjects. Each printed line keeps its page and line
  number. Encrypted and scanned PDFs are reported, not read.
- `memvo import` reads text-based PDF statements. Rows are lines that start
  with a date and end with amounts; debit, credit and balance come from the
  column header above them, a DB/DR/CR marker, or the running balance.
  Text-only lines under a row (a reference, a second payee line) join it.
  Opening and closing balances are recognised; the closing one feeds
  `reconcile --expect statement`. Lines that start with a date but cannot be
  read are listed with their page and line.
- Receipts of PDF entries carry the `page` they were printed on, and
  `memvo audit` re-checks them against a fresh extraction of that page.
- Vault schema 3 adds the page column; older vaults are migrated on open.
- `memvo demo` also imports a made-up savings PDF and shows its receipt.

## 0.1.0a3 (2026-11-22)

- Listed in the official MCP Registry as `pro.memvo/memvo` (`server.json`).
- `ROADMAP.md`: what is planned next, and what is not planned.

## 0.1.0a2 (2026-11-22)

- `memvo demo`: a guided run on made-up statements in a throwaway folder,
  ending with `audit` catching an edited source line.
- Fix: on Python 3.10 a CSV file containing NUL bytes crashed the import with
  `_csv.Error`. Such files are now rejected on every Python version with the
  line of the first NUL byte. Found by the new robustness tests.
- Tests: the suite now blocks all network access, and new robustness tests
  feed the CSV and OFX readers random and malformed input.
- Docs: `docs/threat-model.md` and `docs/mcp.md`; `CONTRIBUTING.md` and issue
  templates.
- CI: GitHub Actions pinned to commit SHAs, least-privilege permissions,
  CodeQL, OpenSSF Scorecard and Dependabot.
- The memvo.pro website moved out of this repository; it was never part of
  the package.

## 0.1.0a1 (2026-11-22)

First pre-release on PyPI. Pre-alpha: the vault schema may still change.

- CSV import with header detection, sniffed separators, day/month order decided
  per file, multi-line records.
- Vault in one SQLite file: accounts, periods, verbatim entries, source hashes.
- `search` with full-text matching; every hit carries a receipt.
- `audit` re-hashes sources and checks each row against the file.
- `reconcile` checks running balances and an expected balance.
- OFX/QFX import (SGML and XML), bank transaction ids, statement ledger balance,
  `reconcile --expect statement`, Windows-1252 fallback, vault schema 2 with
  automatic migration from 1.
- `memvo mcp`: read-only MCP server on stdio with seven tools; results carry receipts.
