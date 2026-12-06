"""Sparebanken Møre nettbank CSV export (semicolon separated; UTF-8 or latin-1).

Header: Utført dato;Bokført dato;Rentedato;Beskrivelse;Type;Undertype;Fra konto;
Avsender;Til konto;Mottakernavn;Beløp inn;Beløp ut;Valuta;Status;Melding/KID/Fakt.nr

Only rows with Status 'Bokført' are imported; 'Bekreftet' rows are scheduled /
not yet booked and will show up booked in a later export.

Exports made with a date filter end with a footer:
    Inngående saldo pr. 01.01.2026:;;23 042,02 NOK
    Utgående  saldo pr. 06.12.2026:;;32 496,47 NOK
which becomes a `pad` + opening `balance` and a closing `balance` assertion.
"""

import collections
import csv
import datetime
import io
import os
import re

import beangulp
from beancount.core import data
from beancount.core.amount import Amount

import rules
from importers.common import (LedgerOnlyDedup, CURRENCY, categorise, digits, make_txn, parse_date,
                              parse_no_amount)

BALANCE_RE = re.compile(r"^(Inngående|Utgående)\s+saldo pr\. (\d\d\.\d\d\.\d{4}):;;([^;]+?) NOK")

HEADER_START = "Utført dato;Bokført dato;Rentedato;Beskrivelse"


def _read(filepath):
    with open(filepath, "rb") as f:
        raw = f.read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    return text.lstrip("﻿")


class Importer(LedgerOnlyDedup, beangulp.Importer):
    """One instance per bank account, keyed by account number."""

    def __init__(self, account_no: str, account: str,
                 expense_account: str | None = None, income_account: str | None = None):
        """expense_account / income_account: if set, every non-transfer line on
        this account goes there (used for the children's accounts, where we only
        care that the money was spent, not on what)."""
        self.account_no = digits(account_no)
        self._account = account
        self.expense_account = expense_account
        self.income_account = income_account

    @property
    def name(self):
        return f"sbm.{self.account_no}"

    def _rows(self, filepath):
        reader = csv.DictReader(io.StringIO(_read(filepath)), delimiter=";")
        for row in reader:
            if not row.get("Utført dato") or not row["Utført dato"][:1].isdigit():
                continue
            yield reader.line_num, row

    def _own_account(self, filepath):
        # 1. An account number in the file name wins (e.g. 39052755666.csv).
        name = digits(os.path.basename(filepath))
        for no in rules.OWN:
            if no in name:
                return no
        # 2. The account present on every row; 3. else the most frequent one.
        common = None
        for _, row in self._rows(filepath):
            nos = {digits(row["Fra konto"]), digits(row["Til konto"])} - {""}
            common = nos if common is None else common & nos
        if common and len(common) == 1:
            return next(iter(common))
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
            if category != rules.TRANSFER:
                if amount < 0 and self.expense_account:
                    category, matched = self.expense_account, True
                elif amount > 0 and self.income_account:
                    category, matched = self.income_account, True
            if counter in rules.OWN:
                payee = "Overføring " + ("til " if amount < 0 else "fra ") + \
                    rules.OWN[counter].split(":")[-1]
            elif amount > 0:
                payee = desc  # incoming: Beskrivelse holds the sender ("Lønn fra X")
            else:
                payee = row["Mottakernavn"] or desc
            narration = msg if msg and not msg.startswith(("Til:", "Fra:")) else ""
            entries.append(make_txn(
                filepath, lineno, date, self._account, amount, payee, narration,
                other_account=category, matched=matched,
                meta_extra={"motkonto": counter}))
        entries.extend(self._balances(filepath, existing))
        return entries

    def _balances(self, filepath, existing):
        out = []
        have = {(e.date, e.account) for e in existing
                if isinstance(e, (data.Balance, data.Pad))}
        for lineno, line in enumerate(_read(filepath).splitlines(), start=1):
            m = BALANCE_RE.match(line.strip())
            if not m:
                continue
            kind, date, amt = m.groups()
            date = parse_date(date)
            amount = Amount(parse_no_amount(amt), CURRENCY)
            meta = data.new_metadata(filepath, lineno)
            if kind == "Inngående":
                pad_date = date - datetime.timedelta(days=1)
                if amount.number != 0 and (pad_date, self._account) not in have:
                    out.append(data.Pad(meta, pad_date, self._account,
                                        "Equity:Opening-Balances"))
            else:
                date = date + datetime.timedelta(days=1)  # balance = start of day
            if (date, self._account) not in have:
                out.append(data.Balance(meta, date, self._account, amount, None, None))
        return out
