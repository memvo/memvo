"""Statements in the eight languages names.py knows, through both readers."""

from decimal import Decimal

import pytest
from pdfgen import make_pdf

from memvo.importers.csv_rows import ColumnMap, read_csv
from memvo.importers.names import COLUMNS, CLOSING, DIRECTION, OPENING, fold
from memvo.importers.pdf_rows import read_pdf_pages
from memvo.importers.pdf_text import extract

# date, description, debit, credit, balance, opening line, closing line
WORDS = {
    "de": ("Buchungstag", "Verwendungszweck", "Soll", "Haben", "Kontostand", "Alter Saldo", "Neuer Saldo"),
    "en": ("Date", "Description", "Debit", "Credit", "Balance", "Opening balance", "Closing balance"),
    "es": ("Fecha", "Concepto", "Cargo", "Abono", "Saldo", "Saldo anterior", "Saldo final"),
    "fr": ("Date", "Libellé", "Débit", "Crédit", "Solde", "Ancien solde", "Nouveau solde"),
    "id": ("Tanggal", "Keterangan", "Debet", "Kredit", "Saldo", "Saldo awal", "Saldo akhir"),
    "it": ("Data", "Descrizione", "Dare", "Avere", "Saldo", "Saldo iniziale", "Saldo finale"),
    "nl": ("Datum", "Omschrijving", "Af", "Bij", "Saldo", "Beginsaldo", "Eindsaldo"),
    "pt": ("Data", "Descrição", "Débito", "Crédito", "Saldo", "Saldo inicial", "Saldo final"),
}
AMOUNT = {"de": "Betrag", "en": "Amount", "es": "Importe", "fr": "Montant", "id": "Jumlah", "it": "Importo", "nl": "Bedrag", "pt": "Valor"}


@pytest.mark.parametrize("lang", sorted(WORDS))
def test_csv_debit_credit_columns(lang):
    day, text, debit, credit, balance, *_ = WORDS[lang]
    res = read_csv(f"{day};{text};{debit};{credit};{balance}\n05/11/2026;RENT;1.450,00;;550,00\n06/11/2026;PAY;;2.000,00;2.550,00\n")
    assert res.skipped == []
    assert [r.amount for r in res.rows] == [Decimal("-1450.00"), Decimal("2000.00")]
    assert [r.balance for r in res.rows] == [Decimal("550.00"), Decimal("2550.00")]
    assert [r.description for r in res.rows] == ["RENT", "PAY"]
    assert res.rows[0].when.isoformat() == "2026-11-05"


@pytest.mark.parametrize("lang", sorted(AMOUNT))
def test_csv_signed_amount_column(lang):
    day = WORDS[lang][0]
    res = read_csv(f"{day};{AMOUNT[lang]}\n05/11/2026;-12,50\n")
    assert [r.amount for r in res.rows] == [Decimal("-12.50")]


@pytest.mark.parametrize("lang", sorted(WORDS))
def test_pdf_columns_and_balances(lang):
    day, text, debit, credit, balance, opening, closing = WORDS[lang]
    page = [
        (40, 800, "ACME BANK 01/11/2026 - 30/11/2026"),
        (40, 760, day), (100, 760, text), (330, 760, debit), (400, 760, credit), (480, 760, balance),
        (100, 745, opening), (480, 745, "2.000,00"),
        (40, 730, "05/11/2026"), (100, 730, "RENT"), (330, 730, "1.450,00"), (480, 730, "550,00"),
        (40, 715, "06/11/2026"), (100, 715, "PAY"), (400, 715, "2.000,00"), (480, 715, "2.550,00"),
        (100, 700, closing), (480, 700, "2.550,00"),
    ]
    res = read_pdf_pages(extract(make_pdf([page])))
    assert res.skipped == []
    assert [r.amount for r in res.rows] == [Decimal("-1450.00"), Decimal("2000.00")]
    assert (res.opening_balance, res.ledger_balance) == (Decimal("2000.00"), Decimal("2550.00"))


def test_names_are_stored_folded():
    for names in (*COLUMNS.values(), DIRECTION, OPENING, CLOSING):
        assert all(n == fold(n) for n in names)
        assert len(set(names)) == len(names)


@pytest.mark.parametrize("head", ["Datum;Naam;Af Bij;Bedrag", "Buchungstag;Betrag;Soll/Haben"])
def test_unsigned_amount_with_a_direction_column_is_refused(head):
    with pytest.raises(ValueError, match="direction of each amount"):
        read_csv(head + "\n" + "05/11/2026;12,50;12,50;12,50\n" * 3)
    cols = head.split(";")
    amount = next(c for c in cols if c.startswith("Be"))
    assert ColumnMap.detect(cols, {"amount": amount}).amount == amount


def test_pdf_short_dates_with_a_trailing_dot_and_foreign_months():
    german = [
        (40, 800, "Kontoauszug 30.11.2026"),
        (40, 760, "05.11."), (100, 760, "MIETE"), (300, 760, "-1.450,00"),
    ]
    portuguese = [
        (40, 800, "ACME BANK 31/10/2026"), (40, 780, "Data"), (100, 780, "Valor"),
        (40, 760, "05 OUT"), (100, 760, "-12,50"),
    ]
    assert read_pdf_pages(extract(make_pdf([german]))).rows[0].when.isoformat() == "2026-11-05"
    assert read_pdf_pages(extract(make_pdf([portuguese]))).rows[0].when.isoformat() == "2026-10-05"


def test_pdf_english_words_are_not_read_as_dates_or_headers():
    page = [
        (40, 800, "Statement 30 Nov 2026"),
        (40, 780, "Date"), (330, 780, "Debit"), (400, 780, "Credit"),
        (40, 760, "05/11/2026"), (100, 760, "MOBILE DATA CHARGES"), (330, 760, "12.00"),
        (40, 745, "2 OUT OF NETWORK FEES"), (330, 745, "5.00"),
        (40, 730, "06/11/2026"), (100, 730, "REFUND"), (400, 730, "3.00"),
    ]
    res = read_pdf_pages(extract(make_pdf([page])))
    assert [(r.description, r.amount) for r in res.rows] == [("MOBILE DATA CHARGES", Decimal("-12.00")), ("REFUND", Decimal("3.00"))]
