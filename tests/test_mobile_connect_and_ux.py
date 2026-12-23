import re
import uuid
import pytest
from app import create_app
from config import Config, TestConfig
from database.connection import get_db_cursor
from database.migrations import run_migrations
from services.auth_service import AuthService
from services.book_service import BookService
from services.loan_service import LoanService
from services.mobile_connect_service import MobileConnectService
from services.notification_service import NotificationService
from services.qr_service import QRService
from services.student_service import StudentService
from utils import network as network_utils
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
    monkeypatch.setattr(network_utils, "detect_lan_ipv4", lambda: "192.168.0.137")
    monkeypatch.setattr(Config, "LAN_BASE_URL", "")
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


def test_lan_ipv4_detection_and_url_selection_modes(monkeypatch):
    # Real detector sanity check: never returns localhost, 127.0.0.1, 0.0.0.0, or link-local
    real_ip = network_utils.detect_lan_ipv4()
    if real_ip is not None:
        assert not network_utils.is_non_routable_host(real_ip)

    # Fallback interface prioritization when UDP route lookup fails
    class _FailingSocket:
        def __init__(self, *args, **kwargs):
            pass

        def settimeout(self, t):
            pass

        def connect(self, addr):
            raise OSError("No route")

        def close(self):
            pass

    monkeypatch.setattr(network_utils.socket, "socket", _FailingSocket)
    monkeypatch.setattr(
        network_utils.socket,
        "getaddrinfo",
        lambda host, port, family=0: [
            (0, 0, 0, "", ("127.0.0.1", 0)),
            (0, 0, 0, "", ("169.254.12.5", 0)),
            (0, 0, 0, "", ("172.20.10.2", 0)),
            (0, 0, 0, "", ("192.168.0.137", 0)),
        ],
    )
    assert network_utils.detect_lan_ipv4() == "192.168.0.137"

    # Mode 1: Local Wi-Fi auto mode when opened on 127.0.0.1, localhost, or 0.0.0.0
    monkeypatch.setattr(network_utils, "detect_lan_ipv4", lambda: "192.168.0.137")
    monkeypatch.setattr(Config, "LAN_BASE_URL", "")
    monkeypatch.setattr(Config, "PORT", 5000)

    res_local = network_utils.resolve_phone_base_url("http://127.0.0.1:5000/", Config)
    assert res_local["mode"] == "lan_auto"
    assert res_local["base_url"] == "http://192.168.0.137:5000"

    res_localhost = network_utils.resolve_phone_base_url("http://localhost:5055/", Config)
    assert res_localhost["mode"] == "lan_auto"
    assert res_localhost["base_url"] == "http://192.168.0.137:5055"

    res_zero = network_utils.resolve_phone_base_url("http://0.0.0.0:5000/", Config)
    assert res_zero["base_url"] == "http://192.168.0.137:5000"
    assert "0.0.0.0" not in res_zero["base_url"]
    assert "127.0.0.1" not in res_zero["base_url"]

    # Default HTTP port 80 omits :80 cleanly
    res_port80 = network_utils.resolve_phone_base_url("http://127.0.0.1:80/", Config)
    assert res_port80["base_url"] == "http://192.168.0.137"

    # Mode 2: Manual LAN_BASE_URL override (adds active port if omitted; preserves explicit port)
    monkeypatch.setattr(Config, "LAN_BASE_URL", "192.168.1.55")
    res_manual = network_utils.resolve_phone_base_url("http://127.0.0.1:5000/", Config)
    assert res_manual["mode"] == "lan_manual"
    assert res_manual["base_url"] == "http://192.168.1.55:5000"

    monkeypatch.setattr(Config, "LAN_BASE_URL", "http://192.168.1.55:5080/")
    res_manual_port = network_utils.resolve_phone_base_url("http://127.0.0.1:5000/", Config)
    assert res_manual_port["base_url"] == "http://192.168.1.55:5080"

    # Rejects unsafe non-routable hosts in LAN_BASE_URL and falls back to auto-detected LAN IP
    for bad_host in ("http://127.0.0.1:5000", "http://localhost:5000", "http://0.0.0.0:5000", "http://[::1]:5000"):
        norm_bad, norm_err = network_utils.normalize_base_url(bad_host)
        assert norm_bad is None and norm_err
        monkeypatch.setattr(Config, "LAN_BASE_URL", bad_host)
        res_fallback = network_utils.resolve_phone_base_url("http://127.0.0.1:5000/", Config)
        assert res_fallback["base_url"] == "http://192.168.0.137:5000"
        assert res_fallback["warning"]

    # Mode 3: Request coming from a second device on the same Wi-Fi LAN preserves that LAN origin
    monkeypatch.setattr(Config, "LAN_BASE_URL", "")
    res_lan_req = network_utils.resolve_phone_base_url("http://192.168.0.137:5000/", Config)
    assert res_lan_req["mode"] == "lan_request"
    assert res_lan_req["base_url"] == "http://192.168.0.137:5000"

    # Offline / unavailable LAN never falls back to localhost or 0.0.0.0
    monkeypatch.setattr(network_utils, "detect_lan_ipv4", lambda: None)
    res_offline = network_utils.resolve_phone_base_url("http://127.0.0.1:5000/", Config)
    assert res_offline["mode"] == "unavailable"
    assert res_offline["base_url"] is None
    assert res_offline["warning"]

    # Restore LAN detector for local HTTP + SESSION_COOKIE_SECURE warning check
    monkeypatch.setattr(network_utils, "detect_lan_ipv4", lambda: "192.168.0.137")
    monkeypatch.setattr(Config, "SESSION_COOKIE_SECURE", True)
    res_cookie_warn = network_utils.resolve_phone_base_url("http://127.0.0.1:5000/", Config)
    assert res_cookie_warn["cookie_secure_mismatch"] is True
    assert "SESSION_COOKIE_SECURE" in res_cookie_warn["warning"]


