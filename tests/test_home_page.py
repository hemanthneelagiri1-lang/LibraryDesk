import uuid
import pytest
from app import create_app
from config import Config, TestConfig
from database.migrations import run_migrations
from services.auth_service import AuthService


@pytest.fixture(scope="module")
def app_client():
    run_migrations(TestConfig)
    app = create_app(TestConfig)
    app.config["TESTING"] = True
    app.config["DB_NAME"] = TestConfig.DB_NAME
    return app


def _patch_config_to_test(monkeypatch):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)


def test_public_home_page_renders_looop_landing_sections(monkeypatch, app_client):
    _patch_config_to_test(monkeypatch)
    client = app_client.test_client()

    res = client.get("/home")
    assert res.status_code == 200
    html = res.data.decode("utf-8")

    expected_fragments = [
        "SMART COLLEGE LIBRARY MANAGEMENT",
        "Discover. Read. Grow.",
        "Your library, reimagined for the digital age.",
        "A reader lives a thousand lives before he dies",
        "Today a reader, tomorrow a leader.",
        "Explore Library",
        "Discover LibraryDesk",
        "Why LibraryDesk?",
        "Smart Book Catalogue",
        "How LibraryDesk Works",
        "Your next great discovery starts here.",
        "home.css",
        "home.js",
        "Sign In",
        "Register",
    ]
    for fragment in expected_fragments:
        assert fragment in html

    assert client.get("/static/css/home.css").status_code == 200
    assert client.get("/static/js/home.js").status_code == 200


def test_home_page_linked_from_overview_and_auth_pages(monkeypatch, app_client):
    _patch_config_to_test(monkeypatch)
    client = app_client.test_client()

    for path in ("/overview", "/login", "/student/register"):
        res = client.get(path)
        assert res.status_code == 200
        assert 'href="/home"' in res.data.decode("utf-8")


def test_home_page_role_aware_ctas_and_sidebar_links(monkeypatch, app_client):
    _patch_config_to_test(monkeypatch)
    uid = uuid.uuid4().hex[:6].lower()

    # 1. Staff session -> Staff Dashboard CTA & sidebar link
    staff_username = f"staff_home_{uid}"
    ok, _ = AuthService.create_user(
        "Home Test Librarian",
        staff_username,
        "Password123",
        role="librarian",
        config_class=TestConfig,
    )
    assert ok

    staff_client = app_client.test_client()
    login_res = staff_client.post(
        "/login",
        data={"login_type": "staff", "username": staff_username, "password": "Password123"},
        follow_redirects=False,
    )
    assert login_res.status_code == 302

    res_staff_home = staff_client.get("/home")
    assert res_staff_home.status_code == 200
    staff_home_html = res_staff_home.data.decode("utf-8")
    assert "Staff Dashboard" in staff_home_html
    assert 'href="/books' in staff_home_html

    res_staff_dash = staff_client.get("/dashboard")
    assert res_staff_dash.status_code == 200
    assert 'href="/home"' in res_staff_dash.data.decode("utf-8")

    # 2. Student session -> Student Portal CTA, /student/catalogue Explore link & sidebar link
    stu_code = f"HM{uid.upper()}"
    stu_email = f"stu_home_{uid}@college.edu"
    student_client = app_client.test_client()
    reg_res = student_client.post(
        "/student/register",
        data={
            "student_code": stu_code,
            "full_name": "Home Test Student",
            "email": stu_email,
            "phone": "9876543211",
            "department": "CSE",
            "year_of_study": "2",
            "password": "Password123",
            "confirm_password": "Password123",
        },
        follow_redirects=False,
    )
    assert reg_res.status_code == 302

    stu_login = student_client.post(
        "/student/login",
        data={"identifier": stu_code, "password": "Password123"},
        follow_redirects=False,
    )
    assert stu_login.status_code == 302

    res_stu_home = student_client.get("/home")
    assert res_stu_home.status_code == 200
    stu_home_html = res_stu_home.data.decode("utf-8")
    assert "Student Portal" in stu_home_html
    assert 'href="/student/catalogue"' in stu_home_html

    res_stu_dash = student_client.get("/student/dashboard")
    assert res_stu_dash.status_code == 200
    assert 'href="/home"' in res_stu_dash.data.decode("utf-8")


def test_ui_excludes_external_branding_and_decorative_stack_taglines(monkeypatch, app_client):
    _patch_config_to_test(monkeypatch)
    uid = uuid.uuid4().hex[:6].lower()

    def _assert_clean_markup(raw_html):
        sanitized = raw_html.replace("--looop-", "").lower()
        assert "looop" not in sanitized
        assert "inspired" not in sanitized
        assert "built with python" not in sanitized
        assert "engineered with flask" not in sanitized
        assert "outside static directories" not in sanitized

    guest_client = app_client.test_client()
    for path in ("/home", "/overview", "/login", "/student/register"):
        res = guest_client.get(path)
        assert res.status_code == 200
        _assert_clean_markup(res.data.decode("utf-8"))

    for asset in ("/static/js/home.js", "/static/js/overview.js"):
        res = guest_client.get(asset)
        assert res.status_code == 200
        text = res.data.decode("utf-8").lower()
        assert "looop" not in text
        assert "inspired" not in text

    # Staff dashboard & analytics / digital library views
    staff_user = f"clean_staff_{uid}"
    ok, _ = AuthService.create_user(
        "Clean Branding Staff", staff_user, "Password123", role="administrator", config_class=TestConfig
    )
    assert ok
    staff_client = app_client.test_client()
    staff_client.post("/login", data={"login_type": "staff", "username": staff_user, "password": "Password123"})
    for staff_path in ("/dashboard", "/analytics", "/digital-library/manage"):
        res = staff_client.get(staff_path)
        assert res.status_code == 200
        _assert_clean_markup(res.data.decode("utf-8"))

    # Student portal view
    stu_code = f"CLN{uid.upper()}"
    AuthService.register_student_account(
        stu_code, "Clean Student", f"cln_{uid}@college.edu", "9876543212", "CSE", 2, "Password123"
    )
    stu_client = app_client.test_client()
    stu_client.post("/student/login", data={"identifier": stu_code, "password": "Password123"})
    res_stu = stu_client.get("/student/dashboard")
    assert res_stu.status_code == 200
    _assert_clean_markup(res_stu.data.decode("utf-8"))

