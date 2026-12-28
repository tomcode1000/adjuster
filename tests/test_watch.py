from datetime import date

import pytest

from adjuster import intake, policies, prices, watch
from adjuster.box import Box
from adjuster.state import State
from tests.fakes import FakeBoxAPI

TODAY = date(2026, 12, 28)
COSTCO = b"""COSTCO WHOLESALE
Order #1190388472
Order Date: 12/15/2026
TCL 75" Class QM6K QD-Mini LED 4K TV   $999.99
https://www.costco.com/p/-/4000364018
"""


@pytest.fixture
def env():
    api = FakeBoxAPI()
    box, st = Box(call=api), State(":memory:")
    folder = box.ensure_path("Adjuster", "Receipts")
    api.add_file(folder, "tcl.txt", COSTCO)
    intake.run(box, st, today=date(2026, 12, 27))
    return api, box, st, folder


def at(cents, shot=b"\x89PNG"):
    return lambda order: (prices.Price(url=order["url"], cents=cents, source="json-ld", screenshot=shot), {})


def text(api, name):
    return next(f["data"] for f in api.files.values() if f["name"] == name).decode()


def test_decide_rules():
    o = {"window_end": "2027-01-14", "price_paid_cents": 99999}
    assert watch.decide(o, TODAY, 79999) == "claim"
    assert watch.decide(o, TODAY, 99999) == "wait"
    assert watch.decide(o, TODAY, 109999) == "wait"
    assert watch.decide(o, TODAY, None) == "no-price"
    assert watch.decide(o, date(2027, 1, 15), 1) == "closed"
    assert watch.decide(o, date(2027, 1, 14), 1) == "claim"


def test_no_drop_keeps_watching_and_files_nothing(env):
    api, box, st, _ = env
    r = watch.run(box, st, TODAY, at(99999))["checked"][0]
    assert r["result"] == "wait" and st.orders("watching")
    assert "Claims" not in [v["name"] for v in api.folders.values()]


def test_drop_files_a_claim_pack_in_box(env):
    api, box, st, _ = env
    r = watch.run(box, st, TODAY, at(79999))["checked"][0]
    assert r["result"] == "claim" and r["today"] == "$799.99"
    pack = api.folder_id("Adjuster", "Claims", "Costco-1190388472")
    assert sorted(api.names(pack)) == ["claim.txt", "price-2026-12-28.json", "price-2026-12-28.png", "tcl.txt"]
    assert text(api, "tcl.txt") == COSTCO.decode()
    assert st.orders("claim-ready")[0]["order_no"] == "1190388472"


def test_claim_text_has_amount_deadline_policy_quote_and_message(env):
    api, box, st, _ = env
    watch.run(box, st, TODAY, at(79999))
    t = text(api, "claim.txt")
    assert "Difference to claim: $200.00" in t and "Last day to claim: 2027-01-14" in t
    assert "within 30 days of the date of purchase" in t and "a_id/628" in t
    assert "active promotional dates" in t
    assert "I'd like the $200.00 difference refunded" in t


def test_drop_writes_a_status_note_beside_the_receipt_with_the_pack_link(env):
    api, box, st, folder = env
    watch.run(box, st, TODAY, at(79999))
    t = text(api, "tcl.status-2-claim-ready.txt")
    assert "$200.00 back if you claim by 2027-01-14" in t and "https://app.box.com/folder/" in t


def test_price_record_in_box_is_what_was_read(env):
    import json
    api, box, st, _ = env
    watch.run(box, st, TODAY, at(79999))
    rec = json.loads(text(api, "price-2026-12-28.json"))
    assert rec["price_today"]["cents"] == 79999 and rec["order"]["price_paid_cents"] == 99999
    assert rec["price_today"]["url"] == "https://www.costco.com/p/-/4000364018"


def test_claim_is_filed_once(env):
    api, box, st, _ = env
    watch.run(box, st, TODAY, at(79999))
    again = watch.run(box, st, date(2026, 12, 29), at(69999))
    assert again["checked"] == []


def test_second_wake_same_day_does_nothing(env):
    api, box, st, _ = env
    watch.run(box, st, TODAY, at(99999))
    assert watch.run(box, st, TODAY, at(79999))["checked"][0]["result"] == "already checked today"
    assert st.orders("watching")


def test_page_that_fails_is_a_day_without_a_price(env):
    api, box, st, _ = env

    def boom(order):
        raise TimeoutError("page did not load")
    r = watch.run(box, st, TODAY, boom)["checked"][0]
    assert r["result"] == "no-price" and st.orders("watching")
    assert st.checks(1)[0]["result"] == "no-price"


def test_window_closed_stops_watching_without_a_fetch(env):
    api, box, st, folder = env
    called = []
    r = watch.run(box, st, date(2027, 1, 15), lambda o: called.append(o))["checked"][0]
    assert r["result"] == "closed" and not called and st.orders("closed")
    assert "window closed on 2027-01-14" in text(api, "tcl.status-2-closed.txt")


def test_no_screenshot_still_files_the_pack(env):
    api, box, st, _ = env
    watch.run(box, st, TODAY, at(79999, shot=None))
    assert "price-2026-12-28.png" not in api.names(api.folder_id("Adjuster", "Claims", "Costco-1190388472"))


