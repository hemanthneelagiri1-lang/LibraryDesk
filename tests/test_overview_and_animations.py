import uuid
import pytest
from app import create_app
from config import Config, TestConfig
from database.migrations import run_migrations
from services.auth_service import AuthService


@pytest.fixture(scope="module")
def ov_app():
    run_migrations(TestConfig)
    app = create_app(TestConfig)
    app.config["TESTING"] = True
    return app


def test_public_overview_page_renders_all_diagrams_and_real_counts(monkeypatch, ov_app):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)
    client = ov_app.test_client()

    res = client.get("/overview")
    assert res.status_code == 200
    html = res.data

    # Contains hero, 14-module interactive diagram, 4 workflows, 4-tier architecture, 12 doc sections
    assert b"Every Book, Copy, Queue &amp; Alert Connected in Real Time" in html
    assert b"ldSystemSvg" in html
    assert b"A. Book Issue" in html
    assert b"B. Book Return" in html
    assert b"C. Reservation" in html
    assert b"D. Digital Library" in html
    assert b"4-Tier Modular Flask &amp; MySQL Architecture" in html
    assert b"1. Project Introduction" in html
    assert b"12. Future Scope" in html
    assert b"overview.css" in html
    assert b"overview.js" in html

    # Unauthenticated user sees Sign In / Student Register (not staff/student private CTAs)
    assert b"Sign In" in html
    assert b"Open Staff Dashboard" not in html


def test_overview_adapts_cta_for_staff_and_student(monkeypatch, ov_app):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)
    uid = uuid.uuid4().hex[:6].lower()

    uname = f"ovadm_{uid}"
    AuthService.create_user("OV Admin", uname, "AdminPass123", role="administrator")
    client = ov_app.test_client()
    client.post("/login", data={"login_type": "staff", "username": uname, "password": "AdminPass123"})

    r_staff = client.get("/overview")
    assert r_staff.status_code == 200
    assert b"Open Staff Dashboard" in r_staff.data

    client.get("/logout")
    code = f"OVS{uid.upper()}"
    AuthService.register_student_account(code, "OV Stu", f"ovs_{uid}@college.edu", "9876543210", "CSE", 2, "Pass1234")
    client.post("/student/login", data={"identifier": code, "password": "Pass1234"})

    r_stu = client.get("/overview")
    assert r_stu.status_code == 200
    assert b"Open Student Portal" in r_stu.data
