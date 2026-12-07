"""Post-processing hook for `import.py extract`.

Runs after the importers and rules.py, in this order:

1. Give every transaction a stable `id` (8 hex chars) so it can be referred to
   from overrides.csv even after the ledger is regenerated from scratch.
2. Jobbutlegg: tag work travel (see is_work_expense) and move it to
   Expenses:Jobbutlegg:<leaf>, so it doesn't count as private spending.
3. Apply overrides.csv - manual decisions always win over the rules.

overrides.csv columns:  match;account;tag;note
  match    an id (e.g. 3fa9c2d1) or a date range 2026-07-10..2026-07-16
  account  new category (optional)
  tag      optional, several allowed ("ferie,skitur-vinterferie"); "ferie"
           moves Jobbutlegg/Reise/Mat:<leaf> -> Ferie:<leaf> unless an account
           is given
  note     free text, stored as metadata on the transaction
A date-range row tags every card purchase in the range (lift passes, fuel, shops)
and with "ferie" also moves travel and food to Expenses:Ferie:*; an id row
applies to that one transaction (and wins over ranges).
"""

import csv
import datetime
import hashlib
import re
from collections import Counter
from pathlib import Path

from beancount.core import data

OVERRIDES = Path(__file__).parent / "overrides.csv"

# --- Jobbutlegg heuristic ---------------------------------------------------
# Travel bought on the Bank Norwegian card is assumed to be work travel.
JOB_CARD = "Liabilities:Kort:BankNorwegian"
JOB_CATEGORIES = {
    "Expenses:Reise:Fly": "Expenses:Jobbutlegg:Fly",
    "Expenses:Reise:Overnatting": "Expenses:Jobbutlegg:Overnatting",
    "Expenses:Reise:Kollektiv-tog": "Expenses:Jobbutlegg:Kollektiv-tog",
    "Expenses:Reise:Taxi": "Expenses:Jobbutlegg:Taxi",
}
# Meals/snacks on that card in these places (the office is at Fornebu) are work too.
JOB_PLACES = re.compile(r"OSLO|FORNEBU|LYSAKER|B(AE|Æ)?RUM|SNAR(OE|Ø)YA|GARDERMOEN|"
                        r"VIGRA|GISKE", re.I)
JOB_MEAL_CATEGORIES = {"Expenses:Mat:Restaurant-kafe", "Expenses:Mat:Dagligvarer",
                       "Expenses:Mat:Snacks-godteri"}
FOREIGN = re.compile(r"\(-?[\d.,]+ (SEK|EUR|USD|DKK|GBP)\)")


def is_work_expense(txn, category):
    if txn.postings[0].account != JOB_CARD:
        return None
    if FOREIGN.search(txn.narration or ""):
        return None  # abroad: probably holiday
    if category in JOB_CATEGORIES:
        return JOB_CATEGORIES[category]
    if category in JOB_MEAL_CATEGORIES and JOB_PLACES.search(txn.meta.get("sted", "")):
        if txn.date.weekday() < 5:
            return "Expenses:Jobbutlegg:Mat"
    return None


def holiday_account(account):
    leaf = account.split(":")[-1]
    if account.startswith(("Expenses:Jobbutlegg:", "Expenses:Reise:")):
        return f"Expenses:Ferie:{leaf}"
    if account.startswith("Expenses:Mat:"):
        return "Expenses:Ferie:Mat"
    return account


# --- helpers ----------------------------------------------------------------
def txn_key(txn):
    p = txn.postings[0]
    return f"{p.account}|{txn.date}|{p.units.number}|{txn.payee}|{txn.narration}"


def load_overrides(path=OVERRIDES):
    by_id, ranges = {}, []
    if not path.exists():
        return by_id, ranges
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader((line for line in f if not line.startswith("#")),
                                  delimiter=";"):
            match = (row.get("match") or "").strip()
            rule = {k: (row.get(k) or "").strip() for k in ("account", "tag", "note")}
            if m := re.fullmatch(r"(\d{4}-\d\d-\d\d)\.\.(\d{4}-\d\d-\d\d)", match):
                start, end = (datetime.date.fromisoformat(x) for x in m.groups())
                ranges.append((start, end, rule))
            elif match:
                by_id[match] = rule
    return by_id, ranges


def category_of(txn):
    return txn.postings[1].account if len(txn.postings) > 1 else None


def split_tags(tag):
    return {t.strip() for t in (tag or "").replace(" ", ",").split(",") if t.strip()}


def with_category(txn, account, tag=None, note=None, flag="*"):
    postings = list(txn.postings)
    postings[1] = postings[1]._replace(account=account)
    new = split_tags(tag)
    tags = set(txn.tags or ()) | new
    if "ferie" in new:
        tags.discard("jobbutlegg")
    meta = dict(txn.meta)
    if note:
        meta["note"] = note
    return txn._replace(postings=postings, tags=frozenset(tags), meta=meta, flag=flag)


TRIP_CATEGORIES = ("Expenses:Jobbutlegg:", "Expenses:Reise:", "Expenses:Mat:")


