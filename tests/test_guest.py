import json
import threading
import urllib.error
import urllib.request
from datetime import date

import pytest

from adjuster import guest, intake, prices, web
from adjuster.box import Box
from adjuster.state import State
from tests.fakes import FakeBoxAPI

TODAY = date(2026, 12, 28)
INBOX = "adjuster@example.test"
RECEIPT = """COSTCO WHOLESALE
Order #1190412870
Order Date: 12/15/2026
TCL 75" Class QM6K 4K TV   $999.99
https://www.costco.com/p/-/4000364018
Total $999.99
"""


class FakeMail:
    def __init__(self, msgs):
        self.msgs = {m["message_id"]: m for m in msgs}
        self.replies = []

    def __call__(self, method, path, body=None, raw=False, **_):
        if method == "GET" and "/messages?" in path:
            return {"messages": [{k: v for k, v in m.items() if k != "text"} for m in self.msgs.values()]}
        if method == "POST" and path.endswith("/reply"):
            self.replies.append((path, body))
            return {"ok": True}
        if method == "GET":
            mid = urllib.request.unquote(path.rsplit("/", 1)[1])
            return self.msgs[mid]
        raise AssertionError(path)


def mail(mid, subject, frm="judge@example.test", text=RECEIPT):
    return {"message_id": mid, "subject": subject, "from": f"Judge <{frm}>", "labels": ["received"], "text": text}


def at(cents):
    return lambda o: (prices.Price(url=o["url"], cents=cents, source="json-ld"), {})


@pytest.fixture
def env():
    api = FakeBoxAPI()
    st = State(":memory:")
    st.add_guest("ADJ-AB12")
    return api, Box(call=api), st


def test_coded_email_runs_every_step_and_answers(env):
    api, box, st = env
    fm = FakeMail([mail("m1", "My receipt ADJ-AB12")])
    assert guest.poll(st, box, INBOX, None, at(79999), TODAY, call=fm) == ["ADJ-AB12"]
    s = guest.public(st, "ADJ-AB12", INBOX)
    assert s["status"] == "done"
    assert [x["key"] for x in s["steps"]] == ["received", "read", "rule", "price", "filed", "replied"]
    assert all(x["done"] for x in s["steps"])
    r = s["result"]
    assert r["headline"] == "$200.00 back" and "14 Jan 2027" in r["by"] and "$200.00 difference" in r["message"]
    assert "never files anything for a guest" in r["fine"]


def test_guest_files_go_to_guests_folder_never_the_owners_records(env):
    api, box, st = env
    guest.poll(st, box, INBOX, None, at(79999), TODAY, call=FakeMail([mail("m1", "ADJ-AB12")]))
    folder = api.folder_id("Adjuster", "Guests", "ADJ-AB12")
    assert sorted(api.names(folder)) == ["answer.txt", "email-ADJ-AB12.txt"]
    assert st.orders() == []


def test_reply_goes_to_that_email_and_masks_nothing_it_shouldnt(env):
    api, box, st = env
    fm = FakeMail([mail("m1", "ADJ-AB12")])
    guest.poll(st, box, INBOX, None, at(79999), TODAY, call=fm)
    (path, body), = fm.replies
    assert path.endswith("/messages/m1/reply") and "$200.00 back" in body["text"]
    page = json.dumps(guest.public(st, "ADJ-AB12", INBOX), ensure_ascii=False)
    assert "judge@example.test" not in page and "j•••@example.test" in page


def test_no_drop_and_no_price_are_said_plainly(env):
    api, box, st = env
    guest.poll(st, box, INBOX, None, at(99999), TODAY, call=FakeMail([mail("m1", "ADJ-AB12")]))
    assert guest.public(st, "ADJ-AB12", INBOX)["result"]["headline"] == "No drop today"
    st.add_guest("ADJ-CD34")
    guest.poll(st, box, INBOX, None, at(None), TODAY, call=FakeMail([mail("m2", "ADJ-CD34")]))
    assert guest.public(st, "ADJ-CD34", INBOX)["result"]["headline"] == "No price today"


