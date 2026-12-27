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


def test_window_counts_from_delivery_when_later():
    p = policies.load()["costco"]
    assert p.window_end(date(2026, 12, 5), delivered=date(2026, 12, 10)) == date(2027, 1, 9)


def test_delivery_before_purchase_is_ignored():
    p = policies.load()["costco"]
    assert p.window_end(date(2026, 12, 5), delivered=date(2026, 12, 1)) == date(2027, 1, 4)


def test_window_open_and_closed():
    p = policies.load()["target"]
    bought = date(2026, 12, 20)
    assert p.is_open(bought, date(2026, 12, 20))
    assert p.is_open(bought, date(2027, 1, 3))
    assert not p.is_open(bought, date(2027, 1, 4))
    assert not p.is_open(bought, date(2026, 12, 19))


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


def test_home_depot_is_a_launch_store():
    p = policies.load()["homedepot"]
    assert p.window_days == 30 and p.owns("https://www.homedepot.com/p/123")


def test_store_names_match_loosely():
    assert policies.match("The Home Depot").key == "homedepot"
    assert policies.match("Home Depot").key == "homedepot"
    assert policies.match("COSTCO WHOLESALE").key == "costco"