def apply_rule(txn, rule, ranged):
    """id rows: change account/tags/note of one transaction.
    Range rows: every expense in the range gets the tags (e.g. a trip tag);
    with tag 'ferie', travel and food also move to Expenses:Ferie:*."""
    cat = category_of(txn)
    if ranged:
        # Only card purchases: bills, transfers and subscriptions paid from the
        # bank in the same days are not part of the trip.
        if not (cat.startswith("Expenses:")
                and txn.postings[0].account.startswith("Liabilities:Kort:")):
            return txn
        account = cat
        if "ferie" in split_tags(rule["tag"]) and cat.startswith(TRIP_CATEGORIES):
            account = holiday_account(cat)
        return with_category(txn, account, rule["tag"] or None, rule["note"] or None,
                             flag=txn.flag)
    account = rule["account"] or (holiday_account(cat)
                                  if "ferie" in split_tags(rule["tag"]) else cat)
    return with_category(txn, account, rule["tag"] or None, rule["note"] or None)


# --- salary <-> payslip matching ---------------------------------------------
CLEARING = "Assets:Lonn-clearing"


def match_salaries(entries):
    """Bank deposits that equal a payslip's net pay (within 5 days) are booked
    against the payslip's clearing account instead of Income:Lonn:*."""
    slips = [(e.date, e.postings[0].units.number) for e in entries
             if isinstance(e, data.Transaction) and e.postings[0].account == CLEARING]
    used, out = set(), []
    for e in entries:
        if (isinstance(e, data.Transaction) and len(e.postings) == 2
                and e.postings[1].account.startswith("Income:Lonn")):
            amount = e.postings[0].units.number
            for i, (d, net) in enumerate(slips):
                if i not in used and net == amount and abs((e.date - d).days) <= 5:
                    used.add(i)
                    e = with_category(e, CLEARING, flag=e.flag)
                    break
        out.append(e)
    return out


# --- proportional splits (rules.SPLITS) --------------------------------------
def apply_split(txn):
    cat = category_of(txn)
    if not cat or not cat.startswith("split:"):
        return txn
    import rules
    from beancount.core.amount import Amount
    from decimal import Decimal
    weights = rules.SPLITS[cat[len("split:"):]]
    total = -txn.postings[0].units.number
    wsum = sum(weights.values())
    postings, done = [txn.postings[0]], Decimal(0)
    items = list(weights.items())
    for i, (acct, w) in enumerate(items):
        part = (total - done) if i == len(items) - 1 else \
            (total * Decimal(w) / Decimal(wsum)).quantize(Decimal("0.01"))
        done += part
        postings.append(txn.postings[1]._replace(account=acct,
                                                 units=Amount(part, txn.postings[0].units.currency)))
    return txn._replace(postings=postings)


# --- Wattn: split electricity bills per metering point ----------------------
def split_wattn(entries):
    """Bank payments to Wattn that equal an invoice total (paid within 10 days
    of the due date) are split home / hytta / fees as on the invoice."""
    from beancount.core.amount import Amount
    from importers import wattn
    invoices = wattn.load_all()
    used, out = set(), []
    for e in entries:
        if (isinstance(e, data.Transaction) and len(e.postings) == 2
                and e.payee and "WATTN" in e.payee.upper()):
            paid = -e.postings[0].units.number
            for i, (due, total, parts) in enumerate(invoices):
                if i not in used and total == paid and abs((e.date - due).days) <= 10:
                    used.add(i)
                    cur = e.postings[0].units.currency
                    postings = [e.postings[0]] + [
                        e.postings[1]._replace(account=acct, units=Amount(amt, cur))
                        for acct, amt in parts.items()]
                    e = e._replace(postings=postings, flag="*")
                    break
        out.append(e)
    return out


# --- the hook ---------------------------------------------------------------
def process(entries):
    by_id, ranges = load_overrides()
    seen = Counter()
    out = []
    for e in entries:
        if not isinstance(e, data.Transaction) or len(e.postings) != 2:
            out.append(e)
            continue
        key = txn_key(e)
        seen[key] += 1
        tid = hashlib.sha1(f"{key}|{seen[key]}".encode()).hexdigest()[:8]
        e = e._replace(meta={**e.meta, "id": tid})

        if job := is_work_expense(e, category_of(e)):
            e = with_category(e, job, "jobbutlegg", flag=e.flag)

        for start, end, rule in ranges:
            if start <= e.date <= end:
                e = apply_rule(e, rule, ranged=True)
        if tid in by_id:
            e = apply_rule(e, by_id[tid], ranged=False)
        out.append(apply_split(e))
    return out


def hook(extracted, existing_entries):
    processed = [(fn, process(entries), account, importer)
                 for fn, entries, account, importer in extracted]
    # Salary matching needs every file's entries at once.
    everything = [e for _, entries, _, _ in processed for e in entries]
    matched = iter(split_wattn(match_salaries(everything)))
    return [(fn, [next(matched) for _ in entries], account, importer)
            for fn, entries, account, importer in processed]
