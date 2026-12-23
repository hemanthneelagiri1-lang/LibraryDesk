import re
import uuid
import pytest
from app import create_app
from config import Config, TestConfig
from database.connection import get_db_cursor
from database.migrations import run_migrations
from services.auth_service import AuthService
from services.loan_service import LoanService
from services.mobile_connect_service import MobileConnectService
from services.notification_service import NotificationService
from services.student_service import StudentService
from utils.rate_limit import reset_rate_limits


@pytest.fixture(scope="module")
def mc_app():
    run_migrations(TestConfig)
    app = create_app(TestConfig)
    app.config["TESTING"] = True
    return app


def _patch_test_db(monkeypatch):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)
    reset_rate_limits()


def test_vista_blue_and_blue_oxford_palette_restored(monkeypatch, mc_app):
    _patch_test_db(monkeypatch)
    client = mc_app.test_client()

    for asset in (
        "/static/css/style.css",
        "/static/css/components.css",
        "/static/css/animations.css",
        "/static/css/home.css",
        "/static/css/overview.css",
    ):
        res = client.get(asset)
        assert res.status_code == 200
        css = res.data.decode("utf-8").lower()
        assert "#064734" not in css
        assert "#0faf83" not in css
        assert "#087653" not in css
        assert "#e9fbf3" not in css

    style_css = client.get("/static/css/style.css").data.decode("utf-8").upper()
    assert "#92ACFF" in style_css
    assert "#0E0929" in style_css


def test_student_and_staff_simplified_navigation_dashboards(monkeypatch, mc_app):
    _patch_test_db(monkeypatch)
    uid = uuid.uuid4().hex[:6].lower()

    # 1. Student simplified dashboard & 9-item navigation
    stu_code = f"NAV{uid.upper()}"
    ok_s, _ = AuthService.register_student_account(
        stu_code, "Nav Student", f"nav_{uid}@college.edu", "9876543210", "CSE", 2, "Pass1234"
    )
    assert ok_s
    stu_client = mc_app.test_client()
    stu_client.post("/student/login", data={"identifier": stu_code, "password": "Pass1234"})

    s_dash = stu_client.get("/student/dashboard")
    assert s_dash.status_code == 200
    s_html = s_dash.data.decode("utf-8")
    for label in (
        "Browse Books",
        "Search Books",
        "My Borrowed Books",
        "My Reservations",
        "My Fines",
        "Notifications",
        "Digital Library",
        "Book Recommendations",
        "My Profile",
        "Connect My Phone",
    ):
        assert label in s_html

    # 2. Staff simplified grouped dashboard
    staff_user = f"navadm_{uid}"
    AuthService.create_user("Nav Librarian", staff_user, "AdminPass123", role="administrator", config_class=TestConfig)
    staff_client = mc_app.test_client()
    staff_client.post("/login", data={"login_type": "staff", "username": staff_user, "password": "AdminPass123"})

    a_dash = staff_client.get("/dashboard")
    assert a_dash.status_code == 200
    a_html = a_dash.data.decode("utf-8")
    for label in (
        "Daily Library Operations",
        "Issue a Book",
        "Return a Book",
        "Scan QR Code",
        "Manage Reservations",
        "Books and Students",
        "Manage Books",
        "Manage Physical Copies",
        "Manage Students",
        "Generate QR Labels",
        "Library Management",
        "Fine Management",
        "Digital Library",
        "Reports and Analytics",
        "Activity Logs",
        "Connect My Phone",
    ):
        assert label in a_html


