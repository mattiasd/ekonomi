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
   - Sparebanken Møre (nettbank.sbm.no): *Transaksjoner → Åpne filter → Dato fra/til → Eksporter transaksjoner → CSV*, one file per account, saved as `inbox/sbm-<year>/<kontonummer>.csv`. Always set a from-date: the export then ends with opening and closing balances, which become balance checks. The page URL takes `?accountnumber=…&fromDate=dd.mm.åååå&toDate=dd.mm.åååå`.
   - Bank Norwegian: transactions → *Eksporter til Excel* (`.xlsx`)
   - Trumf Kredittkort: the monthly invoice PDF from the netbank eFaktura archive, saved as `inbox/trumf-<year>/<MM>.pdf` (covers Curve purchases too, marked `curve: "ja"`)
2. `./rebuild.sh`: regenerates `ledger/2026.beancount` from everything in `inbox/` + `rules.py` + `overrides.csv`, then runs `bean-check` (balance assertions from the bank exports and Trumf invoices must all pass).
3. Review (below), add rules to `rules.py` for anything recurring.
4. `git commit -am "Import <month>"`

The ledger file is generated: never edit it by hand, since the next rebuild overwrites it. Manual decisions go in `overrides.csv`.

## Reviewing transactions

```sh
python review.py export review.csv --only flagged   # uncategorised ('!')
python review.py export review.csv --only jobb      # work travel / travel / holiday
python review.py export review.csv --from 2026-07-01 --to 2026-07-31
```

Open `review.csv` in Numbers/Excel, change `category`, `tag` or `note` on the rows you want, save as CSV, then:

```sh
python review.py apply review.csv && ./rebuild.sh
```

Only changed rows are written to `overrides.csv` (keyed by the transaction's stable `id`). You can also edit `overrides.csv` directly; a whole holiday is one line:

```
2026-07-10..2026-07-16;;ferie;Sommerferie Åre
```

## Electricity (Wattn)

Put the Wattn invoice PDFs in `inbox/wattn/`. Each bill covers both Trysethaugen 32 and the cabin (Resvegen 48B); the payment from Felleskonto is split per metering point (`Expenses:Bolig:Strom` / `Expenses:Hytte:Strom`, late-payment interest to `Expenses:Gebyrer:Bank`). Without the invoice, the whole payment goes to `Expenses:Bolig:Strom`.

## Payslips

Ametra payslips arrive as password-protected PDFs (password: fødselsnummer). Save them to `inbox/lonnsslip/` and decrypt them yourself, since the password should never go into a script or a file:

```sh
cd inbox/lonnsslip
read -s FNR; for f in loennslipp-*.pdf; do qpdf --password="$FNR" --decrypt "$f" "open-$f"; done; unset FNR
```

Each decrypted payslip splits the net pay into salary components (`Income:Lonn:Ametra:*`), tax (`Expenses:Skatt:Forskuddstrekk`) and travel reimbursement (`Expenses:Jobbutlegg:Refusjon`, which offsets `Expenses:Jobbutlegg`). The bank deposit is matched to it automatically. `Assets:Lonn-clearing` is 0 when every salary payment has its payslip.

## Jobbutlegg and holidays

Travel bought on the Bank Norwegian card (flights, hotels, trains/buses, taxis), and weekday meals there in Oslo/Fornebu/Lysaker/Gardermoen/Vigra, are treated as work and booked to `Expenses:Jobbutlegg:*` with tag `#jobbutlegg`. Foreign-currency purchases are excluded (likely holiday). Tag a transaction or a date range `ferie` to move it to `Expenses:Ferie:*` instead. The rules are in `postprocess.py`.

Reimbursements come from the payslips (`Expenses:Jobbutlegg:Refusjon`), so the balance of `Expenses:Jobbutlegg` is what you have paid for work and not (yet) got back. To see private spending, exclude `Expenses:Jobbutlegg` in Fava (filter `-account:"Jobbutlegg"`).

## How it is organised

| File | Purpose |
|---|---|
| `main.beancount` | Options and includes. Open this in Fava. |
| `accounts.beancount` | Chart of accounts and opening balances |
| `ledger/*.beancount` | Imported transactions, one file per import run |
| `rules.py` | Categorisation: account numbers → regex rules → card merchant category → `Expenses:Ukategorisert` |
| `importers/` | One beangulp importer per source (Sparebanken Møre CSV, Bank Norwegian xlsx, Trumf PDF) |
| `inbox/`, `documents/` | New exports / archived originals. Both are git-ignored by default since they contain full account numbers; remove them from `.gitignore` if you want the originals versioned too. |

**Transfers between our own accounts and card payments** go through `Assets:Overforinger`. Both sides post to it, so its balance should be ~0. A balance that stays non-zero means one side is missing (typically a card payment whose invoice hasn't been imported yet).

**Children's accounts** are tracked as `Assets:Barn:<name>-<last digits>`. Money we send them (ukepenger, gifts) is a transfer; what they spend from their own accounts lands in `Expenses:Barn:<name>`, and money they receive from others in `Income:Barn:Gaver-inntekter`.

**Pending rows** (Sparebanken Møre status *Bekreftet*, Bank Norwegian *Reservert*) are skipped and picked up once booked.

**The Curve CSV is not imported.** Every Curve purchase is charged to the Trumf card and is already on the Trumf invoice, so importing both would double count.

## Known gaps

- `Assets:Overforinger` is not exactly 0: the 30.11 Trumf payment belongs to the December invoice (not issued yet), and the 15.12.2025 Bank Norwegian payment predates the bank data.
- Bank Norwegian: monthly statements (`Faktura`/`Transaksjoner → Last ned som Excel`, URL `/minside/Transactions/Statement?accountNo=…&year=…&month=…&ft=excel`) go in `inbox/banknorwegian/`. They have no balances, so the opening balance is derived and only the closing balance in `accounts.beancount` is checked.
- Marianne's own account (3905 17 82651) is not tracked; money from it shows as `Income:Overforing:Marianne`.
- Bank Norwegian has no balance in the export, so there's no automatic balance check for that card.
