from datetime import date

import pytest

from adjuster import intake
from adjuster.box import Box
from adjuster.state import State
from tests.fakes import FakeBoxAPI

TODAY = date(2026, 12, 27)

COSTCO = b"""COSTCO WHOLESALE
Order #1187654321
Order Date: 12/13/2026
Samsung 77" Class S90D OLED 4K TV   $1,899.99
https://www.costco.com/samsung-77-s90d-oled.product.4000312345.html
Total $2,056.74
"""


@pytest.fixture
def env():
    api = FakeBoxAPI()
    box, st = Box(call=api), State(":memory:")
    folder = box.ensure_path("Adjuster", "Receipts")
    return api, box, st, folder


def test_first_run_creates_the_box_folders(env):
    api, box, st, _ = env
    out = intake.run(box, st, today=TODAY)
    assert api.folder_id("Adjuster", "Receipts")
    assert out["processed"] == [] and out["receipts_folder"].startswith("https://app.box.com/folder/")


def test_receipt_becomes_a_watched_order_with_its_window(env):
    api, box, st, folder = env
    api.add_file(folder, "tv.txt", COSTCO)
    r = intake.run(box, st, today=TODAY)["processed"][0]
    assert r["status"] == "watching" and r["window_end"] == "2027-01-12" and r["price_paid"] == "$1,899.99"
    assert st.orders("watching")[0]["order_no"] == "1187654321"


def test_status_note_is_filed_beside_the_receipt_with_box_sha1(env):
    api, box, st, folder = env
    api.add_file(folder, "tv.txt", COSTCO)
    r = intake.run(box, st, today=TODAY)["processed"][0]
    assert "tv.status-1-watching.txt" in api.names(folder)
    assert len(r["status_file"]["sha1"]) == 40
    body = next(f["data"] for f in api.files.values() if f["name"] == "tv.status-1-watching.txt").decode()
    assert "window closes on 2027-01-12 (16 days left)" in body
    assert "customerservice.costco.com" in body


def test_second_wake_does_not_reprocess(env):
    api, box, st, folder = env
    api.add_file(folder, "tv.txt", COSTCO)
    intake.run(box, st, today=TODAY)
    uploads = sum(1 for m, p in api.calls if p == "/upload/files/content")
    assert intake.run(box, st, today=TODAY)["processed"] == []
    assert sum(1 for m, p in api.calls if p == "/upload/files/content") == uploads


def test_agent_never_edits_box_files(env):
    api, box, st, folder = env
    api.add_file(folder, "tv.txt", COSTCO)
    intake.run(box, st, today=TODAY)
    assert all(m in ("GET", "POST") for m, _ in api.calls)


def test_old_purchase_is_too_late(env):
    api, box, st, folder = env
    api.add_file(folder, "old.txt", COSTCO.replace(b"12/13/2026", b"10/01/2026"))
    assert intake.run(box, st, today=TODAY)["processed"][0]["status"] == "too-late"


def test_unknown_store_is_unsupported(env):
    api, box, st, folder = env
    api.add_file(folder, "w.txt", b"WALMART\nOrder #998877\n12/20/2026\nToaster $29.99\n")
    r = intake.run(box, st, today=TODAY)["processed"][0]
    assert r["status"] == "unsupported" and "w.status-1-unsupported.txt" in api.names(folder)


def test_missing_link_asks_for_it_then_a_note_completes_the_order(env):
    api, box, st, folder = env
    api.add_file(folder, "tv.txt", COSTCO.replace(b"https://www.costco.com/samsung-77-s90d-oled.product.4000312345.html", b""))
    r = intake.run(box, st, today=TODAY)["processed"][0]
    assert r["status"] == "needs-info" and r["missing"] == ["product link"]
    api.add_file(folder, "tv link.txt",
                 b"Costco order 1187654321\nhttps://www.costco.com/samsung-77-s90d-oled.product.4000312345.html\n")
    r2 = intake.run(box, st, today=TODAY)["processed"][0]
    assert r2["status"] == "watching" and r2["order_id"] == r["order_id"]
    assert "tv.status-2-watching.txt" in api.names(folder)
    assert len(st.orders()) == 1


