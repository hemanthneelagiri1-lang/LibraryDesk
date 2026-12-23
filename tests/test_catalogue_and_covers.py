import os
import uuid
import pytest
from app import create_app
from config import Config, TestConfig
from database.migrations import run_migrations
from database.seed_department_books import seed_department_books
from models.book_model import Book
from services.auth_service import AuthService
from services.book_service import BookService

DEPARTMENTS = ["CSE", "AI/DS", "ECE", "EEE", "MECH", "CIVIL", "CHEM", "IT"]


@pytest.fixture(scope="module")
def cat_app():
    run_migrations(TestConfig)
    seed_department_books(TestConfig)
    app = create_app(TestConfig)
    app.config["TESTING"] = True
    return app


def test_department_catalogue_counts_at_least_50_each(monkeypatch, cat_app):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)

    # Re-running seeder must be idempotent (0 new inserts)
    res2 = seed_department_books(TestConfig)
    assert res2["inserted"] == 0

    counts = BookService.get_department_counts(is_active=True)
    by_dept = {c["department"]: c for c in counts}
    for dept in DEPARTMENTS:
        assert dept in by_dept
        assert by_dept[dept]["title_count"] >= 50, f"{dept} has only {by_dept[dept]['title_count']} titles"
        assert by_dept[dept]["total_copies"] >= by_dept[dept]["title_count"]
        assert by_dept[dept]["available_copies"] <= by_dept[dept]["total_copies"]


def test_book_cover_resolution_and_assets_exist():
    for dept, rel_path in Book.DEPT_COVER_MAP.items():
        b = Book(title="Sample", department=dept)
        assert b.resolved_cover == rel_path
        assert os.path.isfile(os.path.join("static", rel_path)), f"Missing cover asset: {rel_path}"

    # Fallback cover when department is unknown and cover_image is None
    b_unknown = Book(title="Unknown Dept", department="OTHER")
    assert b_unknown.resolved_cover == Book.FALLBACK_COVER
    assert os.path.isfile(os.path.join("static", Book.FALLBACK_COVER))

    # Custom uploaded cover takes precedence
    b_custom = Book(title="Custom", department="CSE", cover_image="uploads/covers/custom.png")
    assert b_custom.resolved_cover == "uploads/covers/custom.png"


def test_student_and_staff_department_catalogue_routes(monkeypatch, cat_app):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)
    uid = uuid.uuid4().hex[:6].upper()
    code = f"CAT{uid}"
    ok, _ = AuthService.register_student_account(
        code, "Catalogue Student", f"cat_{uid.lower()}@college.edu", "9876543210", "AI/DS", 2, "Pass1234"
    )
    assert ok

    client = cat_app.test_client()
    client.post("/student/login", data={"identifier": code, "password": "Pass1234"})

    res = client.get("/student/catalogue?department=AI/DS")
    assert res.status_code == 200
    assert b"images/covers/aids.svg" in res.data
    assert b"images/covers/fallback.svg" in res.data

    res_title = client.get("/student/catalogue?department=AI/DS&search=Artificial+Intelligence")
    assert res_title.status_code == 200
    assert b"Artificial Intelligence: A Modern Approach" in res_title.data

