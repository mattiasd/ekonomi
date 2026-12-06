# Familieøkonomi

A [Beancount](https://github.com/beancount/beancount) ledger for the household, with importers for our bank and card exports and a web UI ([Fava](https://github.com/beancount/fava)).

## Setup (once)

```sh
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

## See the numbers

```sh
fava main.beancount          # http://localhost:5000
```

Useful pages: **Income Statement** (spending per category, per month with the interval switch), **Journal** (filter with `flag:"!"` to see what still needs a category), and **Query** for anything else, e.g.

```sql
SELECT payee, sum(number) WHERE account ~ 'Abonnement' GROUP BY payee ORDER BY sum(number) DESC
```

## Monthly routine

1. Download new exports into `inbox/`:
   - SpareBank 1: *Transaksjoner → Eksporter CSV* for Lønnskonto, Felleskonto, Boligkreditt and Boligkreditt-trekkonto
   - Bank Norwegian: transactions → *Eksporter til Excel* (`.xlsx`)
   - Trumf Kredittkort: the monthly invoice PDF (covers Curve purchases too, marked `curve: "ja"`)
2. Import (lines already in the ledger are detected and commented out, so overlapping exports are fine):
   ```sh
   python import.py extract inbox/ -e main.beancount >> ledger/import-$(date +%F).beancount
   python import.py archive inbox/ -o documents/
   ```
3. `bean-check main.beancount`: it must be silent. The Trumf importer adds a `balance` assertion for every invoice, so a missing or doubled line fails here.
4. Review `!`-flagged lines in Fava. Either fix the category in the ledger file, or (better) add a rule to `rules.py` so future imports get it right.
5. `git commit -am "Import <month>"`

## How it is organised

| File | Purpose |
|---|---|
| `main.beancount` | Options and includes. Open this in Fava. |
| `accounts.beancount` | Chart of accounts and opening balances |
| `ledger/*.beancount` | Imported transactions, one file per import run |
| `rules.py` | Categorisation: account numbers → regex rules → card merchant category → `Expenses:Ukategorisert` |
| `importers/` | One beangulp importer per source (SpareBank 1 CSV, Bank Norwegian xlsx, Trumf PDF) |
| `inbox/`, `documents/` | New exports / archived originals. Both are git-ignored by default since they contain full account numbers; remove them from `.gitignore` if you want the originals versioned too. |

**Transfers between our own accounts and card payments** go through `Assets:Overforinger`. Both sides post to it, so its balance should be ~0. A balance that stays non-zero means one side is missing (typically a card payment whose invoice hasn't been imported yet).

**Pending rows** (SpareBank 1 status *Bekreftet*, Bank Norwegian *Reservert*) are skipped and picked up once booked.

**The Curve CSV is not imported.** Every Curve purchase is charged to the Trumf card and is already on the Trumf invoice, so importing both would double count.

## Known gaps

- The SpareBank 1 CSVs contain no balances, so bank accounts start at 0 on 2025-12-01 and show *change* since then. Add a `pad` + `balance` pair per account in `accounts.beancount` (instructions there) to get real balances and continuous balance checking.
- Marianne's own account (3905 17 82651) is not tracked; money from it shows as `Income:Overforing:Marianne`.
- Bank Norwegian has no balance in the export, so there's no automatic balance check for that card.
