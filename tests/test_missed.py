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


def test_range_offers_on_a_group_are_not_counted():
    page = "Select LG Appliances\nOnline Only\nSelect LG Appliances\nSave\n\n$\n350\n\n-\n\n$\n1\n,\n000\n\nBuy Online\n"
    assert missed.items(page) == []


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
    assert (s["items"], s["total_off_cents"]) == (220, 476170)


AD = {"promotion_id": "0003-20261227", "pages": [{"hotspots": [
    {"title": "Dyson Ball Animal", "price": "299.99", "reg_price": "Reg. 499.99", "tcin": "95085832", "fine_print": ""},
    {"title": "AirPods Pro 3", "price": "Starting at 199.99", "reg_price": "Reg. 249.99", "tcin": "85978609"},
    {"title": "Board games", "price": "BOGO 50% off", "reg_price": "", "tcin": "1"},
    {"title": "Toys", "price": "30% off", "reg_price": "Reg. 20.00"},
    {"title": "Gift card deal", "price": "49.99", "reg_price": "Reg. 59.99",
     "fine_print": "Get a $10 Target GiftCard with purchase"},
    {"title": "Price up?", "price": "19.99", "reg_price": "Reg. 9.99"}]}, {"hotspots": None}]}


def test_target_counts_regular_to_sale_drops_only():
    s = missed.target_summary(AD)
    assert [(r["name"], r["off_cents"]) for r in s["rows"]] == [("Dyson Ball Animal", 20000)]
    assert s["starts"] == "2026-12-27" and s["total_off_cents"] == 20000


def test_target_starting_at_prices_are_not_counted():
    assert "AirPods Pro 3" not in [r["name"] for r in missed.target_items(AD)]


def test_the_saved_target_ad_gives_the_readme_number():
    import json
    root = Path(__file__).resolve().parent.parent / "docs" / "runs"
    s = missed.target_summary(json.loads((root / "2026-12-27-target-weekly-ad.json").read_text(encoding="utf-8")))
    assert (s["items"], s["total_off_cents"]) == (25, 161900)
