"""scripts/try_local.py: the run a judge can do on their own computer, with no accounts."""
from datetime import date
from pathlib import Path

from adjuster.prices import Price
from scripts import try_local

ROOT = Path(__file__).resolve().parents[1]
COSTCO = (ROOT / "web/samples/costco-sectional.txt").read_text(encoding="utf-8")
NIKE = (ROOT / "web/samples/nike-p6000.txt").read_text(encoding="utf-8")


def _price(cents):
    return lambda order: (Price(url=order["url"], cents=cents, source="ld+json"), {})


def test_offline_reads_the_sample_and_the_rule_without_a_price():
    o, status, end, r = try_local.answer(COSTCO, date(2026, 12, 28))
    assert (o.store, o.order_no, o.price_paid_cents, o.bought) == ("costco", "1190412870", 189999, "2026-12-18")
    assert (status, end, r) == ("watching", "2027-01-17", None)


def test_a_lower_price_gives_the_same_answer_the_agent_emails():
    _o, _s, _e, r = try_local.answer(COSTCO, date(2026, 12, 28), _price(139999))
    assert r["headline"] == "$500.00 back" and r["amount_cents"] == 50000
    assert "17 Jan 2027" in r["by"] and "30 days" in r["quote"]


def test_no_drop_and_closed_window():
    _o, _s, _e, r = try_local.answer(NIKE, date(2026, 12, 28), _price(13500))
    assert r["headline"] == "No drop today"
    _o, status, _e, r = try_local.answer(NIKE, date(2027, 2, 1), _price(11500))
    assert status == "too-late" and r["headline"] == "Window closed"


def test_cli_offline_prints_the_reading(capsys):
    assert try_local.main([str(ROOT / "web/samples/costco-sectional.txt"), "--today", "2026-12-28"]) == 0
    out = capsys.readouterr().out
    assert "order 1190412870" in out and "claimable until 2027-01-17" in out and "--live" in out