def test_unknown_store_and_missing_details(env):
    api, box, st = env
    guest.poll(st, box, INBOX, None, at(1), TODAY,
               call=FakeMail([mail("m1", "ADJ-AB12", text="BEST BUY\nOrder #BBY01-99\nTV $500.00\n")]))
    assert guest.public(st, "ADJ-AB12", INBOX)["result"]["headline"] == "Not a store it watches yet"


def test_email_without_a_live_code_is_left_alone(env):
    api, box, st = env
    fm = FakeMail([mail("m1", "hello"), mail("m2", "ADJ-ZZ99"), mail("m3", "ADJ-AB12 again")])
    guest.poll(st, box, INBOX, None, at(79999), TODAY, call=fm)
    assert st.mail_known("m3") and not st.mail_known("m1") and not st.mail_known("m2")
    assert len(fm.replies) == 1


def test_no_polling_when_nobody_is_waiting():
    st = State(":memory:")
    assert guest.poll(st, None, INBOX, None, None, TODAY, call=lambda *a, **k: pytest.fail("no inbox call")) == []


def test_daily_cap_per_sender(env):
    api, box, st = env
    for i in range(guest.PER_SENDER_PER_DAY):
        st.add_guest(f"ADJ-X{i}X{i}")
        st.guest_sender(f"ADJ-X{i}X{i}", "judge@example.test", TODAY.isoformat())
    fm = FakeMail([mail("m1", "ADJ-AB12")])
    guest.poll(st, box, INBOX, None, at(79999), TODAY, call=fm)
    assert fm.replies == [] and "Daily limit" in guest.public(st, "ADJ-AB12", INBOX)["message"]


def test_a_failure_ends_the_session_instead_of_hanging(env):
    api, box, st = env

    def boom(o):
        raise RuntimeError("x")
    box.upload = lambda *a, **k: (_ for _ in ()).throw(OSError("box down"))
    guest.poll(st, box, INBOX, None, boom, TODAY, call=FakeMail([mail("m1", "ADJ-AB12")]))
    s = guest.public(st, "ADJ-AB12", INBOX)
    assert s["status"] == "done" and "Something went wrong" in s["message"]


def test_owner_intake_leaves_coded_emails_to_the_guest_flow():
    api = FakeBoxAPI()
    box, st = Box(call=api), State(":memory:")
    folder = box.ensure_path("Adjuster", "Receipts")
    fm = FakeMail([mail("m1", "ADJ-AB12", frm="owner@example.test")])
    intake.mail_to_box(box, st, folder, TODAY, inbox=INBOX, owners=("owner@example.test",), call=fm)
    assert not st.mail_known("m1") and api.names(folder) == []


def test_codes_are_readable_and_found_in_subjects():
    c = guest.new_code()
    assert c.startswith("ADJ-") and len(c) == 8 and not set(c[4:]) & set("01IO")
    assert guest.codes_in("Fwd: order adj-ab12 thanks") == ["ADJ-AB12"]
    assert guest.mask("judge@example.test") == "j•••@example.test"


# ---------- the website ----------

@pytest.fixture
def site(tmp_path):
    db = str(tmp_path / "s.db")
    kicked = []
    agent = web.Agent(inbox=INBOX, poll=lambda: kicked.append(1), state=lambda: State(db))
    web.Handler.agent = agent
    srv = web.ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", db, kicked
    srv.shutdown()


def req(url, method="GET"):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method=method, data=b"" if method == "POST" else None)) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_site_hands_out_a_code_and_reports_progress(site):
    base, db, kicked = site
    code, body = req(base + "/api/try", "POST")
    s = json.loads(body)
    assert code == 200 and s["status"] == "waiting" and s["inbox"] == INBOX and s["code"] in s["message"]
    code, body = req(base + f"/api/try/{s['code']}")
    assert code == 200 and json.loads(body)["code"] == s["code"]
    assert req(base + "/api/try/ADJ-9999")[0] == 404


def test_site_limits_codes_per_visitor(site):
    base, *_ = site
    for _ in range(web.PER_IP_PER_HOUR):
        assert req(base + "/api/try", "POST")[0] == 200
    assert req(base + "/api/try", "POST")[0] == 429


