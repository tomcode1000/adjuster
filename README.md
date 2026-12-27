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
| Runs on a Fly.io Sprite, uses Sprites connectors | _added as each piece goes live_ |

## Run the tests

```
python -m pytest -q
```
