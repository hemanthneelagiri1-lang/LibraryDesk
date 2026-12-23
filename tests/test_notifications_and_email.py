import smtplib
import uuid
import pytest
from app import create_app
from config import Config, TestConfig
from database.migrations import run_migrations
from services.auth_service import AuthService
from services.book_service import BookService
from services.email_service import EmailService
from services.loan_service import LoanService
from services.notification_service import NotificationService


@pytest.fixture(scope="module")
def notif_app():
    run_migrations(TestConfig)
    app = create_app(TestConfig)
    app.config["TESTING"] = True
    return app


def test_student_notifications_privacy_and_read_controls(monkeypatch, notif_app):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)
    uid = uuid.uuid4().hex[:6].upper()

    ok1, sid1 = AuthService.register_student_account(
        f"N1{uid}", "Notif Student One", f"n1_{uid.lower()}@college.edu", "9876543210", "CSE", 2, "Pass1234"
    )
    ok2, sid2 = AuthService.register_student_account(
        f"N2{uid}", "Notif Student Two", f"n2_{uid.lower()}@college.edu", "9876543211", "IT", 3, "Pass1234"
    )
    assert ok1 and ok2

    n1_id = NotificationService.create_notification(
        sid1, "ISSUE", f"Book Issued {uid}", "You borrowed Test Book.", dedup_key=f"test_n1_{uid}"
    )
    # Duplicate dedup_key must be ignored cleanly
    NotificationService.create_notification(
        sid1, "ISSUE", f"Book Issued {uid}", "Duplicate should be ignored.", dedup_key=f"test_n1_{uid}"
    )
    n2_id = NotificationService.create_notification(
        sid2, "FINE", f"Private Fine {uid}", "Private notice for student 2.", dedup_key=f"test_n2_{uid}"
    )

    assert NotificationService.get_unread_count(sid1) == 1
    assert NotificationService.get_unread_count(sid2) == 1

    # Student 1 cannot mark Student 2's notification as read
    assert NotificationService.mark_as_read(n2_id, sid1) is False
    assert NotificationService.get_unread_count(sid2) == 1

    client = notif_app.test_client()
    client.post("/student/login", data={"identifier": f"N1{uid}", "password": "Pass1234"})

    page = client.get("/student/notifications")
    assert page.status_code == 200
    assert f"Book Issued {uid}".encode() in page.data
    assert f"Private Fine {uid}".encode() not in page.data

    # Mark all read
    client.post("/student/notifications/read-all", follow_redirects=True)
    assert NotificationService.get_unread_count(sid1) == 0


def test_email_sending_dedup_preferences_and_failure_safety(monkeypatch, notif_app):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)
    monkeypatch.setattr(Config, "TESTING", True, raising=False)
    uid = uuid.uuid4().hex[:6].upper()
    ok_s, sid = AuthService.register_student_account(
        f"EM{uid}", "Email Student", f"em_{uid.lower()}@college.edu", "9876543210", "ECE", 2, "Pass1234"
    )
    ok_b, bid = BookService.create_book(
        f"Email Book {uid}", "Author", "Pub", "ECE", 2024, 2, "EM-1", f"978-{uid}-EM1", department="ECE"
    )
    assert ok_s and ok_b

    # Test 1: Disabled SMTP never blocks normal book issue
    monkeypatch.setattr(Config, "MAIL_ENABLED", False)
    oki, loan_res = LoanService.issue_book(sid, bid)
    assert oki
    assert NotificationService.get_unread_count(sid) >= 1

    # Test 2: Mocked SMTP sends email & deduplicates repeat calls
    sent_calls = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=10):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def starttls(self):
            pass
        def login(self, u, p):
            pass
        def sendmail(self, frm, to, msg):
            sent_calls.append((frm, to))

    monkeypatch.setattr(Config, "MAIL_ENABLED", True)
    monkeypatch.setattr(Config, "SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)

    dk = f"dedup_{uid}"
    st1 = EmailService.send_notification_email(
        f"em_{uid.lower()}@college.edu", "ISSUE", "Test Subject", "Title", "Body text",
        student_id=sid, dedup_key=dk, async_send=False
    )
    st2 = EmailService.send_notification_email(
        f"em_{uid.lower()}@college.edu", "ISSUE", "Test Subject", "Title", "Body text",
        student_id=sid, dedup_key=dk, async_send=False
    )
    assert st1 == "SENT"
    assert st2 == "DUPLICATE_SKIPPED"
    assert len(sent_calls) == 1

    # Test 3: Failing SMTP logs FAILED safely and never raises
    class BrokenSMTP:
        def __init__(self, *args, **kwargs):
            raise ConnectionRefusedError("SMTP server down")

    monkeypatch.setattr(smtplib, "SMTP", BrokenSMTP)
    st_fail = EmailService.send_notification_email(
        f"em_{uid.lower()}@college.edu", "RETURN", "Fail Subject", "Title", "Body",
        student_id=sid, dedup_key=f"fail_{uid}", async_send=False
    )
    assert st_fail == "FAILED"
    logs, _ = EmailService.get_email_logs(status="FAILED")
    assert any(l["dedup_key"] == f"fail_{uid}" for l in logs)

    # Test 4: Admin preference disable skips email
    EmailService.update_preference("ANNOUNCEMENT", False)
    st_skip = EmailService.send_notification_email(
        f"em_{uid.lower()}@college.edu", "ANNOUNCEMENT", "Skipped", "Title", "Body",
        student_id=sid, dedup_key=f"skip_{uid}", async_send=False
    )
    assert st_skip == "SKIPPED"
    EmailService.update_preference("ANNOUNCEMENT", True)