def test_site_serves_pages_but_nothing_outside_web(site):
    base, *_ = site
    assert req(base + "/")[0] == 200 and b"Get paid when the price drops" in req(base + "/")[1]
    assert req(base + "/try.html")[0] == 200 and req(base + "/samples/costco-sectional.png")[0] == 200
    assert req(base + "/../adjuster/gateway.py")[0] == 404
    assert req(base + "/%2e%2e/pyproject.toml")[0] == 404


def test_activity_shows_no_order_numbers_or_addresses(site):
    base, db, _ = site
    st = State(db)
    st.add_order(receipt_file_id="1", receipt_name="r.txt", store="costco", item="TV", order_no="1190412870",
                 price_paid_cents=99999, bought="2026-12-15", window_end="2027-01-14", url="u", status="watching")
    st.log("wake", "Checked Box and the inbox. Nothing new.")
    st.log("wake", "Ignored 1 email not from the owner.")
    a = json.loads(req(base + "/api/activity")[1])
    assert a["watching"] == 1 and a["orders"][0]["item"] == "TV" and "1190412870" not in json.dumps(a)
    assert len(a["events"]) == 2 and a["wakeups"] >= 1


def test_samples_are_marked_demo_and_read_as_the_store():
    from pathlib import Path
    from adjuster import receipt
    for f in (Path(web.WEB) / "samples").glob("*.txt"):
        t = f.read_text(encoding="utf-8")
        assert t.startswith("DEMO RECEIPT")
        o = receipt.read(t, None, TODAY)
        assert o.store in ("costco", "nike", "target") and not o.missing(), (f.name, o)


def test_attachment_is_fetched_from_agentmails_download_link_only():
    note = json.dumps({"attachment_id": "a1", "download_url": "https://cdn.agentmail.to/x/receipt.png?sig=1"}).encode()
    got = []
    data = intake.attachment(lambda *a, **k: note, INBOX, "m1", "a1", get=lambda u: got.append(u) or b"PNG")
    assert data == b"PNG" and got == ["https://cdn.agentmail.to/x/receipt.png?sig=1"]
    for bad in ("https://evil.test/x.png", "http://cdn.agentmail.to/x.png", "https://agentmail.to.evil.test/x"):
        with pytest.raises(ValueError):
            intake.attachment(lambda *a, **k: json.dumps({"download_url": bad}).encode(), INBOX, "m1", "a1",
                              get=lambda u: pytest.fail("must not fetch"))
    assert intake.attachment(lambda *a, **k: b"\x89PNG raw", INBOX, "m1", "a1") == b"\x89PNG raw"



def test_the_page_links_the_answer_and_it_reads_back_from_box(env):
    api, box, st = env
    guest.poll(st, box, INBOX, None, at(79999), TODAY, call=FakeMail([mail("m1", "ADJ-AB12")]))
    filed = next(x for x in guest.public(st, "ADJ-AB12", INBOX)["steps"] if x["key"] == "filed")
    assert filed["link"] == "api/try/ADJ-AB12/answer"
    af = guest.answer_file(st, "ADJ-AB12")
    assert api.files[af["id"]]["name"] == "answer.txt" and api.files[af["id"]]["sha1"] == af["sha1"]
    assert "answer_file" not in json.dumps(guest.public(st, "ADJ-AB12", INBOX))


def test_site_reads_the_answer_back_from_box_and_checks_its_sha1(tmp_path):
    db = str(tmp_path / "a.db")
    api = FakeBoxAPI()
    st = State(db)
    st.add_guest("ADJ-AB12")
    guest.poll(st, Box(call=api), INBOX, None, at(79999), TODAY, call=FakeMail([mail("m1", "ADJ-AB12")]))
    web.Handler.agent = web.Agent(inbox=INBOX, poll=lambda: None, state=lambda: State(db), box=lambda: Box(call=api))
    srv = web.ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        code, body = req(base + "/api/try/ADJ-AB12/answer")
        text = body.decode()
        assert code == 200 and "Read from Box just now" in text and "(the same file)" in text and "$200.00 back" in text
        af = guest.answer_file(st, "ADJ-AB12")
        api.files[af["id"]]["data"] = b"changed"
        assert "(DIFFERENT)" in req(base + "/api/try/ADJ-AB12/answer")[1].decode()
        assert req(base + "/api/try/ADJ-ZZ99/answer")[0] == 404
    finally:
        srv.shutdown()
