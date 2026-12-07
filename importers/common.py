"""Shared helpers: amount parsing, categorisation and transaction building."""

import datetime
import re
from decimal import Decimal

from beancount.core import data
from beancount.core.amount import Amount

import rules

CURRENCY = "NOK"
UNCATEGORISED = "Expenses:Ukategorisert"


def parse_no_amount(text: str) -> Decimal:
    """'-1.234,56' or '-1234.56' -> Decimal('-1234.56')."""
    text = text.strip().replace(" ", "").replace(" ", "")
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    return Decimal(text)


def parse_date(text: str) -> datetime.date:
    text = text.strip()
    for fmt in ("%d.%m.%Y", "%d.%m.%y", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"Unknown date format: {text!r}")


def digits(text: str) -> str:
    return re.sub(r"\D", "", text or "")


def categorise(text: str, counter_account_no: str = "", amount: Decimal | None = None):
    """Return (account, matched) for a transaction description.

    1. Counterparty bank account number (own accounts, children, partner).
    2. Regex rules in rules.RULES, first match wins.
    3. Fallback: Expenses:Ukategorisert (flagged '!').
    """
    acct = rules.ACCOUNT_NUMBERS.get(digits(counter_account_no))
    if acct:
        # Some account-number rules depend on the message text.
        if isinstance(acct, dict):
            for pattern, target in acct.items():
                if pattern == "*" or re.search(pattern, text, re.I):
                    return target, True
        else:
            return acct, True
    if amount is not None:
        for pattern, lo, hi, target in rules.AMOUNT_RULES:
            if lo <= abs(amount) <= hi and re.search(pattern, text, re.I):
                return target, True
    for pattern, target in rules.RULES:
        if re.search(pattern, text, re.I):
            return target, True
    if amount is not None and amount > 0:
        for pattern, target in rules.INCOME_RULES:
            if re.search(pattern, text, re.I):
                return target, True
        return "Income:Ukategorisert", False
    return UNCATEGORISED, False


def categorise_mcc(mcc: str):
    for pattern, target in rules.MCC:
        if re.search(pattern, mcc or "", re.I):
            return target
    return None


def make_txn(filepath, lineno, date, account, amount, payee, narration,
             other_account=None, matched=True, meta_extra=None, link=None):
    """Two-legged transaction: `account` gets `amount`, the category gets the rest."""
    meta = data.new_metadata(filepath, lineno)
    if meta_extra:
        meta.update({k: v for k, v in meta_extra.items() if v})
    flag = "*" if matched else "!"
    if clean(narration) == clean(payee):
        narration = ""
    postings = [
        data.Posting(account, Amount(amount, CURRENCY), None, None, None, None),
        data.Posting(other_account, None, None, None, None, None),
    ]
    return data.Transaction(meta, date, flag, clean(payee), clean(narration) or "",
                            data.EMPTY_SET, data.EMPTY_SET, postings)


def clean(text):
    if text is None:
        return None
    text = re.sub(r"\s+", " ", str(text)).strip()
    return text or None


class LedgerOnlyDedup:
    """Mixin: only treat a line as a duplicate if it is already in the ledger
    passed with -e. beangulp otherwise also compares against the other files
    of the same run, and two genuine identical purchases (two train tickets,
    the same shop on the same day) in different statements get dropped."""

    def deduplicate(self, entries, existing):
        ledger = [e for e in existing
                  if str(e.meta.get("filename", "")).endswith(".beancount")]
        super().deduplicate(entries, ledger)
