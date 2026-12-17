# Any bank with an ofxstatement plugin

[ofxstatement](https://github.com/kedder/ofxstatement) is an open-source tool
that turns a bank's own export into OFX. Each bank has its own plugin.
Memvo reads OFX, so any bank that has a plugin can go into the vault:

```text
bank export  →  ofxstatement convert  →  statement.ofx  →  memvo import
```

ofxstatement is a separate project under the GPL. It is not part of Memvo and
Memvo does not depend on it.

Tested with ofxstatement 0.9.4 and Memvo 0.2.3a1 on made-up statements,
using the small plugin at the end of this page. No plugin for a specific bank
has been tested yet. If yours works, or does not, please
[open an issue](https://github.com/memvo/memvo/issues/new?template=statement-format.yml).

## 1. Install ofxstatement and the plugin for your bank

Find your bank in the
[list of known plugins](https://github.com/kedder/ofxstatement#known-plugins),
then install both into the same environment:

```text
pip install ofxstatement ofxstatement-<your-bank>
ofxstatement list-plugins
```

`list-plugins` prints the name to pass to `-t`. Some plugins need settings,
such as an account number or a currency. `ofxstatement edit-config` opens the
file where they go; the plugin's README says which keys it reads.

## 2. Convert the bank's export

```text
$ ofxstatement convert -t <plugin> statement.csv statement.ofx
INFO: Conversion completed: (3 lines, 0 invest-lines) statement.csv
```

Keep `statement.ofx` where it is. `memvo audit` checks every entry against
this file later, so it is the source the receipts point to.

## 3. Import it into Memvo

```text
$ memvo import statement.ofx --account checking
checking: 3 entries added from statement.ofx (ofx)
source sha256 b99bb5abd6940676…
statement balance 3,355.80 as of 2026-11-28
```

Each `<STMTTRN>` block becomes one entry, stored as written, and its `FITID`
is kept as the bank reference. Importing the same file again adds nothing:

```text
$ memvo import statement.ofx --account checking
checking: file already imported (3 entries), nothing added
```

## 4. Check the balance

The ledger balance in the file is what the bank says the account held at the
end. OFX 1.x does not carry the opening balance, so pass it yourself when the
vault does not start at the account's first transaction:

```text
$ memvo reconcile --account checking --expect statement --opening 2000.00
as of 2026-11-28: entries add up to 3,355.80, statement says 3,355.80, difference 0.00
```

Without `--opening`, the difference is the opening balance. Whether the file
has a ledger balance at all depends on the plugin: one that sets no closing
balance gives `--expect statement` nothing to compare with.

## 5. Audit

```text
$ memvo audit
[ok] statement.ofx: 3 entries
All entries match their sources.
```

If the OFX file is edited after the import, the same command prints
`[CHANGED] statement.ofx` and exits with 2.

## Things that depend on the plugin

- **Signs.** Money out should be negative in the OFX. If a plugin writes every
  amount as positive, the balance check above shows it at once.
- **FITID.** Memvo keeps it as the bank reference. A plugin that builds it
  from the date and amount, like the example below, gives two equal payments
  on one day the same reference. Memvo still stores both. When two imported
  files overlap, `memvo audit` lists entries with the same account, day,
  amount and text in both as possible duplicates.
- **Investment lines.** ofxstatement can write investment transactions
  (`invest-lines`). Memvo reads `<STMTTRN>` blocks only, so buys and sells
  are not imported.

## No plugin for your bank?

Try the CSV export directly first: `memvo import` reads most bank CSV files on
its own, with `--map role=Column` when it guesses a column wrong.

If you would rather write a plugin, this is the one used for the test above.
It reads `date,description,amount` rows and sets an opening balance of
2,000.00 so the file has a ledger balance. The
[ofxstatement-sample](https://github.com/kedder/ofxstatement-sample) project
explains the full plugin API.

```python
# src/ofxstatement_example/__init__.py
from decimal import Decimal

from ofxstatement.parser import CsvStatementParser
from ofxstatement.plugin import Plugin


class ExampleParser(CsvStatementParser):
    date_format = "%Y-%m-%d"
    mappings = {"date": 0, "memo": 1, "amount": 2}

    def parse(self):
        statement = super().parse()
        statement.start_balance = Decimal("2000.00")
        statement.end_balance = statement.start_balance + sum(line.amount for line in statement.lines)
        statement.start_date = min(line.date for line in statement.lines)
        statement.end_date = max(line.date for line in statement.lines)
        return statement

    def split_records(self):
        rows = super().split_records()
        next(rows)  # skip the header row
        return rows

    def parse_record(self, line):
        line = super().parse_record(line)
        line.id = f"{line.date:%Y%m%d}-{abs(line.amount)}"
        return line


class ExamplePlugin(Plugin):
    def get_parser(self, filename):
        parser = ExampleParser(open(filename, encoding="utf-8"))
        parser.statement.account_id = self.settings.get("account", "000123")
        parser.statement.currency = self.settings.get("currency", "EUR")
        parser.statement.bank_id = "EXAMPLE"
        return parser
```

```toml
# pyproject.toml
[project]
name = "ofxstatement-example"
version = "0.1"
dependencies = ["ofxstatement"]

[project.entry-points."ofxstatement"]
example = "ofxstatement_example:ExamplePlugin"
```

`pip install -e .` in that folder, and `ofxstatement list-plugins` shows
`example`.
