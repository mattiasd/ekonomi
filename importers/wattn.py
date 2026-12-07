"""Wattn electricity invoices (PDF): split each bill per metering point.

One Wattn bill covers both Trysethaugen 32 (home) and Resvegen 48B (hytta).
The invoice lists, per metering point, a "Straum" and a "Nettleige" section
that each end in "Sum (Herav mva. ...) <amount>", plus "Smarte tenester"
(smart charging at home). postprocess.py finds the bank payment with the same
total near the due date and splits it with these amounts.

Not a beangulp importer: the invoices produce no transactions of their own.
"""

import re
from decimal import Decimal
from pathlib import Path

import pdfplumber

from importers.common import parse_date

NUM = r"-?\d[\d  ]*,\d\d"
SUM_RE = re.compile(rf"^Sum \(Herav mva\. [\d  ,]+\)\s+({NUM})$")
DUE_RE = re.compile(r"Forfallsdato:\s+(\d\d\.\d\d\.\d{4})")

HOME = "Expenses:Bolig:Strom"
CABIN = "Expenses:Hytte:Strom"
FEES = "Expenses:Gebyrer:Bank"


def num(text):
    return Decimal(re.sub(r"[\s ]", "", text).replace(",", "."))


def parse(filepath):
    """Return (due_date, total, {account: amount})."""
    with pdfplumber.open(filepath) as pdf:
        text = "\n".join(p.extract_text() or "" for p in pdf.pages)
    due = parse_date(DUE_RE.search(text).group(1))
    total, parts, current, in_spec = None, {}, HOME, False
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("FAKTURASPESIFIKASJON"):
            in_spec = True
        elif line.startswith("Anl. adr."):
            current = CABIN if "Resvegen" in line else HOME
        elif line.startswith(("Smarte tenester", "Smarte tjenester")) and in_spec:
            current = HOME
        elif m := SUM_RE.match(line):
            amount = num(m.group(1))
            if not in_spec:
                total = amount  # the overview total on page 1
            else:
                parts[current] = parts.get(current, Decimal(0)) + amount
    if total is None:
        raise ValueError(f"{filepath}: no total found")
    rest = total - sum(parts.values())
    if rest and abs(rest) <= Decimal("0.05"):
        parts[HOME] += rest  # øreavrunding
    elif rest:
        # Overview-only lines such as "Forseinkingsrente" (late-payment interest)
        if not re.search(r"Forseinkingsrente|Forsinkelsesrente|Purregebyr|Gebyr", text) or abs(rest) > 200:
            raise ValueError(f"{filepath}: parts {parts} don't add up to total {total}")
        parts[FEES] = rest
    return due, total, parts


def load_all(folder=Path(__file__).parent.parent / "inbox" / "wattn"):
    return [parse(str(p)) for p in sorted(folder.glob("*.pdf"))]
