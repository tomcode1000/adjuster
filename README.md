# Adjuster — Buy at full price. Pay the sale price.

[![CI](https://github.com/tomcode1000/adjuster/actions/workflows/ci.yml/badge.svg)](https://github.com/tomcode1000/adjuster/actions/workflows/ci.yml)
[![CodeQL](https://github.com/tomcode1000/adjuster/actions/workflows/codeql.yml/badge.svg)](https://github.com/tomcode1000/adjuster/actions/workflows/codeql.yml)
![Fly.io Sprites](https://img.shields.io/badge/runs%20on-Fly.io%20Sprites-7c3aed)
![Box](https://img.shields.io/badge/connector-Box-0061d5)

A personal agent that lives on a Fly.io Sprite and gets your money back when something you bought goes on sale.

Drop a receipt into Box. Every morning the Sprite wakes itself, checks today's price for every purchase still inside its store's price-adjustment window, and the day the price drops it prepares the claim — receipt, today's price, the store's policy line and the message to send — files it to Box and sends it to you. It reads the store's reply, follows up, and keeps a running "Money back" total in Box.

The keys to Box, email and the model live in Sprites connectors. They never enter the Sprite.

Built for [The 12 Days of Hack-mas](https://fly.io/hackmas/) (Dec 26, 2026 – Jan 1, 2027).

## For judges

| Claim | Evidence |
|---|---|
| Runs on a Fly.io Sprite; Box, DeepSeek and AgentMail reached only through Sprites connectors (no key in code or on the Sprite) | [gateway.py](adjuster/gateway.py) · [test: no Authorization header ever sent](tests/test_gateway.py) |
| A receipt dropped into Box becomes a watched order with its refund deadline, filed back to Box | [live run record, Dec 27](docs/runs/2026-12-27-intake-live.json) · [intake tests](tests/test_intake.py) |
| Box is an append-only record: the agent only creates files, and Box's own sha1 is read back | [run record: sha1 match](docs/runs/2026-12-27-intake-live.json) · [test: only GET/POST](tests/test_intake.py) |
| A receipt can't make the agent claim a price or link it doesn't print | [receipt checks](adjuster/receipt.py) · [tests](tests/test_receipt.py) |
| Only the owner's own forwarded emails become receipts | [test: stranger's email never saved](tests/test_intake.py) |

## Run the tests

```
python -m pytest -q
```
