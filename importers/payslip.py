"""Ametra payslips (DNB Regnskap "Lønnsavregning" PDF, decrypted).

Each payslip becomes one transaction on the payment date that splits the net
pay into salary components, tax and reimbursements:

    Assets:Lonn-clearing                  47444.98   (net pay)
    Income:Lonn:Ametra:Fastlonn          -40675.00
    Income:Lonn:Ametra:Provisjon         -16643.00
    Income:Lonn:Ametra:Diett-bil           -1076.40
    Income:Lonn:Ametra:Tillegg             -1400.00
    Expenses:Jobbutlegg:Refusjon           -6737.58
    Expenses:Skatt:Forskuddstrekk          19087.00

The salary deposit in the bank is matched to it by postprocess.py (same net
amount, within a few days) and booked against Assets:Lonn-clearing, so that
account is 0 when every payment has its payslip. Lines marked '*' (benefits
in kind, not paid out) are skipped. Only decrypted files are read: unlock
them with qpdf first (see README).
"""

import datetime
import re
from decimal import Decimal

import beangulp
import pdfplumber
from beancount.core import data
from beancount.core.amount import Amount

from importers.common import LedgerOnlyDedup, CURRENCY, parse_date

CLEARING = "Assets:Lonn-clearing"
NUM = r"[−-]?\d[\d  ]*,\d\d"
LINE_RE = re.compile(rf"^(\d{{1,4}})\s+(\d\d\.\d\d\.\d{{4}})\s+(\d\d\.\d\d\.\d{{4}})\s+(.+?)\s+"
                     rf"({NUM})\s+({NUM})\s+({NUM})(\s*\*)?$")
SUMMARY_RE = re.compile(rf"^(\d\d\.\d\d\.\d{{4}})\s+({NUM})\s+({NUM})\s+({NUM})$")
TITLE_RE = re.compile(r"Lønnsavregning:\s+(.+)$")

# Wage-type code -> account. Unknown codes go to Income:Lonn:Ametra:Annet.
CODES = {
    "1": "Income:Lonn:Ametra:Fastlonn",       # månedslønn, trekk i lønn for ferie
    "20": "Income:Lonn:Ametra:Bonus",
    "35": "Income:Lonn:Ametra:Provisjon",
    "50": "Income:Lonn:Ametra:Feriepenger",
    "301": "Income:Lonn:Ametra:Diett-bil",     # bilgodtgjørelse
    "306": "Income:Lonn:Ametra:Diett-bil",     # trekkpliktig bilgodtgjørelse
    "382": "Income:Lonn:Ametra:Diett-bil",     # diett m/overnatting
    "385": "Income:Lonn:Ametra:Diett-bil",     # skattepliktig diett
    "430": "Expenses:Jobbutlegg:Refusjon",     # reiseregning / utlegg etter bilag
    "889": "Income:Lonn:Ametra:Tillegg",       # kommunikasjonstillegg
    "601": "Expenses:Skatt:Forskuddstrekk",    # tabelltrekk
    "602": "Expenses:Skatt:Forskuddstrekk",    # prosenttrekk
    "610": "Expenses:Skatt:Forskuddstrekk",    # ekstra skattetrekk
}


def num(text):
    return Decimal(re.sub(r"[\s ]", "", text).replace("−", "-").replace(",", "."))


def _text(filepath):
    with pdfplumber.open(filepath) as pdf:
        return "\n".join(p.extract_text() or "" for p in pdf.pages)


def parse(filepath):
    text = _text(filepath)
    lines, paydate, net, title = [], None, None, None
    for raw in text.splitlines():
        line = raw.strip()
        if m := TITLE_RE.search(line):
            title = m.group(1).strip()
        elif m := LINE_RE.match(line):
            code, _f, _t, label, _qty, _rate, amount, star = m.groups()
            if not star:
                lines.append((code, label.strip(), num(amount)))
        elif m := SUMMARY_RE.match(line):
            paydate, net = parse_date(m.group(1)), num(m.group(4))
    return title, paydate, net, lines


class Importer(LedgerOnlyDedup, beangulp.Importer):
    @property
    def name(self):
        return "payslip.ametra"

    def identify(self, filepath):
        if not filepath.lower().endswith(".pdf"):
            return False
        try:
            text = _text(filepath)
        except Exception:
            return False  # still encrypted
        return "Lønnsavregning" in text and "AMETRA" in text

    def account(self, filepath):
        return CLEARING

    def date(self, filepath):
        return parse(filepath)[1]

    def extract(self, filepath, existing):
        title, paydate, net, lines = parse(filepath)
        total = sum((a for _, _, a in lines), Decimal(0))
        if paydate is None or total != net:
            raise ValueError(f"{filepath}: lines sum to {total}, payslip says net {net}")
        sums = {}
        for code, label, amount in lines:
            acct = CODES.get(code, "Income:Lonn:Ametra:Annet")
            sums[acct] = sums.get(acct, Decimal(0)) + amount
        postings = [data.Posting(CLEARING, Amount(net, CURRENCY), None, None, None, None)]
        for acct, amount in sums.items():
            # Income and reimbursement lines are credits, tax is a debit.
            postings.append(data.Posting(acct, Amount(-amount, CURRENCY),
                                         None, None, None, None))
        meta = data.new_metadata(filepath, 0)
        meta["lonnsslipp"] = title
        return [data.Transaction(meta, paydate, "*", "AMETRA AS", f"Lønn: {title}",
                                 data.EMPTY_SET, data.EMPTY_SET, postings)]
