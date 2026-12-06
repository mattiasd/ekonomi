#!/bin/sh
# Regenerate the whole ledger from inbox/ + rules.py + overrides.csv.
set -e
cd "$(dirname "$0")"
python3 import.py extract inbox > ledger/2026.beancount.new
sed 's#^\*\*\*\* .*/inbox/#**** inbox/#' ledger/2026.beancount.new > ledger/2026.beancount
rm ledger/2026.beancount.new
bean-check main.beancount && echo "OK: ledger rebuilt and all balance checks pass"
