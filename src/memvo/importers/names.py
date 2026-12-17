"""Column, balance-line and direction names printed on bank statements.

One place for both readers, in English, Dutch, French, German, Indonesian,
Italian, Portuguese and Spanish. Every name is written folded: lower case, no
accents. fold() does the same to the text of a file, so "Libellé" and
"LIBELLE" are one name. Within a role the first name found in a header wins,
so booking dates come before value dates.

"Valuta" is left out on purpose: it is a value date on German and Italian
statements and a currency on Dutch ones.
"""

from __future__ import annotations

import unicodedata

COLUMNS: dict[str, tuple[str, ...]] = {
    "date": (
        "date", "posted", "posting date", "transaction date", "trans date", "booking date",
        "value date", "tanggal", "tgl", "time", "timestamp", "datetime", "completed date",
        "fecha", "fecha operacion", "fecha de operacion", "fecha contable",
        "data", "data mov.", "data movimento", "data lancamento", "data operazione", "data contabile",
        "datum", "buchungstag", "buchungsdatum", "boekdatum", "boekingsdatum", "transactiedatum",
        "date operation", "date d'operation", "date de l'operation", "date comptable",
        "fecha valor", "data valor", "data valuta", "valutadatum", "wertstellung", "rentedatum",
        "date valeur", "date de valeur",
    ),
    "amount": (
        "amount", "jumlah", "nominal", "value", "net amount", "total", "mutasi",
        "betrag", "bedrag", "montant", "importe", "monto", "importo", "valor", "montante",
    ),
    "debit": (
        "debit", "withdrawal", "withdrawals", "paid out", "money out", "out", "debet",
        "debito", "cargo", "cargos", "debe", "soll", "belastung", "lastschrift", "af",
        "dare", "addebito", "addebiti", "uscite",
    ),
    "credit": (
        "credit", "deposit", "deposits", "paid in", "money in", "in", "kredit",
        "credito", "abono", "abonos", "haber", "haben", "gutschrift", "bij",
        "avere", "accredito", "accrediti", "entrate",
    ),
    "description": (
        "description", "memo", "details", "narrative", "keterangan", "transaction",
        "reference", "remarks", "particulars", "type",
        "concepto", "descripcion", "descricao", "historico", "descrizione", "causale",
        "libelle", "verwendungszweck", "buchungstext", "beschreibung", "omschrijving", "mededelingen",
    ),
    "counterparty": (
        "payee", "merchant", "counterparty", "name", "beneficiary", "to", "from",
        "beneficiario", "beneficiaire", "empfanger", "zahlungsempfanger", "auftraggeber/empfanger",
        "begunstigde", "naam", "tegenpartij",
    ),
    "currency": ("currency", "ccy", "mata uang", "wahrung", "waehrung", "devise", "divisa", "moneda", "moeda", "munt"),
    "balance": (
        "balance", "running balance", "saldo", "closing balance", "kontostand", "solde", "saldo na mutatie",
    ),
}

# A column that says which way the money went while the amount itself has no
# sign. Reading the amount alone would turn every payment into income.
DIRECTION = frozenset({"af bij", "af/bij", "soll/haben", "s/h", "dare/avere", "debe/haber"})

OPENING = (
    "opening balance", "balance brought forward", "brought forward", "previous balance",
    "beginning balance", "starting balance", "balance b/f", "saldo awal",
    "saldo inicial", "saldo anterior", "saldo iniziale", "saldo precedente",
    "anfangssaldo", "alter saldo", "alter kontostand", "beginsaldo", "vorig saldo",
    "solde initial", "ancien solde", "solde precedent",
)
CLOSING = (
    "closing balance", "ending balance", "new balance", "balance carried forward",
    "carried forward", "balance c/f", "saldo akhir",
    "saldo final", "endsaldo", "neuer saldo", "neuer kontostand", "eindsaldo", "nieuw saldo",
    "solde final", "nouveau solde",
)


def fold(text: str) -> str:
    """Lower case, accents removed, runs of spaces collapsed."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return " ".join(plain.replace("’", "'").casefold().split())
