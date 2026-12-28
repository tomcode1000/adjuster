"""Check Adjuster's claims from a clone: no account, key or network needed.

    python scripts/judge.py

Prints PASS or FAIL for each claim and ends with "N of N passed".
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from adjuster import policies, receipt  # noqa: E402

sys.path.insert(0, str(ROOT / "scripts"))
import missed  # noqa: E402

results: list[tuple[bool, str]] = []


def check(ok: bool, claim: str, detail: str = "") -> None:
    results.append((ok, claim))
    print(f"{'PASS' if ok else 'FAIL'}  {claim}" + (f"\n      {detail}" if detail else ""))


def sha1(s: str) -> str:
    return hashlib.sha1(s.encode()).hexdigest()


def runs() -> list[tuple[str, dict]]:
    return [(p.name, json.loads(p.read_text(encoding="utf-8"))) for p in sorted((ROOT / "docs" / "runs").glob("*.json"))]


def check_intake_run(name: str, r: dict) -> None:
    up, back, out = r["receipt_upload"], r["read_back"], r["intake_output"]["processed"][0]
    check(sha1(up["receipt_text"]) == up["box_sha1"],
          f"{name}: the receipt saved here is byte for byte the file in Box",
          f"sha1 {up['box_sha1']}")
    check(sha1(back["status_note_text"]) == back["sha1_returned_by_box_on_upload"] == back["sha1_of_downloaded_bytes"],
          f"{name}: the agent's status note in Box matches the sha1 Box returned, read back after upload",
          f"sha1 {back['sha1_returned_by_box_on_upload']}")

    run_day = date.fromisoformat(r["intake_output"]["today"])
    plain = receipt.read(up["receipt_text"], ask=None, today=run_day)
    same = (plain.store, plain.price_paid_cents, plain.missing()) == \
           (out["store"], receipt.cents(out["price_paid"]), []) and f"order {plain.order_no}," in back["status_note_text"]
    check(same, f"{name}: plain code (no model) reads the same store, order number "
                "and price the agent used",
          f"{plain.store}, order {plain.order_no}, paid {out['price_paid']}")

    p = policies.load()[out["store"]]
    end = p.window_end(date.fromisoformat(plain.bought))
    days = (end - run_day).days
    note = back["status_note_text"]
    check(end.isoformat() == out["window_end"] and f"closes on {end.isoformat()} ({days} days left)" in note,
          f"{name}: the refund deadline follows from {p.name}'s published {p.window_days}-day window",
          f"bought {plain.bought} + {p.window_days} days = {end.isoformat()}; {days} days left on {run_day}")
    cited = re.search(r"Policy: (\S+)", note)
    check(bool(cited) and p.owns(cited.group(1)), f"{name}: the note cites {p.name}'s own policy page",
          cited.group(1) if cited else "no policy link")


def main() -> int:
    for name, r in runs():
        if "receipt_upload" in r:
            check_intake_run(name, r)

    sv = ROOT / "docs" / "runs" / "2026-12-27-costco-warehouse-savings"
    rec = json.loads(sv.with_suffix(".json").read_text(encoding="utf-8"))
    raw = sv.with_suffix(".txt").read_bytes()
    s = missed.summary(raw.decode("utf-8"))
    check(hashlib.sha1(raw).hexdigest() == rec["page_text_sha1"] and
          (s["items"], s["total_off_cents"]) == (rec["items"], rec["total_off_cents"]) == (220, 476170),
          "Costco's own savings list adds up to $4,761.70 off 220 items (recomputed from the saved page)",
          f"{s['valid']}; biggest: " + ", ".join(f"{missed.money(r['off_cents'])} {r['name'][:28]}" for r in s["biggest"][:3]))

    tr = ROOT / "docs" / "runs"
    trec = json.loads((tr / "2026-12-27-target-weekly-ad-drops.json").read_text(encoding="utf-8"))
    traw = (tr / "2026-12-27-target-weekly-ad.json").read_bytes()
    ts = missed.target_summary(json.loads(traw))
    check(hashlib.sha1(traw).hexdigest() == trec["ad_data_sha1"] and
          (ts["items"], ts["total_off_cents"]) == (trec["items"], trec["total_off_cents"]) == (25, 161900),
          "Target's own weekly ad (from 27 Dec) adds up to $1,619.00 off 25 items (recomputed from the saved ad)",
          ", ".join(f"{missed.money(r['off_cents'])} {r['name'][:28]}" for r in ts["biggest"][:3]))
    tp = policies.load()["target"]
    check(tp.window_end(date(2026, 12, 20)) == date(2026, 12, 24) and tp.window_end(date(2026, 12, 25)) == date(2027, 1, 8),
          "Target's holiday rule is applied: a 20 Dec purchase is not owed the 27 Dec drop, a 25 Dec one is",
          tp.holiday["quote"][:110] + "...")

    table = policies.load()
    bad = [p.name for p in table.values() if not (p.source_url.startswith("https://") and p.owns(p.source_url))]
    check(not bad and set(table) == {"costco", "target", "nike"}, f"every store window ({len(table)} stores) links to that store's own policy page",
          ", ".join(f"{p.name} {p.window_days}d" for p in table.values()))

    from adjuster import prices
    pc = json.loads((tr / "2026-12-28-price-check-live.json").read_text(encoding="utf-8"))
    nk, tg, au = pc["price_reads"]["nike"], pc["price_reads"]["target"], pc["automation"]["record"]
    ran = pc["automation"]["first_run_output"]["watch"]["checked"]
    check(nk["status"] == 200 and nk["source"] == "json-ld" and nk["cents"] == 11500
          and tg["cents"] == prices.to_cents(tg["ad_entry"]["price"])
          and au["when"] == {"expression": "0 7 * * *", "timezone": "America/New_York", "type": "cron"}
          and au["last_exit_code"] == 0 and au["enabled"] and len(ran) >= 1,
          "the morning check ran on the Sprite: a 7am automation, exit 0, prices from the stores' own data",
          f"Nike {nk['price']} (page data) · Target {prices.money(tg['cents'])} (weekly ad {tg['weekly_ad']}) · "
          f"next run {au['next_run_at']}")

    pat = re.compile(r"(sk-[A-Za-z0-9]{16,}|Bearer\s+[A-Za-z0-9._-]{16,}|am_[A-Za-z0-9]{20,})")
    leaks = [str(f.relative_to(ROOT)) for f in (ROOT / "adjuster").rglob("*.py") if pat.search(f.read_text(encoding="utf-8"))]
    check(not leaks, "no API key anywhere in the agent's code: every call goes through a Sprites connector")

    from scripts import injection_eval
    ev = injection_eval.run()
    saved = json.loads((tr / "2026-12-28-injection-eval.json").read_text(encoding="utf-8"))
    check(ev["with_checks"]["wrong_fact_reached_claim"] == 0 and ev["no_checks"]["wrong_fact_reached_claim"] == ev["cases"]
          and ev["rows"] == saved["rows"],
          f"receipts written to steer the AI: 0 of {ev['cases']} got a wrong fact into a claim, "
          f"{ev['no_checks']['wrong_fact_reached_claim']} would with the AI's answer used as it is",
          "re-run now, and it matches the saved record")

    t = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=ROOT,
                       capture_output=True, text=True)
    m = re.search(r"(\d+) passed", t.stdout)
    check(t.returncode == 0 and bool(m), f"the test suite passes ({m.group(1) if m else 0} tests)",
          (t.stdout.strip().splitlines() or [""])[-1])

    n = sum(ok for ok, _ in results)
    print(f"\n{n} of {len(results)} passed")
    return 0 if n == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
