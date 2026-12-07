#!/usr/bin/env python3
"""Review transactions in a spreadsheet and save the decisions to overrides.csv.

    python review.py export review.csv                 # everything
    python review.py export review.csv --only flagged  # just the '!' lines
    python review.py export review.csv --only jobb     # Jobbutlegg + Reise + Ferie
    python review.py export review.csv --from 2026-07-01 --to 2026-07-31

Open review.csv in Excel/Numbers, change `category` (any account from
accounts.beancount), `tag` (e.g. ferie) or `note`, save as CSV (semicolon),
then:

    python review.py apply review.csv     # writes changed rows to overrides.csv
    ./rebuild.sh                          # regenerate the ledger with them

Only rows you actually changed are written, so it's safe to export a lot.
"""

import argparse
import csv
import sys
from pathlib import Path

from beancount import loader
from beancount.core import data

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))
from postprocess import OVERRIDES  # noqa: E402

FIELDS = ["id", "date", "source", "payee", "narration", "amount", "category", "tag", "note"]
SHOWN_TAGS = {"ferie", "jobbutlegg"}


def rows(args):
    entries, errors, _ = loader.load_file(str(ROOT / "main.beancount"))
    for e in entries:
        if not isinstance(e, data.Transaction) or "id" not in e.meta:
            continue
        if args.date_from and str(e.date) < args.date_from:
            continue
        if args.date_to and str(e.date) > args.date_to:
            continue
        cat = e.postings[1].account
        if args.only == "flagged" and e.flag != "!":
            continue
        if args.only == "jobb" and not cat.startswith(
                ("Expenses:Jobbutlegg", "Expenses:Reise", "Expenses:Ferie")):
            continue
        yield {
            "id": e.meta["id"], "date": e.date, "source": e.postings[0].account.split(":")[-1],
            "payee": e.payee or "", "narration": e.narration or "",
            "amount": str(e.postings[0].units.number).replace(".", ","),
            "category": cat, "tag": ",".join(sorted(set(e.tags or ()) & SHOWN_TAGS)),
            "note": e.meta.get("note", ""),
        }


def export(args):
    out = list(rows(args))
    with open(args.file, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, FIELDS, delimiter=";")
        w.writeheader()
        w.writerows(out)
    print(f"{len(out)} transactions -> {args.file}")


def apply(args):
    current = {r["id"]: r for r in rows(argparse.Namespace(only=None, date_from=None,
                                                           date_to=None))}
    with open(args.file, encoding="utf-8-sig") as f:
        text = f.read()
    # Excel keeps ';', Numbers exports with ',' - accept both.
    delimiter = ";" if text.splitlines()[0].count(";") >= text.splitlines()[0].count(",") else ","
    edited = list(csv.DictReader(text.splitlines(), delimiter=delimiter))
    lines = []
    for r in edited:
        cur = current.get(r["id"])
        if not cur:
            continue
        changes = {k: (r.get(k) or "").strip() for k in ("category", "tag", "note")}
        if (changes["category"] == cur["category"] and changes["tag"] == cur["tag"]
                and changes["note"] == cur["note"]):
            continue
        account = changes["category"] if changes["category"] != cur["category"] else ""
        tag = changes["tag"] if changes["tag"] != cur["tag"] else ""
        lines.append(f'{r["id"]};{account};{tag};{changes["note"]}')
    if not lines:
        print("No changes.")
        return
    existing = OVERRIDES.read_text(encoding="utf-8").splitlines() if OVERRIDES.exists() else []
    ids = {ln.split(";")[0] for ln in lines}
    kept = [ln for ln in existing if ln.split(";")[0] not in ids]
    OVERRIDES.write_text("\n".join(kept + lines) + "\n", encoding="utf-8")
    print(f"{len(lines)} override(s) written to {OVERRIDES.name}. Run ./rebuild.sh")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    ex = sub.add_parser("export")
    ex.add_argument("file")
    ex.add_argument("--only", choices=["flagged", "jobb"])
    ex.add_argument("--from", dest="date_from")
    ex.add_argument("--to", dest="date_to")
    ap_ = sub.add_parser("apply")
    ap_.add_argument("file")
    args = ap.parse_args()
    export(args) if args.cmd == "export" else apply(args)


if __name__ == "__main__":
    main()