def test_notify_is_called_once_on_a_claim(env):
    api, box, st, _ = env
    sent = []
    watch.run(box, st, TODAY, at(79999), notify=lambda *a: sent.append(a))
    assert len(sent) == 1 and sent[0][3]["folder_url"].startswith("https://app.box.com/folder/")



def test_owner_is_emailed_the_claim_from_the_agents_inbox(env):
    api, box, st, _ = env
    calls = []
    mail = lambda method, path, body=None, **k: calls.append((method, path, body)) or {"message_id": "m1"}
    r = watch.run(box, st, TODAY, at(79999), notify=watch.mail_owners(("me@example.com",), "agent@agentmail.to", mail))
    (method, path, body), = calls
    assert method == "POST" and path == "/v0/inboxes/agent%40agentmail.to/messages/send"
    assert body["to"] == "me@example.com"
    assert body["subject"].startswith("$200.00 back: ")
    assert "claim by 14 Jan 2027" in body["subject"]
    assert "https://app.box.com/folder/" in body["text"] and "Message to send" in body["text"]
    assert r["checked"][0]["notified"] == {"to": 1, "subject": body["subject"], "message_ids": ["m1"]}


def test_a_failed_email_does_not_lose_the_claim(env):
    api, box, st, _ = env
    def down(*a, **k):
        raise OSError("mail down")
    r = watch.run(box, st, TODAY, at(79999), notify=watch.mail_owners(("me@example.com",), "agent@agentmail.to", down))["checked"][0]
    assert r["result"] == "claim" and r["notified"] == {"error": "mail down"}
    assert st.orders("claim-ready") and "claim.txt" in api.names(api.folder_id("Adjuster", "Claims", "Costco-1190388472"))
    assert "text" not in r["claim"]


def test_no_owner_email_when_the_price_has_not_dropped(env):
    api, box, st, _ = env
    calls = []
    watch.run(box, st, TODAY, at(99999), notify=watch.mail_owners(("me@example.com",), "a@agentmail.to", lambda *a, **k: calls.append(a)))
    assert calls == []

def test_target_price_comes_from_the_weekly_ad_once_per_run():
    ad_calls = []
    src = watch.PriceSource(fetch=lambda u: pytest.fail("Target pages are not fetched"),
                            target_ad=lambda: ad_calls.append(1) or {"promotion_id": "0003-x", "pages": [
                                {"hotspots": [{"tcin": "95003216", "price": "$199.99", "title": "Roku 55"}]}]})
    o = {"store": "target", "url": "https://www.target.com/p/-/A-95003216"}
    pr, extra = src(o)
    src(o)
    assert pr.cents == 19999 and pr.source == "target-weekly-ad" and len(ad_calls) == 1
    assert extra["weekly_ad"] == "0003-x" and extra["ad_entry"]["tcin"] == "95003216"


def test_target_item_not_in_ad_is_no_price():
    src = watch.PriceSource(target_ad=lambda: {"pages": []})
    pr, _ = src({"store": "target", "url": "https://www.target.com/p/-/A-1234567"})
    assert pr.cents is None


def test_holiday_rule_quote_is_used_for_target_holiday_purchases():
    from adjuster import policies
    p = policies.load()["target"]
    q, src = p.rule_for(date(2026, 12, 1))
    assert "December 24, 2026" in q and "Policies" in src
    assert p.rule_for(date(2027, 1, 5))[1] == p.source_url


def test_a_day_without_a_price_is_tried_again_on_the_next_wake(env):
    api, box, st, _ = env
    watch.run(box, st, TODAY, at(None))
    r = watch.run(box, st, TODAY, at(79999))["checked"][0]
    assert r["result"] == "claim" and len(st.checks(1)) == 1


def test_blocked_page_429_is_no_price_not_a_claim(env):
    api, box, st, _ = env
    blocked = lambda o: (prices.Price(url=o["url"], cents=None, source="", status=429), {})
    assert watch.run(box, st, TODAY, blocked)["checked"][0]["result"] == "no-price"
    assert st.orders("watching") and "Claims" not in [v["name"] for v in api.folders.values()]


from tests.test_prices import SV  # noqa: E402

ORDER = {"store": "costco", "url": "https://www.costco.com/p/-/11072245", "price_paid_cents": 1999,
         "bought": "2026-12-15", "window_end": "2027-01-14"}
BLOCKED = lambda u: prices.Price(url=u, cents=None, source="", status=429)  # noqa: E731
SALE_DAY = date(2026, 12, 28)
DERRY = {"text": SV["text"], "tiles": {"4000405025": "Derry Fabric Sectional\nOnline Only\nDerry Fabric Sectional\n"
         "Item 1862077\nLimit 5.\n\n$\n1\n,\n399\n.\n99\n\nAfter $500 OFF\nBuy Online"}}


def src(fetch, sv=SV, today=SALE_DAY):
    return watch.PriceSource(fetch=fetch, costco_savings=lambda: sv, today=today)


