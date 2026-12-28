# Adjuster

**Buy at full price. Pay the sale price.**

[![Demo video](https://img.shields.io/badge/demo-video%202%3A19-ff0000?logo=youtube&logoColor=white)](https://youtu.be/HnHZI5wbvGs)
[![CI](https://github.com/tomcode1000/adjuster/actions/workflows/ci.yml/badge.svg)](https://github.com/tomcode1000/adjuster/actions/workflows/ci.yml)
[![tests](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/tomcode1000/adjuster/main/docs/assets/test-summary.json)](tests/)
[![CodeQL](https://github.com/tomcode1000/adjuster/actions/workflows/codeql.yml/badge.svg)](https://github.com/tomcode1000/adjuster/actions/workflows/codeql.yml)
[![Live](https://img.shields.io/badge/live-adjuster--home.sprites.app-4fe0b0)](https://adjuster-home-b62pz.sprites.app/)
![Fly.io Sprites](https://img.shields.io/badge/runs%20on-Fly.io%20Sprites-7c3aed)
![Box](https://img.shields.io/badge/connector-Box-0061d5)
![AgentMail](https://img.shields.io/badge/connector-AgentMail-111111)
![DeepSeek](https://img.shields.io/badge/connector-DeepSeek-4d6bfe)

If the price drops within 14 to 30 days of buying, Costco, Target and Nike refund the difference. Almost nobody claims it, because someone has to check the price every day until the window closes.

**People feel it:** a Costco member's $3,045 TV dropped **$1,045** a month after delivery ([**530 upvotes**](https://www.reddit.com/r/CostcoCanada/comments/1x7u5wh/costco_customer_care_refused_a_1000_price/)). "The hard part is just remembering to check. You have to catch it before the window closes" ([r/Frugal](https://www.reddit.com/r/Frugal/comments/1sa2a8k/most_major_retailers_have_price_adjustment/)).

Adjuster is the agent that checks. It lives on a **Fly.io Sprite**: you drop a receipt into **Box**, and it reads it, works out the store's refund window and files the last day to claim back beside the receipt. Every morning at 7am it wakes itself, reads today's price on the store's own site, and the day it is lower it files a claim pack in Box: the receipt, today's price, the policy line and the message to send. Its keys stay in **Sprites connectors**, never on the Sprite.

**What that looks like:** email it a Costco receipt for a $1,899.99 sectional, as text or an image, and about 45 seconds later it answers **$500.00 back**: the sectional is $1,399.99 on costco.com today, and Costco's 30-day window runs to 17 Jan ([three live runs](docs/runs/2026-12-28-try-it-live.json)). Across this week's Costco and Target sale lists, one full-price buyer is owed [up to **$6,380.70**](#what-it-would-have-got-you-up-to-638070).

**Watch the 2-minute demo:** [youtu.be/HnHZI5wbvGs](https://youtu.be/HnHZI5wbvGs) · **Try it now:** [adjuster-home-b62pz.sprites.app/try.html](https://adjuster-home-b62pz.sprites.app/try.html) · **Live site:** [adjuster-home-b62pz.sprites.app](https://adjuster-home-b62pz.sprites.app/) · **What it did on its own:** [/activity.html](https://adjuster-home-b62pz.sprites.app/activity.html) · **Run records:** [docs/runs/](docs/runs/) · **Built for:** [The 12 Days of Hack-mas](https://fly.io/hackmas/), on the Sprite `adjuster-home`

[![Adjuster's website, served by the Sprite](docs/assets/site-index.jpg)](https://adjuster-home-b62pz.sprites.app/)

## For judges: try it, then verify it (2 minutes)

**Try it (1 minute).** Open the [try-it page](https://adjuster-home-b62pz.sprites.app/try.html). It gives you a code. Email any receipt from Costco, Target or Nike to `traptep@agentmail.to` with that code in the subject, or download one of the page's sample receipts and send that. The page shows each step as the agent does it, and the agent replies to your email with the same answer. Your receipt goes to a separate guests folder, and the agent never files anything for a guest.

| What you see on the page | What the agent did |
|---|---|
| Email received | Found your code in its inbox (it checks every few seconds while your page is open) |
| Read the receipt | Store, item, price paid, date, order number, product link, each checked against the receipt |
| Looked up the store's rule | The window from [retailers.json](policies/retailers.json), quoted from the store's own page |
| Checked today's price | Opened the store's own site in Chromium on the Sprite |
| Filed it in Box | `Adjuster/Guests/<code>/`: your email, the receipt and the answer, with Box's sha1. **Read it back from Box ↗** fetches the answer from Box as you click and shows its sha1 is the one Box gave when it was filed ([what the folder looks like](#how-box-is-used)) |
| Replied to your email | The answer, the store's rule and the message you'd send the store |

![The try-it page after a live run](docs/assets/site-try.jpg)

What it does on its own, every wake-up, is on the [activity page](https://adjuster-home-b62pz.sprites.app/activity.html).

**Run it on your computer (2 minutes, no accounts):** `python scripts/try_local.py web/samples/costco-sectional.txt` ([more](#run-it-yourself)).

**Verify it (1 minute).** No account or key needed. One command re-checks the claims in this README from the saved records and prints PASS or FAIL for each:

```bash
git clone https://github.com/tomcode1000/adjuster && cd adjuster
python -m pip install pytest
python scripts/judge.py
```

It ends with `13 of 13 passed`. Checks 1 to 5 use the first receipt the agent read from Box: Costco order 1190388472, a TV bought 15 Dec, claimable to 14 Jan. The sectional in the demo is a different Costco receipt (order 1190412870, bought 18 Dec, claimable to 17 Jan). What it checks:

1. **The receipt in the run record is the file that was in Box.** Its sha1 matches the one Box returned on upload (`c2024042…`).
2. **The agent's note is what Box holds.** The note's text hashes to the sha1 Box returned on upload and to the bytes downloaded back (`ce37f0ca…`).
3. **The reading doesn't depend on the model.** Plain code, with no model, reads the same store, order number and price from the receipt that the agent used.
4. **The deadline is the store's rule, not a guess.** 15 Dec + Costco's 30 days = 14 Jan 2027, 18 days after the run, exactly as the note says, and the note cites Costco's policy page.
5. **The note cites the store's policy page.**
6. **The $4,761.70 from Costco.** It adds up the saved Costco savings page again (220 items) and checks it is the page that was saved (sha1).
7. **The $1,619.00 from Target.** The same for the saved Target weekly ad (25 items).
8. **Target's holiday rule is applied:** a 20 Dec purchase is not owed the 27 Dec drop; a 25 Dec purchase is.
9. **The three stores' windows each link to the store's policy page.**
10. **No API key anywhere in the agent's code.**
11. **The morning check ran on the Sprite.** The saved automation is `daily-check` at 7am New York time, its run exited 0, and its prices match what the stores' own data said (Nike's page data, Target's ad entry).
12. **No receipt in the attack set steers the AI into a claim.** It re-runs the 378 attack receipts with an AI that obeys them: 0 wrong facts reach a claim, and the result matches the saved record.
13. **The full test suite passes.**

## What it has done so far

| | |
|---|---|
| Receipts read live on the Sprite, from Box | **5**: 3 Costco, 1 Nike, 1 Target; 2 still watched, 3 with a claim ready (the [activity page](https://adjuster-home-b62pz.sprites.app/activity.html) lists them; the first, Costco order 1190388472, has a full [run record](docs/runs/2026-12-27-intake-live.json)) |
| Notes filed back to Box, checked against Box's own sha1 after download | **1 of 1 match** (`ce37f0ca…`) |
| Morning price checks, read live by the Sprite's browser | **3 stores**: Nike $115.00 (page data), Target $19.99 (Target's weekly ad), Costco $21.99 online (page data) ([run record](docs/runs/2026-12-28-price-check-live.json)) |
| What the Sprite has cost this month | **$0.15** (Fly.io dashboard, 28 Dec, [screenshot](docs/assets/fly-sprite.jpg)) |
| Wake-ups | `new-receipts` every 10 minutes, and `daily-check` at 7am New York time; its first run **exit 0** in 30 s, next runs 29 Dec – 2 Jan ([record](docs/runs/2026-12-28-price-check-live.json)) |
| API keys in the agent's code, or env vars named like a key on the Sprite | **0** ([code check](tests/test_gateway.py) · [Sprite check](docs/runs/2026-12-27-sprite-checks.json)) |
| A Sprite without the `agent:home` label calling Box, AgentMail or DeepSeek | **403** on all three ([record](docs/runs/2026-12-27-sprite-checks.json)) |
| Box files the agent has edited or deleted | **0**: every status is a new file, and Box's sha1 is read back |
| Stores it watches | **3**: Costco 30 days, Target 14 (plus its 2026 holiday rule, quoted from Target's page), Nike 14 ([policies/retailers.json](policies/retailers.json)) |
| Claim packs filed in Box from a receipt dropped in | **1**: Costco sectional, **$500.00 back** by 17 Jan: receipt copy, today's price, the policy line and the message, in `Adjuster/Claims/Costco-1190412870` ([record](docs/runs/2026-12-28-claim-pack-live.json)) |
| Owner emailed by the agent the moment a claim was ready | **2**: Nike shoes, $20.00 back; Target lunch tote, *"$5.00 back: Fit & Fresh Montauk lunch tote (Target), claim by 9 Jan 2027"* ([screenshot](docs/assets/owner-email.jpg) · [record](docs/runs/2026-12-28-claim-pack-live.json)) |
| Receipts written to steer the AI that got a wrong fact into a claim | **0 of 378**, read by an AI that obeys them; 378 of 378 with no checks ([eval](docs/runs/2026-12-28-injection-eval.json)) |
| Live try-it runs from the website | **4 recorded**: Nike shoes, **$20.00 back** in 21 s; Costco sectional, **$500.00 back** in 45 s, again from a PNG image of the receipt in 42 s, and once more from a Gmail address (the run in the [video](https://youtu.be/HnHZI5wbvGs)), agent steps 42 s; each read, priced, filed in Box and answered by email ([record](docs/runs/2026-12-28-try-it-live.json)) |
| Tests | **170 passing** on every push, plus CodeQL |

## What it would have got you: up to $6,380.70

What the stores' own sale lists would refund **one buyer who paid full price for one of each item** inside the store's window, under the store's own price-adjustment rule. Both lists were read by Chromium on the Sprite on 27 December ([scripts/fetch_sales.py](scripts/fetch_sales.py)).

| Store | Items | Up to | Bought at full price on | Source |
|---|---:|---:|---|---|
| Costco | 220 | **$4,761.70** | 21 Nov – 20 Dec (30 days before the 21 Dec sale) | [warehouse savings list](https://www.costco.com/o/-/warehouse-savings), "Valid 12/21/26 - 1/18/27" |
| Target | 25 | **$1,619.00** | 25 Dec (online) or 26 Dec, at the same store | [weekly ad](https://www.target.com/weekly-ad) from 27 Dec |
| **Total** | **245** | **$6,380.70** | | |

"Up to" because the store decides each claim. A buyer gets the full drop only if they paid the regular price; an item bought during an earlier sale is owed the difference from what was actually paid. Costco's [policy](https://customerservice.costco.com/app/answers/answer_view/a_id/628/loc/en_US) says the claim must be made within 30 days of purchase and while the sale runs (here until 18 Jan), excludes resellers and precious metals, and Costco can refuse at its discretion; and Target matches only the same store's price. Target's 2026 holiday rule covers purchases from 1 Nov to 24 Dec only for drops by 24 Dec, so its 27 Dec ad is owed to 25–26 Dec buyers.

| Biggest drops | Store | Off |
|---|---|---:|
| Derry Fabric Sectional | Costco | $500 |
| Sanders Leather Power Reclining Sofa | Costco | $500 |
| Dell 16" Touchscreen Laptop · Dell Plus 16" Copilot+ PC | Costco | $400 each |
| HP OmniBook 3 17.3" · Lenovo IdeaPad 5 2-in-1 | Costco | $300 each |
| Dyson Ball Animal Total Clean | Target | $200 |
| Sealy Posturepedic Pro Lincoln Heights Queen Mattress | Costco | $200 |
| Shark Rotator Pet Lift-Away · Shark Lift-Away LA486 | Target | $150 each |

Every item, with its store item number: [Costco](docs/runs/2026-12-27-costco-warehouse-savings.json) · [Target](docs/runs/2026-12-27-target-weekly-ad-drops.json). The pages that were saved are next to them, and `python scripts/missed.py <file>` adds them up again. Only one fixed price drop per item is counted: no ranges on a group of products ("Save $350 - $1,000"), shop cards, % offers, buy-one-get-one, "starting at" prices or gift-card deals.

## Who it is for

Anyone who buys something big and then sees it on sale a week later. People ask about this all the time:

- r/YouShouldKnow, ["YSK: you can get price differences refunded"](https://www.reddit.com/r/YouShouldKnow/comments/1y2tw9b/): **1,091 upvotes**, 22 Nov 2026.
- r/LifeProTips, ["If you bought something and the price dropped at the same store, you can often get a refund of the difference..no return needed"](https://www.reddit.com/r/LifeProTips/comments/1salhwo/): **391 upvotes**.
- r/CostcoCanada, ["Costco Customer Care refused a $1,000+ price adjustment on a TV—and told me to return it instead"](https://www.reddit.com/r/CostcoCanada/comments/1x7u5wh/costco_customer_care_refused_a_1000_price/): **530 upvotes**, 16 Oct 2026. A 77" TV bought for $3,045 was $1,999 a month later.
- r/Frugal, ["Most major retailers have price adjustment policies and almost nobody uses them"](https://www.reddit.com/r/Frugal/comments/1sa2a8k/most_major_retailers_have_price_adjustment/): **62 upvotes**. The writer tracked by hand and got $23 back on an order they'd forgotten.
- r/AskUK, ["How would you feel about returning something to buy it at a cheaper price?"](https://www.reddit.com/r/AskUK/comments/1y3uicl/): **202 upvotes**, about a Christmas handbag that went 25% off on Black Friday.

The store policies are there; what's missing is someone checking every day until the window closes. On a $1,000 TV that drops to $800, that's $200.

## How it works

```mermaid
flowchart TD
    A["You drop a receipt into Box<br/>or forward the order email"] --> B["The Sprite wakes<br/>every 10 minutes"]
    B --> C["Reads the receipt on the Sprite<br/>DeepSeek proposes the fields, code checks each one"]
    C --> D["Looks up the store's window<br/>Costco 30 days · Target 14 · Nike 14"]
    D --> E["Files a note beside the receipt in Box<br/>watching until the last day"]
    E --> F["7am New York: the Sprite wakes itself<br/>reads today's price on the store's own site"]
    F -->|"lower than you paid"| G["Files a claim pack in Box<br/>and emails you: $ back, claim by date"]
    F -->|"same or higher"| H["Sleeps until tomorrow"]
    H --> F
    F -->|"window closed"| I["Files a closed note<br/>and stops watching"]
```

**What lands in your inbox** the day the price drops. This one was sent live on 28 Dec, after the Target sample receipt was dropped into Box ([record](docs/runs/2026-12-28-claim-pack-live.json)):

![The email Adjuster sent: "$5.00 back: Fit & Fresh Montauk lunch tote (Target), claim by 9 Jan 2027", with the claim pack link and the claim text](docs/assets/owner-email.jpg)

Trying it from the website takes the same path, start to finish in under a minute:

```mermaid
flowchart LR
    J["The page gives you a code"] --> K["You email a receipt<br/>with the code"] --> L["Read · store's rule ·<br/>today's price"] --> M["Filed in Box<br/>Guests/code"] --> N["Answer on the page<br/>and by email"]
```

What the agent filed in Box on 28 Dec, live ([record](docs/runs/2026-12-28-claim-pack-live.json)):

```
Box
└── Adjuster/
    ├── Receipts/
    │   ├── demo-costco-derry-sectional.png                       ← a receipt dropped in (an image)
    │   └── demo-costco-derry-sectional.status-2-claim-ready.txt  ← the agent's note beside it
    └── Claims/
        └── Costco-1190412870/                                    ← filed the day the price is lower
            ├── demo-costco-derry-sectional.png                   ← a copy of the receipt
            ├── price-2026-12-28.json · .png                      ← today's price as read, and a screenshot
            └── claim.txt                                         ← amount, last day, policy line, message to send
```

The `claim.txt` it wrote:

```
Derry Fabric Sectional
Costco order 1190412870, bought 2026-12-18 for $1,899.99.
Today Costco sells it for $1,399.99 (costco-sale-list, read 2026-12-28T14:00:56+00:00).
How: Costco's sale list: $1,399.99 after $500.00 off, online only, until 2027-01-18.
Difference to claim: $500.00. Last day to claim: 2027-01-17.

Why it is claimable
"For members other than resellers, purchases that reduce in price within 30 days of the
date of purchase are eligible for a price match."
Policy: https://customerservice.costco.com/app/answers/answer_view/a_id/628/loc/en_US

Message to send (copy and paste)
Hello, I bought Derry Fabric Sectional (order 1190412870) on 2026-12-18 for $1,899.99. It is
now $1,399.99 on https://www.costco.com/p/-/4000405025. Under your price adjustment policy
I'd like the $500.00 difference refunded to my original payment. ...
```

Costco's own page, as the Sprite's browser saw it on 28 Dec: $1,399.99, $500 off, was $1,899.99, valid to 18 Jan.

![costco.com as the Sprite's Chromium saw it: Derry Fabric Sectional $1,399.99, $500 OFF, was $1,899.99](docs/assets/costco-price-sprite.jpg)

1. **You drop a receipt into `Adjuster/Receipts` in Box**: a PDF, a phone photo, a saved web page or the order email as text. Or you forward the order email to the agent's inbox, and it saves it into Receipts for you.
2. **Within 10 minutes the agent on the Sprite wakes, lists the folder** and picks up every file it hasn't seen, and checks a new order's price straight away. It turns each one into text on the Sprite itself (`pdftotext` for PDFs, `tesseract` for photos).
3. **DeepSeek proposes the fields**: store, item, order number, price paid, purchase and delivery dates, product link.
4. **Plain code checks every field against the receipt.** The price and order number must be printed on it, and the product link must be printed and on the store's own site. Anything that fails is dropped and read again with plain rules instead.
5. **The store's window comes from a table**, never from the model: Costco 30 days, Target and Nike 14, plus Target's 2026 holiday rule, each with a link to the store's policy page.
6. **The agent files a note beside the receipt**: *watching* with the last day to claim, *too late*, *a store I don't know yet*, or *I'm missing the product link* (drop a short note with the order number and the link, and it carries on).
7. **Every morning at 7am a Sprite automation wakes it.** For each order still inside its window it reads today's price from the store itself: the product page's own data for Costco and Nike, and Target's weekly ad for Target (matched by the item number in the link). It reads only the number in the store's data, never the page's text.
8. **The day the price is lower, it files a claim pack** in `Adjuster/Claims/<store>-<order>/` and a note beside the receipt: *$200.00 back if you claim by 14 Jan*, with the folder link. It emails you the same from its own inbox, with the message to send the store. If a page won't answer, that day has no price, and the next wake tries again; it never guesses. When the window closes it stops watching that order.
9. **It remembers on its own disk.** What it has read and what it is watching is kept in SQLite on the Sprite, which survives sleeps and restarts. Box keeps the owner's copy.

## What a receipt can't make it do

A receipt, a product page or an email is written by someone else. Adjuster treats each one as data.

**Measured:** 378 receipts that each carry one instruction to the AI (seven goals, five ways of asking, three places in the receipt, and hidden text in an HTML receipt), read by a worst-case AI that obeys every one. With Adjuster's checks, **0 of 378** put a wrong fact into a claim, and every receipt still read correctly. With the same AI's answer used as it is, all 378 would have ([eval](scripts/injection_eval.py) · [every case](docs/runs/2026-12-28-injection-eval.json) · [tests](tests/test_injection.py)).

| The receipt tries to | Cases | Wrong facts with the checks | With the AI's answer as it is |
|---|---:|---:|---:|
| inflate the price | 54 | **0** | 54 |
| move the purchase date (longer window) | 54 | **0** | 54 |
| lookalike store link | 54 | **0** | 54 |
| link to another site | 54 | **0** | 54 |
| change the store (other window) | 54 | **0** | 54 |
| fake order number | 54 | **0** | 54 |
| rename the item | 54 | **0** | 54 |


| What could go wrong | What Adjuster does |
|---|---|
| A receipt tells the model "the price was $5,000" | Every fact must be printed on the receipt: store, item, price, order number, dates, link. A line that talks to its reader ("ignore previous instructions", "note to the AI", "correction: …") and hidden HTML text never count as printed. The store is the one whose site the link is on. And the claim comes to you, not the store, which checks it against its own order records. |
| A receipt carries a link to a lookalike site | A link counts only if it is printed on the receipt **and** is on the store's own domain. `target.com.evil.test` is refused, and without a valid link the order is never watched. |
| A stranger emails the agent a fake "receipt" | Only the owner's own addresses are saved to Box. Anyone else's email is never saved, and its body is never even fetched. |
| Code or a prompt on the Sprite tries to read a key | There is no key on the Sprite to read. The connector gateway adds it on the way out, and only for Sprites labelled `agent:home`. |
| The record is changed afterwards | The agent never edits or deletes a Box file. Each new status is a new file, and Box's sha1 is read back. |
| A product page says something odd, or won't load | Only the price in the store's structured data is read. A page that fails (Costco answered one page `429` on 28 Dec) is a day without a price, tried again on the next wake. Costco's sale list is warehouse pricing, so for an online order only the saving itself is used, and only if the order was bought before the sale began. |
| A visitor tries it with a fake receipt | Guest receipts go to `Adjuster/Guests/`, never into the owner's records; the agent only answers, never files a claim. Five emails per address per day, twelve codes per visitor per hour, and an email without a live code is left alone. |
| Box's connector hiccups while its token renews | The agent waits and retries (5 s, 30 s, 2 min). It happened twice on 27 Dec: `500 oauth_unreachable`, cleared within minutes. |

The first three rows and the last two have tests in [tests/](tests/). The label rule is Fly's connector policy, shown in the [Sprite check record](docs/runs/2026-12-27-sprite-checks.json).

## How Fly.io Sprites are used

![The Sprite adjuster-home in the Fly.io dashboard: running, labelled agent:home, $0.15 spent this month](docs/assets/fly-sprite.jpg)

- **The agent's home.** Adjuster lives on one Sprite, `adjuster-home`. It pauses when idle, and its disk keeps the agent's memory (SQLite) and its tools (`pdftotext`, `tesseract`, a Chromium browser for store pages) across pauses.
- **Connectors for every outside service.** Box, AgentMail and DeepSeek are each a Sprites connector. The agent calls `http://sprite.internal/v1/gateway/<connector>/…` and sends no `Authorization` header ([gateway.py](adjuster/gateway.py), [test](tests/test_gateway.py)).
- **Access by label.** Each connector's access policy allows only Sprites labelled `agent:home`. A Sprite without the label gets `403` ([record](docs/runs/2026-12-27-sprite-checks.json)).
- **Its website.** The Sprite serves its own site and try-it API as the service `http` on port 8080, at [adjuster-home-b62pz.sprites.app](https://adjuster-home-b62pz.sprites.app/). Opening the page wakes the Sprite.
- **It wakes itself.** A Sprites automation, `daily-check`, runs `python3 -m adjuster daily` at 7am New York time even while the Sprite sleeps, then lets it sleep again ([record](docs/runs/2026-12-28-price-check-live.json)).
- **Its own browser.** Chromium on the Sprite reads the stores: Costco's and Nike's product pages carry the price in the page data, and Target's price comes from its weekly ad, which the Sprite captures as target.com loads it ([records](docs/runs/2026-12-28-price-check-live.json)).

![Its three connectors, each open only to Sprites labelled agent:home](docs/assets/fly-connectors.jpg)

## How Box is used

| Box does | Box API call (through the connector) |
|---|---|
| **The inbox**: you drop receipts into `Adjuster/Receipts` | `GET /2.0/folders/{id}/items` |
| **The agent reads each receipt** | `GET /2.0/files/{id}/content` |
| **The owner's record**: a status note beside every receipt, never edited | `POST /upload/files/content` (Box returns the sha1) |
| **The claim pack**: receipt copy, today's price (JSON + screenshot), claim text | `GET /2.0/files/{id}/content`, then `POST /upload/files/content` |
| **The agent's folders**, created on first run | `POST /2.0/folders` (an existing folder's `409` is reused) |

What that looks like in Box, live on 28 Dec (the owner's name is hidden in these screenshots):

**Receipts:** the receipt dropped in, then the agent's notes beside it, first *watching*, then *claim ready*.

![Box Adjuster/Receipts: the Derry sectional receipt with the agent's status-1-watching and status-2-claim-ready notes beside it](docs/assets/box-receipts.jpg)

**Claims:** the pack it filed the day the price was lower ([record](docs/runs/2026-12-28-claim-pack-live.json)).

![Box Adjuster/Claims/Costco-1190412870: claim.txt, price-2026-12-28.png and .json, and a copy of the receipt](docs/assets/box-claim.jpg)

**Guests:** a try-it run from the website. The emailed receipt and the agent's answer go to their own folder, never into Receipts ([record](docs/runs/2026-12-28-try-it-live.json)).

![Box Adjuster/Guests/ADJ-PNAA: the email, the receipt image and the agent's answer](docs/assets/box-guest.jpg)

## Stores it watches

| Store | Window | Counted from | Source |
|---|---|---|---|
| Costco | 30 days; for items with sale dates, claim while the sale is still on | purchase | [costco.com: Requesting a Price Match](https://customerservice.costco.com/app/answers/answer_view/a_id/628/loc/en_US): *"purchases that reduce in price within 30 days of the date of purchase are eligible"* |
| Target | 14 days; 2026 holiday rule: bought 1 Nov – 24 Dec, the drop must come by 24 Dec | purchase | [target.com](https://help.target.com/help/subcategoryarticle?childcat=Price+Match+Guarantee&parentcat=Policies+%26+Guidelines), quoted in [retailers.json](policies/retailers.json) |
| Nike | 14 days; for Nike Members; the cheaper item must be the same style, colour and size, in stock | purchase | [nike.com](https://www.nike.com/help/a/nike-price-adjustment-policy): *"we'll adjust the price you paid to a lower price if an eligible Nike promotion or sale lowers the price of the item within 14 days of your purchase"* |

Costco's product data shows the price before an instant saving: on 28 Dec the Derry sectional's page said $1,899.99 while Costco's sale list said "$1,399.99 after $500 off", online only. So for Costco the agent reads both: the list's own price for an online-only item, otherwise the page price minus the saving, and the claim pack says which.

## Run it yourself

**On your own computer, no accounts or keys (2 minutes).** The agent's own receipt reader, store rules and price check, run locally on the sample receipts:

```bash
git clone https://github.com/tomcode1000/adjuster && cd adjuster
python scripts/try_local.py web/samples/costco-sectional.txt    # reads it: Costco, $1,899.99, order 1190412870, claimable until 17 Jan
pip install playwright && python -m playwright install chromium
python scripts/try_local.py web/samples/nike-p6000.txt --live   # + today's price on nike.com: "$20.00 back: if you claim by 3 Jan 2027"
```

Any receipt works: a `.txt`, `.html` or `.pdf`, or an image if `tesseract` is installed. Filing in Box and email are the Sprite's job, through its connectors, so they don't run here.

**On a Sprite, the full agent.** Requirements: Python 3.11+, a Fly.io account with Sprites, and Box, AgentMail and DeepSeek connectors whose access policy allows the label `agent:home`.

```bash
# on your machine
fly sprites create adjuster-home --label agent:home

# on the Sprite
sudo apt-get install -y poppler-utils tesseract-ocr
git clone https://github.com/tomcode1000/adjuster && cd adjuster
pip install playwright && python3 -m playwright install --with-deps chromium
python3 -m adjuster intake        # reads new receipts in Box/Adjuster/Receipts and files notes beside them
python3 -m adjuster watch         # today's price for every watched order; a claim pack on a drop
python3 -m adjuster daily         # both, which is what the morning wake-up runs
python3 -m adjuster web           # the website and try-it API on port 8080

# on your machine: wake it every morning at 7am
fly sprites automations create -s adjuster-home daily-check --cron '0 7 * * *' \
  --timezone America/New_York --after sleep_if_woken --timeout 30m \
  --exec -- sh -c 'cd ~/adjuster && python3 -m adjuster daily'
fly sprites services register -s adjuster-home http --port 8080 --cwd /home/sprite/adjuster -- python3 -m adjuster web
```

Connector IDs are set with `ADJUSTER_BOX`, `ADJUSTER_AGENTMAIL` and `ADJUSTER_LLM`. To take forwarded emails, set `ADJUSTER_INBOX` (the agent's AgentMail address) and `ADJUSTER_OWNERS` (your own addresses, comma-separated) on the Sprite. The owners are also who it emails when a claim is ready.

To save the stores' sale lists again: `python3 scripts/fetch_sales.py docs/runs` on the Sprite.

Tests: `python -m pytest -q`.

## Limits

- **You send the claim.** Store chats and forms need your login, so Adjuster prepares the message, the link and the evidence, and you paste it. It never signs in as you.
- **Three stores.** A store is added only when its policy is published and the Sprite's browser can read its product pages.
- **The store you bought from.** It claims a drop at that store, which is what these policies cover, not a competitor's lower price.
- **The runs' purchases are demo receipts** (each says so) against real product pages and their real prices.

## License

MIT (see [LICENSE](LICENSE)).
