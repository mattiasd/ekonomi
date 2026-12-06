"""SpareBank 1 nettbank CSV export (semicolon separated, latin-1).

Header: Utført dato;Bokført dato;Rentedato;Beskrivelse;Type;Undertype;Fra konto;
Avsender;Til konto;Mottakernavn;Beløp inn;Beløp ut;Valuta;Status;Melding/KID/Fakt.nr

Only rows with Status 'Bokført' are imported; 'Bekreftet' rows are scheduled /
not yet booked and will show up booked in a later export.
"""

import collections
import csv
import io

import beangulp

import rules

from importers.common import categorise, digits, make_txn, parse_date, parse_no_amount

HEADER_START = "Utført dato;Bokført dato;Rentedato;Beskrivelse"


def _read(filepath):
    with open(filepath, "rb") as f:
        raw = f.read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    return text.lstrip("﻿")


class Importer(beangulp.Importer):
    """One instance per bank account, keyed by account number."""

    def __init__(self, account_no: str, account: str):
        self.account_no = digits(account_no)
        self._account = account

    @property
    def name(self):
        return f"sparebank1.{self.account_no}"

    def _rows(self, filepath):
        reader = csv.DictReader(io.StringIO(_read(filepath)), delimiter=";")
        for row in reader:
            if not row.get("Utført dato") or not row["Utført dato"][:1].isdigit():
                continue
            yield reader.line_num, row

    def _own_account(self, filepath):
        counts = collections.Counter()
        for _, row in self._rows(filepath):
            counts[digits(row["Fra konto"])] += 1
            counts[digits(row["Til konto"])] += 1
        counts.pop("", None)
        return counts.most_common(1)[0][0] if counts else None

    def identify(self, filepath):
        if not filepath.lower().endswith(".csv"):
            return False
        if not _read(filepath).startswith(HEADER_START):
            return False
        return self._own_account(filepath) == self.account_no

    def account(self, filepath):
        return self._account

    def extract(self, filepath, existing):
        entries = []
        for lineno, row in self._rows(filepath):
            if row["Status"].strip() != "Bokført":
                continue
            date = parse_date(row["Bokført dato"] or row["Utført dato"])
            amount = parse_no_amount(row["Beløp inn"] or row["Beløp ut"])
            fra, til = digits(row["Fra konto"]), digits(row["Til konto"])
            counter = til if fra == self.account_no else fra
            desc = row["Beskrivelse"]
            msg = row["Melding/KID/Fakt.nr"]
            text = " | ".join(filter(None, [desc, row["Mottakernavn"], row["Type"],
                                            row["Undertype"], msg]))
            category, matched = categorise(text, counter, amount)
            if counter in rules.OWN:
                payee = "Overføring " + ("til " if amount < 0 else "fra ") + \
                    rules.OWN[counter].split(":")[-1]
            elif amount > 0 and row["Avsender"]:
                payee = desc  # incoming: Beskrivelse holds the sender's name
            else:
                payee = row["Mottakernavn"] or desc
            narration = msg if msg and not msg.startswith(("Til:", "Fra:")) else ""
            entries.append(make_txn(
                filepath, lineno, date, self._account, amount, payee, narration,
                other_account=category, matched=matched,
                meta_extra={"motkonto": counter}))
        return entries
