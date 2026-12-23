import uuid
import pytest
from app import create_app
from config import TestConfig
from database.migrations import run_migrations
from database.connection import get_db_cursor
from services.auth_service import AuthService


@pytest.fixture(scope="module")
def app_client():
    run_migrations(TestConfig)
    app = create_app(TestConfig)
    app.config["TESTING"] = True
    # Ensure TestConfig DB is used by routes
    app.config["DB_NAME"] = TestConfig.DB_NAME
    return app


def _patch_config_to_test(monkeypatch):
    from config import Config
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)


def test_student_registration_and_login_flow(monkeypatch, app_client):
    _patch_config_to_test(monkeypatch)
    uid = uuid.uuid4().hex[:6].upper()
    code = f"STU{uid}"
    email = f"stu_{uid.lower()}@college.edu"

    client = app_client.test_client()

    # Register student
    res = client.post(
        "/student/register",
        data={
            "student_code": code,
            "full_name": "Phase1 Test Student",
            "email": email,
            "phone": "9876543210",
            "department": "CSE",
            "year_of_study": "2",
            "password": "Password123",
            "confirm_password": "Password123",
        },
        follow_redirects=False,
    )
    assert res.status_code == 302
    assert "/student/login" in res.headers["Location"]

    # Duplicate registration rejected
    res_dup = client.post(
        "/student/register",
        data={
            "student_code": code,
            "full_name": "Duplicate Student",
            "email": email,
            "phone": "9876543210",
            "department": "CSE",
            "year_of_study": "2",
            "password": "Password123",
            "confirm_password": "Password123",
        },
        follow_redirects=True,
    )
    assert res_dup.status_code == 200
    assert b"already registered" in res_dup.data

    # Wrong password rejected
    res_bad = client.post(
        "/student/login",
        data={"identifier": code, "password": "WrongPassword"},
        follow_redirects=True,
    )
    assert res_bad.status_code == 200
    assert b"Invalid Student Code/Email or password" in res_bad.data

    # Valid login by student_code
    res_ok = client.post(
        "/student/login",
        data={"identifier": code, "password": "Password123"},
        follow_redirects=False,
    )
    assert res_ok.status_code == 302
    assert "/student/dashboard" in res_ok.headers["Location"]

    # Student can access their own dashboard
    dash = client.get("/student/dashboard")
    assert dash.status_code == 200
    assert code.encode() in dash.data

    # Student hitting '/' redirects to /student/dashboard
    root_res = client.get("/", follow_redirects=False)
    assert root_res.status_code == 302
    assert "/student/dashboard" in root_res.headers["Location"]

    # Student CANNOT access staff/admin routes (403 Forbidden)
    for staff_path in [
        "/dashboard",
        "/students",
        "/students/register",
        "/books",
        "/books/add",
        "/loans/issue",
        "/loans/return",
        "/loans/history",
        "/fines",
        "/reports",
    ]:
        blocked = client.get(staff_path, follow_redirects=False)
        assert blocked.status_code == 403, f"Expected 403 for student on {staff_path}, got {blocked.status_code}"

    # Logout and login by email
    client.get("/logout")
    res_email = client.post(
        "/login",
        data={"login_type": "student", "identifier": email, "password": "Password123"},
        follow_redirects=False,
    )
    assert res_email.status_code == 302
    assert "/student/dashboard" in res_email.headers["Location"]


def test_staff_rbac_and_student_portal_block(monkeypatch, app_client):
    _patch_config_to_test(monkeypatch)
    uid = uuid.uuid4().hex[:6].lower()
    uname = f"lib_{uid}"
    ok, _ = AuthService.create_user("Test Librarian", uname, "StaffPass123", role="librarian")
    assert ok

    client = app_client.test_client()
    res = client.post(
        "/login",
        data={"login_type": "staff", "username": uname, "password": "StaffPass123"},
        follow_redirects=False,
    )
    assert res.status_code == 302
    assert res.headers["Location"].endswith("/") or "/dashboard" in res.headers["Location"]

    # Staff can access staff dashboard and management routes
    assert client.get("/dashboard").status_code == 200
    assert client.get("/students").status_code == 200
    assert client.get("/books").status_code == 200

    # Staff CANNOT access student-only portal
    assert client.get("/student/dashboard", follow_redirects=False).status_code == 403


def test_unauthenticated_student_portal_redirect(app_client):
    client = app_client.test_client()
    res = client.get("/student/dashboard", follow_redirects=False)
    assert res.status_code == 302
    assert "/student/login" in res.headers["Location"]
