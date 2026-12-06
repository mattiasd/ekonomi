"""Bank Norwegian credit card: xlsx export from the web bank.

Columns: TransactionDate, Text, Type, Currency Amount, Currency Rate, Currency,
Amount, Merchant Area, Merchant Category, BookDate, ValueDate.
Types: Kjøp, CreditVoucher (refund), Innbetaling (payment), Rente (interest),
Reservert (pending - skipped, it comes back as Kjøp in a later export).
"""

import datetime

import beangulp
import openpyxl

import rules
from importers.common import LedgerOnlyDedup, categorise, categorise_mcc, make_txn

HEADER = ("TransactionDate", "Text", "Type", "Currency Amount")


class Importer(LedgerOnlyDedup, beangulp.Importer):
    def __init__(self, account: str):
        self._account = account

    @property
    def name(self):
        return "banknorwegian"

    def identify(self, filepath):
        if not filepath.lower().endswith(".xlsx"):
            return False
        try:
            ws = openpyxl.load_workbook(filepath, read_only=True).active
            first = next(ws.iter_rows(max_row=1, values_only=True))
        except Exception:
            return False
        return tuple(first[:4]) == HEADER

    def account(self, filepath):
        return self._account

    def extract(self, filepath, existing):
        ws = openpyxl.load_workbook(filepath, read_only=True).active
        entries = []
        for lineno, r in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            tdate, text, typ, cur_amt, rate, cur, amount, area, mcc, bookdate, _ = r[:11]
            if typ == "Reservert" or amount is None:
                continue
            text = (text or "").strip()
            mcc = (mcc or "").strip()
            date = tdate.date() if isinstance(tdate, datetime.datetime) else tdate
            if typ == "CreditVoucher" and isinstance(bookdate, datetime.datetime):
                date = bookdate.date()  # refunds: use the date they hit the card
            amount = rules.D(amount)

            if typ == "Innbetaling":
                category, matched = rules.TRANSFER, True
            elif typ == "Rente":
                category, matched = "Expenses:Gebyrer:Kredittkortrenter", True
            else:
                category, matched = categorise(text, "", None)  # refunds offset the expense
                if not matched and (by_mcc := categorise_mcc(mcc)):
                    category, matched = by_mcc, True
            narration = text
            if cur and cur != "NOK":
                narration = f"{text} ({cur_amt} {cur})"
            entries.append(make_txn(
                filepath, lineno, date, self._account, amount, text, narration,
                other_account=category, matched=matched,
                meta_extra={"mcc": mcc, "sted": (area or "").strip()}))
        return entries
