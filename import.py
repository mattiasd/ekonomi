#!/usr/bin/env python3
"""Import bank/card exports with beangulp.

Typical use (new exports dropped in inbox/):

    python import.py extract inbox/ -e main.beancount >> ledger/import-$(date +%F).beancount
    python import.py archive inbox/ -o documents/     # file the originals
    bean-check main.beancount && fava main.beancount

`-e main.beancount` makes beangulp mark lines already in the ledger as
duplicates (commented out), so overlapping exports are safe.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import beangulp  # noqa: E402

import postprocess  # noqa: E402
import rules  # noqa: E402
from importers import banknorwegian, payslip, sbm, trumf  # noqa: E402

KIDS = {  # account number -> name used in Expenses:Barn:<name>
    "39051891167": "Iver", "39052030653": "Iver",
    "39051891191": "Linus", "39052030742": "Linus",
    "39052289339": "Live", "39053596502": "Live",
}

importers = [
    sbm.Importer(no, acct,
                 expense_account=f"Expenses:Barn:{KIDS[no]}" if no in KIDS else None,
                 income_account="Income:Barn:Gaver-inntekter" if no in KIDS else None)
    for no, acct in rules.OWN.items()
] + [
    banknorwegian.Importer("Liabilities:Kort:BankNorwegian"),
    trumf.Importer("Liabilities:Kort:Trumf"),
    payslip.Importer(),
]

if __name__ == "__main__":
    beangulp.Ingest(importers, hooks=[postprocess.hook])()
