import json

from adjuster import prices


def ld(obj):
    return [json.dumps(obj)]


def test_to_cents_reads_store_number_formats():
    assert prices.to_cents("799.99") == 79999
    assert prices.to_cents(1299) == 129900
    assert prices.to_cents("$1,049.5") == 104950
    assert prices.to_cents("BOGO 50% off") is None
    assert prices.to_cents(None) is None


def test_json_ld_product_price_and_stock():
    c, stock, name = prices.from_ld_json(ld({"@type": "Product", "name": "TCL 75\" QM6K",
                                             "offers": {"price": "799.99", "availability": "https://schema.org/InStock"}}))
    assert (c, stock, name) == (79999, True, 'TCL 75" QM6K')


def test_json_ld_offer_list_graph_and_low_price():
    c, _, _ = prices.from_ld_json(ld({"@graph": [{"@type": "BreadcrumbList"},
                                                 {"@type": ["Product"], "offers": [{"lowPrice": 115}]}]}))
    assert c == 11500


def test_json_ld_ignores_broken_blocks_and_non_products():
    assert prices.from_ld_json(["{not json", json.dumps({"@type": "Organization", "offers": {"price": 1}})])[0] is None


def test_json_ld_out_of_stock():
    assert prices.from_ld_json(ld({"@type": "Product", "offers": {"price": 5, "availability": "OutOfStock"}}))[1] is False


def test_tcin_from_target_links():
    assert prices.tcin("https://www.target.com/p/roku-55/-/A-95003216") == "95003216"
    assert prices.tcin("https://www.target.com/p/-/A-95003216?preselect=1") == "95003216"
    assert prices.tcin("https://www.costco.com/p/-/4000364018") == ""


AD = {"promotion_id": "0003-20261227", "pages": [{"hotspots": [
    {"tcin": "111", "price": "BOGO 50% off", "title": "Games"},
    {"tcin": "222", "parent_tcin": "200", "price": "$249.99", "reg_price": "$329.99", "title": "TV"},
    {"tcin": "333", "price": "$5 - $10", "title": "Range"},
    {"tcin": "444", "price": "Starting at $19.99", "title": "From"},
]}]}


def test_target_ad_price_by_tcin_or_parent():
    assert prices.from_target_ad(AD, "222")[0] == 24999
    assert prices.from_target_ad(AD, "200")[1] == "TV"


def test_target_ad_deals_that_are_not_one_price_are_not_a_price():
    for t in ("111", "333", "444", "999", ""):
        assert prices.from_target_ad(AD, t)[0] is None


def test_price_record_has_no_screenshot_bytes():
    d = prices.Price(url="u", cents=12345, source="json-ld", screenshot=b"png").as_dict()
    assert "screenshot" not in d and d["price"] == "$123.45"


NIKE = {"@type": "ProductGroup", "name": "Nike P-6000", "hasVariant": [
    {"@type": "Product", "@id": "https://www.nike.com/t/p-6000/JA7683-100#size-6", "mpn": "JA7683-100",
     "name": "P-6000 White - Size 6", "offers": {"price": None}},
    {"@type": "Product", "mpn": "JA7683-100", "name": "P-6000 White - Size 9", "offers": {"price": "115"}},
    {"@type": "Product", "mpn": "JA7683-002", "name": "P-6000 Black - Size 9", "offers": {"price": "90"}},
]}


def test_nike_product_group_takes_the_linked_colourway():
    assert prices.from_ld_json(ld([NIKE]), "JA7683-100")[0] == 11500
    assert prices.from_ld_json(ld([NIKE]), "JA7683-002")[0] == 9000


def test_nike_sold_out_sizes_are_skipped_and_unknown_style_falls_back():
    assert prices.from_ld_json(ld([NIKE]), "ZZ0000-000")[0] == 11500


def test_style_code_from_nike_links():
    assert prices.style("https://www.nike.com/t/p-6000-mens-shoes-nX3hJMZg/JA7683-100") == "JA7683-100"
    assert prices.style("https://www.nike.com/t/x/HF1234-001?size=9") == "HF1234-001"
    assert prices.style("https://www.costco.com/p/-/4000364018") == ""


CLOROX = ("Clorox Disinfecting Wipes\nWarehouse\n\u00a0\n&\n\u00a0\nOnline\nClorox Disinfecting Wipes\n"
          "Variety pack, 5/85 ct\nItem 2189436\nLimit 5.\n\n$\n14\n.\n99\n\nAfter $4 OFF\nBuy Online")
FISH = ("Kirkland Signature Fish Oil\nWarehouse\n\u00a0\n&\n\u00a0\nOnline\nKirkland Signature Fish Oil\n400 ct\n"
        "Item 926628\nLimit 15.\nSave\n\n$\n3\n.\n50\n\nBuy Online")
SV = {"text": "Pricing may vary | Valid 12/21/26 - 1/18/27\n", "tiles": {"100534416": CLOROX, "11072245": FISH}}


def test_costco_tile_final_price_and_saving():
    assert prices.tile_price(CLOROX) == 1499 and prices.tile_discount(CLOROX) == 400
    assert prices.tile_price(FISH) is None and prices.tile_discount(FISH) == 350


def test_costco_tile_ranges_are_not_a_price():
    t = "TVs\n$\n1,299\n.\n99\n-\n$\n1,599\n.\n99"
    assert prices.tile_price(t) is None and prices.tile_discount("Save\n$\n350\n-\n$\n1,000") is None


def test_costco_tile_big_price_with_comma():
    assert prices.tile_price("TV\n$\n1,299\n.\n99\nAfter $300 OFF") == 129999


def test_costco_savings_entry_has_item_dates_and_saving():
    c, name, e = prices.from_costco_savings(SV, "100534416")
    assert (c, name) == (1499, "Clorox Disinfecting Wipes")
    assert e["item"] == "2189436" and e["valid"] == ["2026-12-21", "2027-01-18"] and e["discount_cents"] == 400
    assert e["channels"] == ["warehouse", "online"]
    assert prices.from_costco_savings(SV, "999") == (None, "", {})


def test_costco_product_ids_from_links():
    assert prices.costco_product_id("https://www.costco.com/p/-/4000364018") == "4000364018"
    assert prices.costco_product_id("https://www.costco.com/p/-/acer-aspire-go/4201058887") == "4201058887"
    assert prices.costco_product_id("https://www.costco.com/tv.product.4000312345.html") == "4000312345"
    assert prices.costco_product_id("https://www.target.com/p/-/A-1234567") == ""


def test_costco_tile_thousands_split_across_lines():
    t = "Derry Fabric Sectional\nOnline Only\n\n$\n1\n,\n399\n.\n99\n\nAfter $500 OFF"
    assert prices.tile_price(t) == 139999 and prices.tile_discount(t) == 50000
