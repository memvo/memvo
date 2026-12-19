# Threat model

Memvo holds personal financial records, so this page says plainly what it
protects, what it does not, and how to check each claim yourself.

## What Memvo stores, and where

| Data | Where | Format |
|---|---|---|
| Transactions, verbatim | `~/.memvo/vault.db` (or `$MEMVO_HOME/vault.db`) | SQLite |
| Path and SHA-256 of each imported file | same file | SQLite |
| The statement files themselves | wherever you keep them; Memvo only reads them | untouched |
| Your key pair, if you made one | `keys/memvo.pub`, `keys/memvo.key` next to the vault | JSON; the secret part encrypted |
| Seals | `seals/` next to the vault | JSON, signed |
| A locked vault | `vault.db.mvx` | encrypted |

Nothing else is written. There is no config file, cache, log or telemetry.

## Claims and how to verify them

| Claim | How to check |
|---|---|
| No network access | `grep -rE "socket\|urllib\|http" src/` finds nothing. The test suite blocks every socket call (`tests/conftest.py`), so any network use fails CI. |
| No dependencies at run time | `dependencies = []` in `pyproject.toml`. Only the Python standard library is imported. Signing and encryption use the optional `memvo[pq]` extra (`cryptography`); checking a seal does not. |
| Seals use a post-quantum signature | `src/memvo/pq/slhdsa.py` implements SLH-DSA (FIPS 205). `tests/test_pq.py` checks it against NIST ACVP vectors (`tests/fixtures/slhdsa_acvp.json`). |
| Encrypted files need both ML-KEM-768 and X25519 broken | `src/memvo/pq/box.py`: the AES-256-GCM key is SHA3-256 over both shared secrets and both ciphertexts. |
| A proof shows one entry only | A proof file holds that entry, its Merkle path (hashes of other subtrees) and the seal. Open one and read it. |
| Agents cannot change data | The MCP server exposes seven tools, all read-only (`src/memvo/mcp.py`). There is no import, edit or delete tool. |
| Stored rows match your files | `memvo audit` re-hashes each source file and compares every stored row with the bytes on disk. |
| Released packages come from this repository | PyPI releases are built and uploaded by `.github/workflows/publish.yml` through trusted publishing. No upload token exists. |

## In scope

- **Malformed or hostile statement files.** CSV and OFX are parsed with the
  standard library and regular expressions; there is no XML entity
  expansion, `eval` or shell call. Bad rows are skipped and reported with
  their line number. `tests/test_robustness.py` feeds the readers random
  input on every CI run.
- **Text written by strangers.** Anyone can send a token with any name to a
  public address. Wallet tokens are imported by contract address only, the
  rest of the file is left out, and control characters are not printed to the
  terminal (`tests/test_wallet.py`).
- **Malformed or hostile PDF files.** The PDF reader
  (`src/memvo/importers/pdf_text.py`) only decodes text: it never runs
  JavaScript, opens embedded files or follows links, and object references
  and form nesting are depth-limited. `tests/test_pdf_text.py` imports
  randomly damaged PDFs on every CI run; they either read or fail with a
  plain error.
- **SQL injection.** Every value reaches SQLite as a bound parameter. SQL
  text is assembled only from fixed fragments in `vault.py`, never from
  input.
- **An agent asking for too much.** MCP tool inputs are validated against a
  JSON schema with `additionalProperties: false`, and results are capped
  (`limit` at most 100).

## Out of scope

- **Someone with access to your user account.** An unlocked vault is a
  plain SQLite file protected by file-system permissions only. `memvo lock`
  encrypts it, but while it is unlocked it is readable, and removing the
  plain file does not wipe it from disk. Use full-disk encryption as well.
- **Side channels while signing.** The SLH-DSA code is plain Python and not
  constant-time. It is meant for a key on your own machine. ML-KEM, X25519
  and AES-GCM come from OpenSSL through `cryptography`.
- **An independent audit.** The SLH-DSA code passes NIST's test vectors.
  The ML-KEM and X25519 combiner is Memvo's own, built the way X-Wing is
  (one SHA3-256 over both shared secrets and the ciphertexts), not X-Wing
  itself. No third party has reviewed either.
- **A forgotten passphrase.** There is no recovery. Locked vaults and
  backups made to that key stay closed.
- **What an agent does with an answer.** Memvo returns rows with receipts;
  the MCP client decides where that text goes. A cloud-hosted model will
  receive whatever the tools return.
- **Correctness of the bank's own export.** Memvo reports what the file says.
  `memvo reconcile` catches broken running balances but cannot know about a
  transaction the bank left out.

## Reporting

See [SECURITY.md](../SECURITY.md).
