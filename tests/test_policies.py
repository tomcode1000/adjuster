from datetime import date

from adjuster import policies


def test_table_loads_launch_stores():
    t = policies.load()
    assert set(t) >= {"costco", "target", "nike"}
    for p in t.values():
        assert p.window_days > 0 and p.source_url.startswith("https://")


def test_costco_window_is_30_days_from_purchase():
    p = policies.load()["costco"]
    assert p.window_end(date(2026, 12, 5)) == date(2027, 1, 4)


def test_window_counts_from_purchase_unless_the_store_says_delivery():
    p = policies.load()["costco"]
    assert p.window_end(date(2026, 12, 5), delivered=date(2026, 12, 10)) == date(2027, 1, 4)
    q = policies.Policy("x", "X", ("x.test",), 30, "chat", "", (), "https://x.test", window_from="purchase_or_delivery")
    assert q.window_end(date(2026, 12, 5), delivered=date(2026, 12, 10)) == date(2027, 1, 9)
    assert q.window_end(date(2026, 12, 5), delivered=date(2026, 12, 1)) == date(2027, 1, 4)


def test_window_open_and_closed():
    p = policies.load()["target"]
    bought = date(2027, 1, 5)  # outside the 2026 holiday rule: 14 days
    assert p.is_open(bought, date(2027, 1, 5))
    assert p.is_open(bought, date(2027, 1, 19))
    assert not p.is_open(bought, date(2027, 1, 20))
    assert not p.is_open(bought, date(2027, 1, 4))


def test_match_by_name_and_key():
    assert policies.match("Costco").key == "costco"
    assert policies.match("NIKE").key == "nike"


def test_match_by_url_domain():
    assert policies.match("", "https://www.target.com/p/x/-/A-1").key == "target"


def test_lookalike_domain_does_not_match():
    assert policies.match("", "https://target.com.evil.test/p/1") is None
    assert policies.match("", "https://nottarget.com/p/1") is None


def test_unknown_store_returns_none():
    assert policies.match("Walmart", "https://www.walmart.com/ip/1") is None


def test_home_depot_is_not_watched():
    # its product pages answer 403 to the Sprite's browser, so the agent couldn't check a price
    assert "homedepot" not in policies.load()
    assert policies.match("The Home Depot", "https://www.homedepot.com/p/1") is None


def test_store_names_match_loosely():
    assert policies.match("COSTCO WHOLESALE").key == "costco"
    assert policies.match("Target Store T-1234").key == "target"


def test_target_holiday_purchase_must_drop_by_dec_24():
    p = policies.load()["target"]
    assert p.window_end(date(2026, 12, 20)) == date(2026, 12, 24)
    assert p.window_end(date(2026, 11, 1)) == date(2026, 12, 24)
    assert not p.is_open(date(2026, 12, 20), date(2026, 12, 27))


def test_target_after_holiday_is_14_days_again():
    p = policies.load()["target"]
    assert p.window_end(date(2026, 12, 25)) == date(2027, 1, 8)
    assert p.window_end(date(2026, 10, 30)) == date(2026, 11, 13)


def test_holiday_rule_quotes_the_store():
    h = policies.load()["target"].holiday
    assert "December 24, 2026" in h["quote"] and h["source_url"].startswith("https://help.target.com/")
