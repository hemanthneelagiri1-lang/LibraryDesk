import uuid
import pytest
from app import create_app
from config import Config, TestConfig
from database.migrations import run_migrations
from services.auth_service import AuthService
from services.book_service import BookService
from services.fine_service import FineService
from services.loan_service import LoanService


@pytest.fixture(scope="module")
def prod_test_app():
    run_migrations(TestConfig)
    app = create_app(TestConfig)
    app.config["TESTING"] = True
    return app


def test_health_endpoint_and_security_headers(monkeypatch, prod_test_app):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)
    client = prod_test_app.test_client()
    res = client.get("/health")
    assert res.status_code == 200
    data = res.get_json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "SAMEORIGIN"
    assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"


def test_local_config_defaults_and_security_settings():
    assert Config.HOST
    assert int(Config.PORT) > 0
    assert Config.DB_HOST == "localhost"
    assert not hasattr(Config, "PUBLIC_BASE_URL")
    assert Config.SESSION_COOKIE_HTTPONLY is True
    assert Config.SESSION_COOKIE_SAMESITE == "Lax"
    assert Config.MAX_CONTENT_LENGTH >= 4 * 1024 * 1024
    assert Config.PAIRING_TOKEN_SECONDS >= 60


def test_book_sorting_and_payments_pagination(monkeypatch, prod_test_app):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)
    rows_asc, total = BookService.get_books(sort="title_asc", limit=5, offset=0)
    rows_bad, total_bad = BookService.get_books(sort="DROP TABLE books;--", limit=5, offset=0)
    assert total == total_bad
    assert len(rows_asc) == len(rows_bad)

    payments, pay_total = FineService.get_payments_paginated(limit=10, offset=0)
    assert isinstance(payments, list)
    assert isinstance(pay_total, int)


def test_dashboard_charts_and_role_aware_topbar(monkeypatch, prod_test_app):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)
    uid = uuid.uuid4().hex[:6].lower()

    # Staff sees charts and Quick Issue
    uname = f"adm_{uid}"
    ok, _ = AuthService.create_user("Chart Admin", uname, "AdminPass123", role="administrator")
    assert ok
    client = prod_test_app.test_client()
    client.post("/login", data={"login_type": "staff", "username": uname, "password": "AdminPass123"})
    dash = client.get("/dashboard")
    assert dash.status_code == 200
    assert b"deptInventoryChart" in dash.data
    assert b"circulationStatusChart" in dash.data
    assert b"Quick Issue" in dash.data

    # Student sees Browse Catalogue & My Reservations in topbar (no Quick Issue)
    client.get("/logout")
    code = f"TOP{uid.upper()}"
    ok_s, _ = AuthService.register_student_account(
        code, "Topbar Student", f"top_{uid}@college.edu", "9876543210", "CSE", 2, "Pass1234"
    )
    assert ok_s
    client.post("/student/login", data={"identifier": code, "password": "Pass1234"})
    sdash = client.get("/student/dashboard")
    assert sdash.status_code == 200
    assert b"Browse Catalogue" in sdash.data
    assert b"Quick Issue" not in sdash.data
    assert b"animations.css" in sdash.data
    assert b"ui.js" in sdash.data


def test_all_new_feature_pages_render_200_for_authorized_roles(monkeypatch, prod_test_app):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)
    uid = uuid.uuid4().hex[:6].lower()
    uname = f"fulladm_{uid}"
    AuthService.create_user("Full Admin", uname, "AdminPass123", role="administrator")

    client = prod_test_app.test_client()
    client.post("/login", data={"login_type": "staff", "username": uname, "password": "AdminPass123"})
    for staff_url in [
        "/",
        "/dashboard",
        "/analytics",
        "/qr/manage",
        "/books/qr-labels",
        "/qr/scan",
        "/digital-library",
        "/digital-library/manage",
        "/admin/notifications",
        "/admin/activity-logs",
        "/loans/reservations",
        "/reports",
    ]:
        r = client.get(staff_url)
        assert r.status_code == 200, f"Staff route {staff_url} returned {r.status_code}"

    client.get("/logout")
    code = f"ALLSTU{uid.upper()}"
    AuthService.register_student_account(
        code, "All Stu", f"allstu_{uid}@college.edu", "9876543210", "CSE", 2, "Pass1234"
    )
    client.post("/student/login", data={"identifier": code, "password": "Pass1234"})
    for stu_url in [
        "/student/dashboard",
        "/student/profile",
        "/student/catalogue",
        "/student/reservations",
        "/student/recommendations",
        "/student/notifications",
        "/digital-library",
        "/qr/scan",
    ]:
        r = client.get(stu_url)
        assert r.status_code == 200, f"Student route {stu_url} returned {r.status_code}"