def test_costco_online_only_sale_uses_the_lists_price_not_the_pages():
    # live 28 Dec: page data $1,899.99, sale list "$1,399.99 after $500 off", online only
    pr, extra = src(lambda u: prices.Price(url=u, cents=189999, source="json-ld", status=200), DERRY)(
        {**ORDER, "url": "https://www.costco.com/p/-/4000405025", "price_paid_cents": 189999})
    assert pr.cents == 139999 and pr.source == "costco-sale-list" and extra["product_page_cents"] == 189999
    assert "online only" in extra["basis"]


def test_costco_page_price_minus_the_instant_saving():
    pr, extra = src(lambda u: prices.Price(url=u, cents=2199, source="json-ld", status=200))(
        {**ORDER, "url": "https://www.costco.com/p/-/100534416"})
    assert pr.cents == 2199 - 400 and "minus the $4.00 instant saving" in extra["basis"]


def test_costco_blocked_page_uses_the_saving_if_bought_before_the_sale():
    pr, extra = src(BLOCKED)({**ORDER, "price_paid_cents": 2599, "url": "https://www.costco.com/p/-/100534416"})
    assert pr.cents == 2599 - 400 and extra["product_page_status"] == 429 and extra["sale_ends"] == "2027-01-18"
    assert "before the $4.00 off (warehouse and online) began on 2026-12-21" in extra["basis"]
    pr2, _ = src(BLOCKED)({**ORDER, "bought": "2026-12-22", "url": "https://www.costco.com/p/-/100534416"})
    assert pr2.cents is None


def test_costco_warehouse_only_saving_is_not_claimed_for_an_online_order():
    wh = {**SV, "tiles": {"5": "Wipes\nWarehouse Only\nWipes\nItem 1\n\n$\n9\n.\n99\n\nAfter $3 OFF"}}
    pr, _ = src(lambda u: prices.Price(url=u, cents=1299, source="json-ld"), wh)({**ORDER, "url": "https://www.costco.com/p/-/5"})
    assert pr.cents == 1299 and pr.source == "json-ld"


def test_costco_sale_not_running_today_changes_nothing():
    pr, extra = src(lambda u: prices.Price(url=u, cents=2199, source="json-ld"), today=date(2027, 1, 19))(
        {**ORDER, "url": "https://www.costco.com/p/-/100534416"})
    assert pr.cents == 2199 and extra == {}


def test_costco_item_not_on_the_list_keeps_the_page_price():
    pr, extra = src(lambda u: prices.Price(url=u, cents=79999, source="json-ld"))(
        {**ORDER, "url": "https://www.costco.com/p/-/4000364018"})
    assert pr.cents == 79999 and extra == {}
    assert src(BLOCKED)({**ORDER, "url": "https://www.costco.com/p/-/4000364018"})[0].cents is None


def test_last_day_is_cut_to_the_sale_end():
    assert watch.last_day({"window_end": "2027-01-20"}, {"sale_ends": "2027-01-18"}) == "2027-01-18"
    assert watch.last_day({"window_end": "2027-01-14"}, {"sale_ends": "2027-01-18"}) == "2027-01-14"
    assert watch.last_day({"window_end": "2027-01-14"}, {}) == "2027-01-14"


def test_claim_from_savings_list_says_how_and_the_cut_deadline(env):
    api, box, st, _ = env
    st.update_order(1, window_end="2027-01-20")
    st.db.execute("UPDATE orders SET status='watching'")
    pr = prices.Price(url="https://www.costco.com/p/-/4000364018", cents=79999, source="costco-sale-list")
    extra = {"basis": "bought 2026-12-15, before the $200.00 off began on 2026-12-21", "sale_ends": "2027-01-18"}
    watch.run(box, st, TODAY, lambda o: (pr, extra))
    t = text(api, "claim.txt")
    assert "How: bought 2026-12-15, before the $200.00 off began" in t and "Last day to claim: 2027-01-18" in t


def test_first_check_of_a_new_receipt_touches_only_that_order(env):
    api, box, st, folder = env
    api.add_file(folder, "tv2.txt", COSTCO.replace(b"1190388472", b"1190388999"))
    intake.run(box, st, today=TODAY)
    seen = []
    watch.run(box, st, TODAY, lambda o: seen.append(o["id"]) or (prices.Price(url=o["url"], cents=99999, source="x"), {}),
              only={2})
    assert seen == [2]


def test_target_claim_quotes_targets_own_rule():
    p = policies.load()["target"]
    o = {"item": "Lunch tote", "store": "target", "order_no": "912004567833", "price_paid_cents": 2499,
         "bought": "2026-12-26", "window_end": "2027-01-09", "url": "https://www.target.com/p/-/A-1011631699"}
    t = watch.claim_text(o, p, prices.Price(url=o["url"], cents=1999, source="target-weekly-ad"), date(2026, 12, 28))
    assert "in the last 14-days if purchased before November 1, 2026, or after December 24, 2026" in t
    assert "See the policy page below" not in t


def test_the_owners_runs_never_share_a_box_file(env):
    api, box, st, _ = env
    watch.run(box, st, TODAY, at(79999))
    assert not any(m in ("PUT", "DELETE") for m, _ in api.calls)
