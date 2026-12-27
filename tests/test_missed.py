import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import missed  # noqa: E402

PAGE = """Valid 12/21/26 - 1/18/27
Apparel
Mondetta Women's Active Pant
Warehouse
\u00a0
&
\u00a0
Online
Mondetta Women's Active Pant
Item 2014371

$
9
.
99

After $5 OFF
Buy Online
Derry Fabric Sectional
Online Only
Derry Fabric Sectional
Item 1862077

$
1
,
399
.
99

After $500 OFF
Buy Online
Humm Organic Probiotic Kombucha
Warehouse Only
Humm Organic Probiotic Kombucha
Item 2083721
Save

$
6

Blue Buffalo Dog Food
Warehouse Only
Blue Buffalo Dog Food
Item 1344105
Save

$
15

TCL 65" Class TV
Warehouse
&
Online
TCL 65" Class TV
Item 9665007

$
849
.
99

Buy Online
Graber Window Treatments
Warehouse
&
Online
Graber Window Treatments
Receive a 15% Costco Shop Card on all purchases.
Buy Online
"""


def test_counts_every_fixed_discount_once():
    s = missed.summary(PAGE)
    assert s["valid"] == "Valid 12/21/26 - 1/18/27"
    assert [(r["name"], r["off_cents"]) for r in s["rows"]] == [
        ("Mondetta Women's Active Pant", 500), ("Derry Fabric Sectional", 50000),
        ("Humm Organic Probiotic Kombucha", 600), ("Blue Buffalo Dog Food", 1500)]
    assert s["total_off_cents"] == 52600


def test_online_only_items_are_read():
    assert any(r["name"] == "Derry Fabric Sectional" for r in missed.items(PAGE))


def test_prices_split_around_the_comma():
    r = next(r for r in missed.items(PAGE) if r["item"] == "1862077")
    assert r["price_after_cents"] == 139999


def test_warehouse_only_items_without_a_button_are_separate():
    names = [r["name"] for r in missed.items(PAGE)]
    assert "Humm Organic Probiotic Kombucha" in names and "Blue Buffalo Dog Food" in names


def test_no_discount_and_shop_cards_are_not_counted():
    names = [r["name"] for r in missed.items(PAGE)]
    assert 'TCL 65" Class TV' not in names and "Graber Window Treatments" not in names


def test_the_saved_costco_page_gives_the_readme_number():
    root = Path(__file__).resolve().parent.parent / "docs" / "runs"
    s = missed.summary((root / "2026-12-27-costco-warehouse-savings.txt").read_text(encoding="utf-8"))
    assert (s["items"], s["total_off_cents"]) == (225, 573970)
