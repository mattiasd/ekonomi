#!/usr/bin/env python3
"""Import bank/card exports with beangulp.

Typical use (new exports dropped in inbox/):

    python import.py extract inbox/ -e main.beancount >> ledger/import.beancount
    python import.py archive inbox/ -o documents/     # file the originals
    bean-check main.beancount && fava main.beancount

`-e main.beancount` makes beangulp mark lines already in the ledger as
duplicates (commented out), so overlapping exports are safe.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import beangulp  # noqa: E402

from importers import banknorwegian, sparebank1, trumf  # noqa: E402

importers = [
    sparebank1.Importer("3905 17 82678", "Assets:SB1:Lonnskonto"),
    sparebank1.Importer("3905 27 55666", "Assets:SB1:Felleskonto"),
    sparebank1.Importer("3905 17 79782", "Liabilities:SB1:Boligkreditt"),
    sparebank1.Importer("3905 17 82643", "Assets:SB1:Boligkreditt-trekk"),
    banknorwegian.Importer("Liabilities:Kort:BankNorwegian"),
    trumf.Importer("Liabilities:Kort:Trumf"),
]

if __name__ == "__main__":
    beangulp.Ingest(importers)()
