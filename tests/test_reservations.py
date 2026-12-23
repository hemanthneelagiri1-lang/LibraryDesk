import uuid
import pytest
from app import create_app
from config import Config, TestConfig
from database.migrations import run_migrations
from database.connection import get_db_cursor
from services.auth_service import AuthService
from services.book_service import BookService
from services.loan_service import LoanService
from services.reservation_service import ReservationService


@pytest.fixture(scope="module")
def res_app():
    run_migrations(TestConfig)
    app = create_app(TestConfig)
    app.config["TESTING"] = True
    return app


def _make_student(prefix, uid):
    code = f"{prefix}{uid}"
    email = f"{code.lower()}@college.edu"
    ok, sid = AuthService.register_student_account(
        code, f"Student {code}", email, "9876543210", "CSE", 2, "Pass1234"
    )
    assert ok
    return sid, code


def test_immediate_reservation_and_fulfillment(monkeypatch, res_app):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)
    uid = uuid.uuid4().hex[:6].upper()
    sid, code = _make_student("RESA", uid)
    okb, bid = BookService.create_book(f"Reserve Book {uid}", "Author", "Pub", "CSE", 2024, 1, "S-1", f"978-{uid}-R1")
    assert okb

    # Reserve available book -> READY_FOR_PICKUP and available_copies becomes 0
    ok, res = ReservationService.reserve_book(sid, bid)
    assert ok
    assert res["status"] == "READY_FOR_PICKUP"
    assert BookService.get_book_by_id(bid).available_copies == 0

    # Issuing the book to the holding student fulfills reservation without double-decrement
    oki, loan_res = LoanService.issue_book(sid, bid)
    assert oki
    assert BookService.get_book_by_id(bid).available_copies == 0

    my_res = ReservationService.get_student_reservations(sid)
    assert any(r.id == res["reservation_id"] and r.status == "FULFILLED" for r in my_res)


def test_fifo_queue_return_allocation_cancellation_and_expiry(monkeypatch, res_app):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)
    uid = uuid.uuid4().hex[:6].upper()
    sid_a, _ = _make_student("QA", uid)
    sid_b, code_b = _make_student("QB", uid)
    sid_c, code_c = _make_student("QC", uid)

    okb, bid = BookService.create_book(f"Queue Book {uid}", "Author", "Pub", "CSE", 2024, 1, "Q-1", f"978-{uid}-Q1")
    assert okb

    # Student A borrows the only copy
    oki, loan_a = LoanService.issue_book(sid_a, bid)
    assert oki
    assert BookService.get_book_by_id(bid).available_copies == 0

    # Student B and Student C join FIFO queue
    ok_b, res_b = ReservationService.reserve_book(sid_b, bid)
    ok_c, res_c = ReservationService.reserve_book(sid_c, bid)
    assert ok_b and res_b["status"] == "QUEUED" and res_b["queue_position"] == 1
    assert ok_c and res_c["status"] == "QUEUED" and res_c["queue_position"] == 2

    # Student A returns book -> Student B gets READY_FOR_PICKUP, available_copies remains 0
    okr, _ = LoanService.return_book(loan_a["loan_id"])
    assert okr
    assert BookService.get_book_by_id(bid).available_copies == 0

    b_list = ReservationService.get_student_reservations(sid_b)
    c_list = ReservationService.get_student_reservations(sid_c)
    assert b_list[0].status == "READY_FOR_PICKUP"
    assert c_list[0].status == "QUEUED" and c_list[0].queue_position == 1

    # Student C cannot cancel Student B's reservation
    client = res_app.test_client()
    client.post("/student/login", data={"identifier": code_c, "password": "Pass1234"})
    unauth_cancel = client.post(
        f"/student/reservations/cancel/{res_b['reservation_id']}", follow_redirects=True
    )
    assert unauth_cancel.status_code == 200
    assert b"do not have permission" in unauth_cancel.data

    # Simulate expiry of Student B's hold -> promotes Student C to READY_FOR_PICKUP
    with get_db_cursor(commit=True) as (cursor, _):
        cursor.execute(
            "UPDATE reservations SET expires_at = DATE_SUB(NOW(), INTERVAL 1 HOUR) WHERE id = %s",
            (res_b["reservation_id"],),
        )
    expired_cnt = ReservationService.expire_overdue_reservations(book_id=bid)
    assert expired_cnt == 1

    b_after = ReservationService.get_student_reservations(sid_b)
    c_after = ReservationService.get_student_reservations(sid_c)
    assert b_after[0].status == "EXPIRED"
    assert c_after[0].status == "READY_FOR_PICKUP"

    # Student C cancels their READY_FOR_PICKUP -> available_copies restored to 1
    ok_can, _ = ReservationService.cancel_reservation(res_c["reservation_id"], actor_student_id=sid_c)
    assert ok_can
    assert BookService.get_book_by_id(bid).available_copies == 1

