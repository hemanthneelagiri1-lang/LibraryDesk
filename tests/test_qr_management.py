import uuid
import pytest
from app import create_app
from config import Config, TestConfig
from database.migrations import run_migrations
from services.auth_service import AuthService
from services.book_service import BookService
from services.loan_service import LoanService
from services.qr_service import QRService


@pytest.fixture(scope="module")
def qr_app():
    run_migrations(TestConfig)
    app = create_app(TestConfig)
    app.config["TESTING"] = True
    return app


def test_qr_copy_creation_svg_and_idempotency(monkeypatch, qr_app):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)
    uid = uuid.uuid4().hex[:6].upper()
    ok, book_id = BookService.create_book(
        f"QR Physics {uid}", "Author QR", "Pub", "ECE", 2024, 3, "QR-A1", f"978-{uid}-QR1", department="ECE"
    )
    assert ok

    copies = QRService.get_copies_for_book(book_id)
    assert len(copies) == 3
    tokens = {c["qr_token"] for c in copies}
    codes = {c["copy_code"] for c in copies}
    assert len(tokens) == 3
    assert len(codes) == 3

    svg = QRService.generate_qr_svg(copies[0]["qr_token"])
    assert "<svg" in svg and "<path" in svg

    # Idempotent bulk generation creates 0 duplicates for already-synced books
    ok_g, added = QRService.generate_missing_copies_for_book(book_id)
    assert ok_g and added == 0
    assert len(QRService.get_copies_for_book(book_id)) == 3


def test_qr_scan_issue_return_lost_sync_and_privacy(monkeypatch, qr_app):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)
    uid = uuid.uuid4().hex[:6].upper()

    ok_s, sid = AuthService.register_student_account(
        f"QRS{uid}", "QR Student", f"qrs_{uid.lower()}@college.edu", "9876543210", "CSE", 2, "Pass1234"
    )
    assert ok_s
    ok_b, bid = BookService.create_book(
        f"QR Algo {uid}", "Cormen", "MIT", "CSE", 2022, 2, "QR-B2", f"978-{uid}-QR2", department="CSE"
    )
    assert ok_b

    copies = QRService.get_copies_for_book(bid)
    c1, c2 = copies[0], copies[1]

    # Issue specifically copy c1
    oki, loan_res = LoanService.issue_book(sid, bid, copy_id=c1["id"])
    assert oki
    assert loan_res["copy_id"] == c1["id"]

    # Student lookup must NOT include borrower PII
    client = qr_app.test_client()
    client.post("/student/login", data={"identifier": f"QRS{uid}", "password": "Pass1234"})
    res_stu = client.get(f"/qr/lookup?token={c1['qr_token']}")
    assert res_stu.status_code == 200
    data_stu = res_stu.get_json()
    assert data_stu["found"] is True
    assert data_stu["status"] == "ISSUED"
    assert "borrower_name" not in data_stu
    assert "active_loan_id" not in data_stu

    # Student blocked from admin QR management
    assert client.get("/qr/manage", follow_redirects=False).status_code == 403
    assert client.get("/books/qr-labels", follow_redirects=False).status_code == 403

    # Return loan -> c1 returns to AVAILABLE
    okr, _ = LoanService.return_book(loan_res["loan_id"])
    assert okr
    c1_after = QRService.lookup_by_token_or_code(c1["copy_code"], include_borrower=True)
    assert c1_after["status"] == "AVAILABLE"
    assert BookService.get_book_by_id(bid).available_copies == 2

    # Mark c2 as LOST -> total_copies becomes 1, available_copies becomes 1
    ok_lost, _ = QRService.update_copy_status(c2["id"], "LOST", "Reported missing")
    assert ok_lost
    book_after_lost = BookService.get_book_by_id(bid)
    assert book_after_lost.total_copies == 1
    assert book_after_lost.available_copies == 1

    # Restore c2 to AVAILABLE -> restored to 2/2
    ok_rest, _ = QRService.update_copy_status(c2["id"], "AVAILABLE", "Found on shelf")
    assert ok_rest
    book_restored = BookService.get_book_by_id(bid)
    assert book_restored.total_copies == 2
    assert book_restored.available_copies == 2
