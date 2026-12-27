import pytest

from adjuster import gateway
from adjuster.box import Box
from adjuster.state import State
from tests.fakes import FakeBoxAPI


def test_ensure_folder_reuses_existing_on_409():
    api = FakeBoxAPI()
    a = Box(call=api).ensure_path("Adjuster", "Receipts")
    b = Box(call=api).ensure_path("Adjuster", "Receipts")
    assert a == b and len(api.folders) == 3


def test_upload_round_trip_and_sha1():
    api, box = FakeBoxAPI(), None
    box = Box(call=api)
    up = box.upload("0", "note.txt", "café €5".encode())
    assert box.download(up["id"]).decode() == "café €5"
    import hashlib
    assert up["sha1"] == hashlib.sha1("café €5".encode()).hexdigest()


def test_upload_never_overwrites():
    box = Box(call=FakeBoxAPI())
    box.upload("0", "a.txt", b"1")
    with pytest.raises(gateway.GatewayError) as e:
        box.upload("0", "a.txt", b"2")
    assert e.value.status == 409


def test_list_items_pages_past_200():
    api = FakeBoxAPI()
    for i in range(450):
        api.add_file("0", f"f{i}.txt", b"x")
    assert len(Box(call=api).list_items("0")) == 450


def test_filename_quotes_cannot_break_the_upload():
    api = FakeBoxAPI()
    up = Box(call=api).upload("0", 'a"b\r\nc.txt', b"ok")
    assert api.files[up["id"]]["data"] == b"ok"


def test_other_folder_errors_are_raised():
    def call(*a, **k):
        raise gateway.GatewayError(403, "endpoint is not supported by the Box connector")
    with pytest.raises(gateway.GatewayError):
        Box(call=call).ensure_folder("X")


def test_state_round_trip(tmp_path):
    st = State(tmp_path / "s.db")
    oid = st.add_order(store="costco", order_no="ABC123", status="watching", price_paid_cents=100)
    st.mark_file("f1", "r.txt", "owner", "watching")
    st2 = State(tmp_path / "s.db")  # a fresh wake reads the same disk
    assert st2.file_known("f1") and st2.find_order("costco", "abc123")["id"] == oid
    st2.update_order(oid, status="claimed")
    assert st2.order(oid)["status_seq"] == 2 and st2.orders("claimed")[0]["id"] == oid


def test_find_order_needs_store_and_number():
    st = State(":memory:")
    st.add_order(store="costco", order_no="", status="needs-info")
    assert st.find_order("costco", "") is None