def test_unreadable_file_gets_a_note(env):
    api, box, st, folder = env
    api.add_file(folder, "receipt.docx", b"PK\x03\x04")
    r = intake.run(box, st, today=TODAY)["processed"][0]
    assert r["status"] == "unreadable" and "receipt.status-1-unreadable.txt" in api.names(folder)


def test_empty_file_is_unreadable(env):
    api, box, st, folder = env
    api.add_file(folder, "blank.txt", b"   ")
    assert intake.run(box, st, today=TODAY)["processed"][0]["status"] == "unreadable"


def test_status_files_and_subfolders_are_not_read_as_receipts(env):
    api, box, st, folder = env
    api.add_file(folder, "x.status-1-watching.txt", COSTCO)
    box.ensure_folder("Old", folder)
    assert intake.run(box, st, today=TODAY)["processed"] == []


def test_many_receipts_in_one_wake(env):
    api, box, st, folder = env
    for i in range(5):
        api.add_file(folder, f"r{i}.txt", COSTCO.replace(b"1187654321", f"11876543{i:02d}".encode()))
    out = intake.run(box, st, today=TODAY)["processed"]
    assert [r["status"] for r in out] == ["watching"] * 5


# ---------- forwarded emails ----------

class FakeMail:
    def __init__(self, msgs, full=None, attach=None):
        self.msgs, self.full, self.attach, self.calls = msgs, full or {}, attach or {}, []

    def __call__(self, method, path, body=None, raw=False, **_):
        self.calls.append((method, path))
        if path.endswith("/messages?limit=50"):
            return {"messages": self.msgs}
        if "/attachments/" in path:
            return self.attach[path.rsplit("/", 1)[1]]
        return self.full[path.rsplit("/", 1)[1]]


def test_owner_forward_is_saved_to_box_then_read(env):
    api, box, st, folder = env
    mail = FakeMail([{"message_id": "m1abcdef", "from": "Ada <ada@example.com>", "labels": ["received"]}],
                    {"m1abcdef": {"subject": "Fwd: Your Costco order", "text": COSTCO.decode(),
                                  "attachments": [{"filename": "receipt.pdf", "attachment_id": "a1",
                                                   "content_type": "application/pdf"}]}},
                    {"a1": b"%PDF-1.4"})
    fwd = intake.mail_to_box(box, st, folder, TODAY, inbox="adj@agentmail.to",
                             owners=("ada@example.com",), call=mail)
    assert fwd[0]["result"] == "saved" and len(fwd[0]["files"]) == 2
    assert any(n.startswith("email-2026-12-27-Fwd-Your-Costco-order") for n in api.names(folder))
    assert intake.mail_to_box(box, st, folder, TODAY, inbox="adj@agentmail.to",
                              owners=("ada@example.com",), call=mail) == []


def test_stranger_email_is_never_saved(env):
    api, box, st, folder = env
    mail = FakeMail([{"message_id": "m2", "from": "scam@evil.test", "labels": ["received"]}])
    fwd = intake.mail_to_box(box, st, folder, TODAY, inbox="adj@agentmail.to",
                             owners=("ada@example.com",), call=mail)
    assert fwd[0]["result"] == "ignored: not the owner"
    assert api.names(folder) == [] and len(mail.calls) == 1


def test_sent_mail_is_not_treated_as_a_forward(env):
    api, box, st, folder = env
    mail = FakeMail([{"message_id": "m3", "from": "ada@example.com", "labels": ["sent"]}])
    assert intake.mail_to_box(box, st, folder, TODAY, inbox="adj@agentmail.to",
                              owners=("ada@example.com",), call=mail) == []


def test_no_inbox_configured_means_no_mail_calls(env):
    _, box, st, folder = env
    assert intake.mail_to_box(box, st, folder, TODAY, inbox="", call=None) == []


def test_sender_parsing():
    assert intake.sender({"from": "Ada Lovelace <ADA@Example.com>"}) == "ada@example.com"
    assert intake.sender({"from": "ada@example.com"}) == "ada@example.com"
