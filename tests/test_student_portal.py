import io
import os
import uuid
import pytest
from decimal import Decimal
from app import create_app
from config import Config, TestConfig
from database.migrations import run_migrations
from services.auth_service import AuthService
from services.book_service import BookService
from services.loan_service import LoanService
from services.fine_service import FineService
from services.student_service import StudentService
from utils.uploads import remove_uploaded_image


@pytest.fixture(scope="module")
def portal_app():
    run_migrations(TestConfig)
    app = create_app(TestConfig)
    app.config["TESTING"] = True
    return app


def test_student_profile_update_and_photo_upload(monkeypatch, portal_app):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)
    uid = uuid.uuid4().hex[:6].upper()
    code = f"PRO{uid}"
    email = f"pro_{uid.lower()}@college.edu"

    ok, sid = AuthService.register_student_account(
        code, "Profile Test Student", email, "9876543210", "CSE", 2, "Pass1234"
    )
    assert ok

    client = portal_app.test_client()
    client.post("/student/login", data={"identifier": code, "password": "Pass1234"})

    # Reject invalid image file (bad extension / fake content)
    bad_res = client.post(
        "/student/profile",
        data={
            "full_name": "Profile Test Student",
            "email": email,
            "phone": "9876543210",
            "department": "CSE",
            "year_of_study": "2",
            "profile_image": (io.BytesIO(b"not an image"), "malware.exe"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert bad_res.status_code == 200
    assert b"Unsupported image format" in bad_res.data

    # Reject spoofed extension with invalid magic bytes
    spoof_res = client.post(
        "/student/profile",
        data={
            "full_name": "Profile Test Student",
            "email": email,
            "phone": "9876543210",
            "department": "CSE",
            "year_of_study": "2",
            "profile_image": (io.BytesIO(b"MZ_FAKE_EXECUTABLE"), "fake.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert spoof_res.status_code == 200
    assert b"not a valid PNG, JPEG, or WEBP" in spoof_res.data

    # Valid PNG upload + details update
    valid_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    ok_res = client.post(
        "/student/profile",
        data={
            "full_name": "Updated Student Name",
            "email": email,
            "phone": "9123456789",
            "department": "AI/DS",
            "year_of_study": "3",
            "profile_image": (io.BytesIO(valid_png), "avatar.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert ok_res.status_code == 200
    assert b"Updated Student Name" in ok_res.data
    assert b"profile has been updated" in ok_res.data

    updated = StudentService.get_student_by_id(sid)
    assert updated.full_name == "Updated Student Name"
    assert updated.department == "AI/DS"
    assert updated.year_of_study == 3
    assert updated.profile_image and updated.profile_image.startswith("uploads/profiles/stu_")

    # Clean up uploaded test image
    remove_uploaded_image(updated.profile_image)


def test_student_dashboard_isolation_own_loans_and_payments(monkeypatch, portal_app):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)
    uid = uuid.uuid4().hex[:6].upper()

    ok1, sid1 = AuthService.register_student_account(
        f"S1{uid}", "Student One", f"s1_{uid.lower()}@college.edu", "9876543210", "CSE", 2, "Pass1234"
    )
    ok2, sid2 = AuthService.register_student_account(
        f"S2{uid}", "Student Two", f"s2_{uid.lower()}@college.edu", "9876543211", "IT", 3, "Pass1234"
    )
    assert ok1 and ok2

    okb1, bid1 = BookService.create_book(f"Book Alpha {uid}", "Author A", "Pub", "CSE", 2024, 3, "A-1", f"978-{uid}-A")
    okb2, bid2 = BookService.create_book(f"Book Beta {uid}", "Author B", "Pub", "IT", 2024, 3, "B-1", f"978-{uid}-B")
    assert okb1 and okb2

    oki1, _ = LoanService.issue_book(sid1, bid1, issued_by_id=None)
    oki2, _ = LoanService.issue_book(sid2, bid2, issued_by_id=None)
    assert oki1 and oki2

    client = portal_app.test_client()
    client.post("/student/login", data={"identifier": f"S1{uid}", "password": "Pass1234"})
    dash = client.get("/student/dashboard")
    assert dash.status_code == 200
    assert f"Book Alpha {uid}".encode() in dash.data
    assert f"Book Beta {uid}".encode() not in dash.data

