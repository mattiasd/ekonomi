"""Trumf Kredittkort (NorgesGruppen Finans) monthly invoice PDF.

Every invoice lists the previous balance, all booked transactions for every
card on the account (main card + family cards) and the new balance. The
importer emits the transactions plus a `balance` assertion for the new
balance, so `bean-check` proves nothing was lost or double-counted.

Purchases made through Curve show up here as 'CRV*<merchant> CRV*'; the Curve
CSV export is therefore not imported separately (it would double count).
"""

import datetime
import re

import beangulp
import pdfplumber
from beancount.core import data
from beancount.core.amount import Amount

import rules
from importers.common import LedgerOnlyDedup, CURRENCY, categorise, make_txn, parse_date, parse_no_amount

NUM = r"-?[\d.]+,\d\d"
TXN_RE = re.compile(
    rf"^(\d\d\.\d\d\.\d\d) (\d\d\.\d\d\.\d\d) (.+?) (?:([\d.]+,\d+) )?([A-Z]{{3}}) ({NUM}) ({NUM})$")
PAY_RE = re.compile(rf"^(\d\d\.\d\d\.\d\d) (\d\d\.\d\d\.\d\d) Innbetaling ({NUM})$")
CARD_RE = re.compile(r"^Kortnummer (\S+)")
PREV_RE = re.compile(rf"Totalt skyldig beløp forrige periode ({NUM})")
NEW_RE = re.compile(rf"Nytt skyldig beløp ({NUM})")
INVDATE_RE = re.compile(r"Fakturadato\s+(\d\d\.\d\d\.\d\d)")


def _pages(filepath):
    with pdfplumber.open(filepath) as pdf:
        return [p.extract_text() or "" for p in pdf.pages]


def parse(filepath):
    pages = _pages(filepath)
    full = "\n".join(pages)
    inv_date = parse_date(INVDATE_RE.search(full).group(1))
    prev = parse_no_amount(PREV_RE.search(full).group(1))
    new = parse_no_amount(NEW_RE.search(full).group(1))
    txns, card = [], "hovedkort"
    for page in pages[1:]:  # page 1 is the payment slip / summary
        for lineno, line in enumerate(page.splitlines(), start=1):
            line = line.strip()
            if m := CARD_RE.match(line):
                card = m.group(1)
            elif m := PAY_RE.match(line):
                txns.append(dict(book=parse_date(m.group(1)), buy=parse_date(m.group(2)),
                                 text="Innbetaling", amount=parse_no_amount(m.group(3)),
                                 card=card, fx=None, lineno=lineno))
            elif m := TXN_RE.match(line):
                book, buy, text, _rate, cur, amt, nok = m.groups()
                fx = f"{amt} {cur}" if cur != "NOK" else None
                txns.append(dict(book=parse_date(book), buy=parse_date(buy), text=text,
                                 amount=parse_no_amount(nok), card=card, fx=fx, lineno=lineno))
    return inv_date, prev, new, txns


class Importer(LedgerOnlyDedup, beangulp.Importer):
    def __init__(self, account: str):
        self._account = account

    @property
    def name(self):
        return "trumf"

    def identify(self, filepath):
        if not filepath.lower().endswith(".pdf"):
            return False
        try:
            first = _pages(filepath)[0]
        except Exception:
            return False
        return "NorgesGruppen Finans" in first and "Fakturadato" in first

    def account(self, filepath):
        return self._account

    def date(self, filepath):
        return parse(filepath)[0]

    def filename(self, filepath):
        return f"trumf-faktura-{parse(filepath)[0]:%Y-%m}.pdf"

    def extract(self, filepath, existing):
        inv_date, prev, new, txns = parse(filepath)
        total = sum((t["amount"] for t in txns), prev)
        if total != new:
            raise ValueError(f"{filepath}: transactions sum to {total}, invoice says {new}")
        entries = []
        for t in txns:
            text = t["text"]
            merchant = re.sub(r"^CRV\*|\s*CRV\*$", "", text).strip()
            if text == "Innbetaling":
                category, matched = rules.TRANSFER, True
            else:
                category, matched = categorise(merchant, "", None)
            narration = merchant + (f" ({t['fx']})" if t["fx"] else "")
            meta = {"kjopsdato": str(t["buy"]), "kort": t["card"],
                    "curve": "ja" if text.startswith("CRV*") else None}
            entries.append(make_txn(filepath, t["lineno"], t["book"], self._account,
                                    t["amount"], merchant, narration,
                                    other_account=category, matched=matched,
                                    meta_extra=meta))
        bal_date = inv_date + datetime.timedelta(days=1)
        already = any(isinstance(e, data.Balance) and e.account == self._account
                      and e.date == bal_date for e in existing)
        if not already:
            meta = data.new_metadata(filepath, 0)
            entries.append(data.Balance(meta, bal_date, self._account,
                                        Amount(new, CURRENCY), None, None))
        return entries