def test_connect_phone_ui_no_localhost_fallback_and_db_resilience(monkeypatch, mc_app):
    _patch_test_db(monkeypatch)
    monkeypatch.setattr(Config, "LAN_BASE_URL", "")
    monkeypatch.setattr(network_utils, "detect_lan_ipv4", lambda: "192.168.0.137")

    uid = uuid.uuid4().hex[:6].lower()
    stu_code = f"NET{uid.upper()}"
    ok, stu_id = AuthService.register_student_account(
        stu_code, "Net Test Student", f"net_{uid}@college.edu", "9876543288", "CSE", 2, "Pass1234"
    )
    assert ok

    client = mc_app.test_client()
    client.post(
        "/student/login",
        data={"identifier": stu_code, "password": "Pass1234"},
        base_url="http://127.0.0.1:5000",
    )

    # 1. Local mode uses detected LAN IP, never localhost/127.0.0.1/0.0.0.0 in pairing target
    res_wifi = client.get("/connect-phone", base_url="http://127.0.0.1:5000")
    assert res_wifi.status_code == 200
    html_wifi = res_wifi.data.decode("utf-8")
    assert "Local Wi-Fi Mode" in html_wifi
    assert "http://192.168.0.137:5000" in html_wifi
    assert "http://127.0.0.1:5000/connect-phone/" not in html_wifi
    assert "http://0.0.0.0:5000/connect-phone/" not in html_wifi

    m_pair = re.search(r"/connect-phone/status/(\d+)", html_wifi)
    assert m_pair is not None
    active_pid = int(m_pair.group(1))

    # 2. Manual LAN URL form override & invalid localhost rejection
    r_bad_lan = client.post(
        "/connect-phone/set-lan-url",
        data={"lan_url": "http://127.0.0.1:5000"},
        base_url="http://127.0.0.1:5000",
        follow_redirects=True,
    )
    assert b"Invalid LAN URL" in r_bad_lan.data

    r_good_lan = client.post(
        "/connect-phone/set-lan-url",
        data={"lan_url": "192.168.0.210"},
        base_url="http://127.0.0.1:5000",
        follow_redirects=True,
    )
    assert b"http://192.168.0.210:5000" in r_good_lan.data

    r_reset_lan = client.post(
        "/connect-phone/set-lan-url",
        data={"reset_lan": "1"},
        base_url="http://127.0.0.1:5000",
        follow_redirects=True,
    )
    assert b"http://192.168.0.137:5000" in r_reset_lan.data

    # 3. Simulated second device on same Wi-Fi LAN completes pairing & receives revocable record
    _, lan_tok_info = MobileConnectService.create_pairing_session("student", stu_id, "192.168.0.137")
    phone_client = mc_app.test_client()
    r_phone_login = phone_client.get(
        f"/connect-phone/{lan_tok_info['raw_token']}",
        base_url="http://192.168.0.137:5000",
    )
    assert r_phone_login.status_code == 200
    assert b"Sign In to Connect Your Phone" in r_phone_login.data

    phone_client.post(
        "/student/login",
        data={"identifier": stu_code, "password": "Pass1234"},
        base_url="http://192.168.0.137:5000",
    )
    r_phone_ready = phone_client.get(
        f"/connect-phone/{lan_tok_info['raw_token']}",
        base_url="http://192.168.0.137:5000",
    )
    assert r_phone_ready.status_code == 200
    assert b"Confirm Mobile Connection" in r_phone_ready.data

    r_phone_done = phone_client.post(
        f"/connect-phone/{lan_tok_info['raw_token']}/confirm",
        data={"device_label": "Wi-Fi Test Phone"},
        base_url="http://192.168.0.137:5000",
    )
    assert r_phone_done.status_code == 200
    assert b"Phone Connected Successfully" in r_phone_done.data
    r_stat_lan = client.get(
        f"/connect-phone/status/{lan_tok_info['pairing_id']}",
        base_url="http://127.0.0.1:5000",
    )
    assert r_stat_lan.status_code == 200
    assert r_stat_lan.get_json()["status"] == "CONFIRMED"

    # 3b. Staff book copy QR management & labels never embed localhost/0.0.0.0
    adm_user = f"qradm_{uid}"
    AuthService.create_user("QR Local Admin", adm_user, "AdminPass123", role="administrator", config_class=TestConfig)
    ok_b, book_id = BookService.create_book(
        f"LAN QR Book {uid}", "Author LAN", "Pub", "CSE", 2024, 1, "LAN-A1", f"978-{uid}-LAN", department="CSE"
    )
    assert ok_b
    copies = QRService.get_copies_for_book(book_id)
    assert len(copies) == 1

    staff_client = mc_app.test_client()
    staff_client.post(
        "/login",
        data={"login_type": "staff", "username": adm_user, "password": "AdminPass123"},
        base_url="http://127.0.0.1:5000",
    )

    called_urls = []
    orig_svg = QRService.generate_qr_svg

    def _capture_qr(data_text, box_size=5):
        called_urls.append(data_text)
        return orig_svg(data_text, box_size=box_size)

    monkeypatch.setattr(QRService, "generate_qr_svg", staticmethod(_capture_qr))
    r_bc = staff_client.get(f"/books/{book_id}/qr", base_url="http://127.0.0.1:5000")
    assert r_bc.status_code == 200
    assert called_urls and called_urls[-1].startswith("http://192.168.0.137:5000/qr/view/")

    # Offline fallback for book copy QR never leaks http://127.0.0.1 or http://0.0.0.0
    monkeypatch.setattr(network_utils, "detect_lan_ipv4", lambda: None)
    called_urls.clear()
    zero_staff = mc_app.test_client()
    zero_staff.post(
        "/login",
        data={"login_type": "staff", "username": adm_user, "password": "AdminPass123"},
        base_url="http://0.0.0.0:5000",
    )
    r_bc_off = zero_staff.get(f"/books/{book_id}/qr", base_url="http://0.0.0.0:5000")
    assert r_bc_off.status_code == 200
    assert called_urls and called_urls[-1].startswith("/qr/view/")
    assert "0.0.0.0" not in called_urls[-1] and "127.0.0.1" not in called_urls[-1]

    # 4. Offline / no LAN interface gracefully shows warning instead of localhost QR
    res_off = client.get("/connect-phone", base_url="http://127.0.0.1:5000")
    assert res_off.status_code == 200
    assert b"No Phone-Accessible Address Found" in res_off.data
    assert active_pid > 0

    # 5. Unknown pairing token & database failure handled gracefully
    r_inv = client.get("/connect-phone/nonexistent_invalid_token_123456", base_url="http://127.0.0.1:5000")
    assert r_inv.status_code == 404
    assert b"Unable to Pair Device" in r_inv.data

    def _db_down(*args, **kwargs):
        raise RuntimeError("MySQL connection refused")

    monkeypatch.setattr(MobileConnectService, "inspect_pairing_token", staticmethod(_db_down))
    r_db_down = client.get("/connect-phone/some_valid_looking_token_123456", base_url="http://127.0.0.1:5000")
    assert r_db_down.status_code == 503
    assert b"temporarily unavailable" in r_db_down.data