def test_mobile_qr_connection_lifecycle_security_and_revocation(monkeypatch, mc_app):
    _patch_test_db(monkeypatch)
    uid = uuid.uuid4().hex[:6].lower()

    # Create two separate student accounts
    code1 = f"QR1{uid.upper()}"
    code2 = f"QR2{uid.upper()}"
    ok1, sid1 = AuthService.register_student_account(
        code1, "Owner Student", f"qr1_{uid}@college.edu", "9876543211", "CSE", 2, "Pass1234"
    )
    ok2, sid2 = AuthService.register_student_account(
        code2, "Other Student", f"qr2_{uid}@college.edu", "9876543212", "ECE", 3, "Pass1234"
    )
    assert ok1 and ok2

    # Unauthenticated guest sees quick-open QR, cannot POST /connect-phone/generate
    guest = mc_app.test_client()
    r_guest = guest.get("/connect-phone")
    assert r_guest.status_code == 200
    assert b"Open LibraryDesk on Your Phone" in r_guest.data
    r_gen_guest = guest.post("/connect-phone/generate", follow_redirects=False)
    assert r_gen_guest.status_code == 302

    # Desktop Owner generates pairing QR
    desktop = mc_app.test_client()
    desktop.post("/student/login", data={"identifier": code1, "password": "Pass1234"})
    r_pair = desktop.get("/connect-phone")
    assert r_pair.status_code == 200
    assert b"Pending Scan" in r_pair.data
    assert b"Expires in" in r_pair.data

    # Extract pairing ID from /connect-phone/status/<id> JS snippet and latest token
    html = r_pair.data.decode("utf-8")
    m = re.search(r"/connect-phone/status/(\d+)", html)
    assert m is not None
    pairing_id = int(m.group(1))

    r_status = desktop.get(f"/connect-phone/status/{pairing_id}")
    assert r_status.status_code == 200
    assert r_status.get_json()["status"] == "PENDING"

    # Generate a known raw token via service for exact URL verification & confirm raw token isn't stored in DB
    ok_tok, pairing_info = MobileConnectService.create_pairing_session("student", sid1, "127.0.0.1")
    assert ok_tok
    raw_token = pairing_info["raw_token"]
    new_pid = pairing_info["pairing_id"]

    with get_db_cursor(commit=False, dictionary=True) as (cursor, _):
        cursor.execute("SELECT token_hash FROM device_pairing_sessions WHERE id = %s", (new_pid,))
        db_row = cursor.fetchone()
        assert db_row["token_hash"] != raw_token
        assert len(db_row["token_hash"]) == 64

    # 1) Unauthenticated phone scan asks user to log in normally (never bypasses auth)
    phone_guest = mc_app.test_client()
    r_scan_guest = phone_guest.get(f"/connect-phone/{raw_token}")
    assert r_scan_guest.status_code == 200
    assert b"Sign In to Connect Your Phone" in r_scan_guest.data
    assert f"next=/connect-phone/{raw_token}".encode("utf-8") in r_scan_guest.data

    # 2) Different user logged in on phone is rejected with 403 Forbidden!
    other_phone = mc_app.test_client()
    other_phone.post("/student/login", data={"identifier": code2, "password": "Pass1234"})
    r_mismatch_get = other_phone.get(f"/connect-phone/{raw_token}")
    assert r_mismatch_get.status_code == 403
    assert b"belongs to a different LibraryDesk account" in r_mismatch_get.data

    r_mismatch_post = other_phone.post(
        f"/connect-phone/{raw_token}/confirm",
        data={"device_label": "Intruder Phone"},
    )
    assert r_mismatch_post.status_code == 403

    # 3) Rightful owner logs in on phone -> sees confirmation screen -> confirms pairing
    owner_phone = mc_app.test_client()
    owner_phone.post("/student/login", data={"identifier": code1, "password": "Pass1234"})
    r_ready = owner_phone.get(f"/connect-phone/{raw_token}")
    assert r_ready.status_code == 200
    assert b"Confirm Mobile Connection" in r_ready.data

    r_confirm = owner_phone.post(
        f"/connect-phone/{raw_token}/confirm",
        data={"device_label": "Owner Pixel Phone"},
    )
    assert r_confirm.status_code == 200
    assert b"Phone Connected Successfully" in r_confirm.data

    # Desktop status polling reflects CONFIRMED
    r_stat_after = desktop.get(f"/connect-phone/status/{new_pid}")
    assert r_stat_after.status_code == 200
    assert r_stat_after.get_json()["status"] == "CONFIRMED"

    # 4) Single-use enforcement: scanning or POSTing same token again is rejected!
    r_reuse_get = owner_phone.get(f"/connect-phone/{raw_token}")
    assert r_reuse_get.status_code == 200
    assert b"already been confirmed" in r_reuse_get.data
    r_reuse_post = owner_phone.post(
        f"/connect-phone/{raw_token}/confirm",
        data={"device_label": "Replay"},
    )
    assert r_reuse_post.status_code == 400

    # 5) Device list & Revocation (+ cross-account revoke protection)
    devices = MobileConnectService.list_connected_devices("student", sid1)
    assert len(devices) == 1
    dev_id = devices[0]["id"]
    assert devices[0]["device_label"] == "Owner Pixel Phone"

    # Other student cannot revoke owner's device
    other_phone.post(f"/connect-phone/devices/{dev_id}/revoke", follow_redirects=True)
    assert len(MobileConnectService.list_connected_devices("student", sid1)) == 1

    # Owner revokes device cleanly
    desktop.post(f"/connect-phone/devices/{dev_id}/revoke", follow_redirects=True)
    assert len(MobileConnectService.list_connected_devices("student", sid1)) == 0

    # 6) Expiry & Cancellation behavior
    _, exp_info = MobileConnectService.create_pairing_session("student", sid1, "127.0.0.1")
    with get_db_cursor(commit=True, dictionary=True) as (cursor, _):
        cursor.execute(
            "UPDATE device_pairing_sessions SET expires_at = DATE_SUB(NOW(), INTERVAL 10 MINUTE) WHERE id = %s",
            (exp_info["pairing_id"],),
        )
    exp_stat = desktop.get(f"/connect-phone/status/{exp_info['pairing_id']}").get_json()
    assert exp_stat["status"] == "EXPIRED"
    r_exp = owner_phone.get(f"/connect-phone/{exp_info['raw_token']}")
    assert b"expired" in r_exp.data.lower()

    _, can_info = MobileConnectService.create_pairing_session("student", sid1, "127.0.0.1")
    desktop.post(f"/connect-phone/{can_info['pairing_id']}/cancel", follow_redirects=False)
    r_can = owner_phone.get(f"/connect-phone/{can_info['raw_token']}")
    assert b"cancelled" in r_can.data.lower()


def test_query_optimizations_and_service_helpers(monkeypatch, mc_app):
    _patch_test_db(monkeypatch)
    students, total = StudentService.get_students(is_active=True, limit=10, offset=0)
    assert isinstance(total, int)
    for row in students:
        assert "active_loans" in row
        assert isinstance(row["active_loans"], int)

    fine_summary = LoanService.get_fine_summary()
    dash_metrics = LoanService.get_dashboard_metrics()
    assert fine_summary["fines_assessed"] == dash_metrics["fines_assessed"]
    assert fine_summary["fines_collected"] == dash_metrics["fines_collected"]
    assert fine_summary["outstanding_balance"] == dash_metrics["outstanding_balance"]

    uid = uuid.uuid4().hex[:6].lower()
    ok, sid = AuthService.register_student_account(
        f"BL{uid.upper()}", "Bell Student", f"bell_{uid}@college.edu", "9876543299", "IT", 1, "Pass1234"
    )
    assert ok
    NotificationService.create_notification(sid, "INFO", "Bell Check", "Testing single-pass bell", dedup_key=f"bl_{uid}")
    unread, recent = NotificationService.get_bell_summary(sid, limit=5)
    assert unread >= 1
    assert len(recent) >= 1