def test_unified_animation_system_across_internal_pages(monkeypatch, mc_app):
    _patch_test_db(monkeypatch)
    monkeypatch.setattr(network_utils, "detect_lan_ipv4", lambda: "192.168.0.137")
    uid = uuid.uuid4().hex[:6].lower()

    guest = mc_app.test_client()
    anim_css = guest.get("/static/css/animations.css").data.decode("utf-8")
    for token in (
        "pageFadeSlideIn",
        "cardStaggerIn",
        "tableRowIn",
        "qrRevealIn",
        "skeletonShimmer",
        ".ld-modal-backdrop",
        ".sidebar-backdrop",
        ".notif-dropdown-panel.is-open",
        "prefers-reduced-motion",
        "#92ACFF",
        "#0E0929",
    ):
        assert token in anim_css

    ui_js = guest.get("/static/js/ui.js").data.decode("utf-8")
    for fn in ("animateCountUps", "initProgressBars", "initScrollReveal", "initConfirmModal"):
        assert fn in ui_js

    # Verify Login & Registration include shared animations without breaking forms
    for public_auth in ("/login", "/student/register"):
        r = guest.get(public_auth)
        assert r.status_code == 200
        assert b"animations.css" in r.data
        assert b"auth-card-anim" in r.data

    # Staff & Admin internal routes include unified modal, backdrop, animations.css, ui.js
    staff_user = f"anim_adm_{uid}"
    AuthService.create_user("Anim Admin", staff_user, "AdminPass123", role="administrator", config_class=TestConfig)
    staff_client = mc_app.test_client()
    staff_client.post("/login", data={"login_type": "staff", "username": staff_user, "password": "AdminPass123"})
    for url in (
        "/dashboard",
        "/books",
        "/students",
        "/loans/issue",
        "/loans/return",
        "/loans/history",
        "/loans/reservations",
        "/fines",
        "/qr/manage",
        "/qr/scan",
        "/analytics",
        "/reports",
        "/digital-library/manage",
        "/admin/notifications",
        "/admin/activity-logs",
        "/connect-phone",
    ):
        res = staff_client.get(url)
        assert res.status_code == 200
        html = res.data.decode("utf-8")
        assert "animations.css" in html
        assert "ui.js" in html
        assert "ldConfirmModal" in html
        assert "sidebarBackdrop" in html

    # Student internal routes include unified animations, progress bar & confirm modal
    stu_code = f"ANM{uid.upper()}"
    AuthService.register_student_account(
        stu_code, "Anim Student", f"anm_{uid}@college.edu", "9876543255", "CSE", 2, "Pass1234"
    )
    stu_client = mc_app.test_client()
    stu_client.post("/student/login", data={"identifier": stu_code, "password": "Pass1234"})
    for surl in (
        "/student/dashboard",
        "/student/catalogue",
        "/student/reservations",
        "/student/recommendations",
        "/student/notifications",
        "/student/profile",
        "/digital-library",
        "/qr/scan",
        "/connect-phone",
    ):
        res = stu_client.get(surl)
        assert res.status_code == 200
        html = res.data.decode("utf-8")
        assert "animations.css" in html
        assert "ui.js" in html
        assert "ldConfirmModal" in html


