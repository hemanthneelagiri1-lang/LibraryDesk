import io
import os
import uuid
import pytest
from app import create_app
from config import Config, TestConfig
from database.migrations import run_migrations
from services.activity_log_service import ActivityLogService
from services.auth_service import AuthService
from services.digital_library_service import DigitalLibraryService, get_digital_storage_dir


@pytest.fixture(scope="module")
def dig_app():
    run_migrations(TestConfig)
    app = create_app(TestConfig)
    app.config["TESTING"] = True
    return app


def test_digital_library_pdf_validation_storage_and_rbac(monkeypatch, dig_app):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)
    uid = uuid.uuid4().hex[:6].lower()
    uname = f"digadm_{uid}"
    AuthService.create_user("Digital Admin", uname, "AdminPass123", role="administrator")

    client = dig_app.test_client()
    client.post("/login", data={"login_type": "staff", "username": uname, "password": "AdminPass123"})

    # 1. Reject non-PDF / executable upload
    bad_ext = client.post(
        "/digital-library/upload",
        data={
            "title": "Bad Script",
            "subject": "Security",
            "department": "CSE",
            "category": "Lecture Notes",
            "pdf_file": (io.BytesIO(b"MZ_EXE"), "exploit.exe"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert b"Only .pdf files are permitted" in bad_ext.data

    # 2. Reject spoofed .pdf without %PDF- signature
    bad_magic = client.post(
        "/digital-library/upload",
        data={
            "title": "Fake PDF",
            "subject": "Security",
            "department": "CSE",
            "category": "Lecture Notes",
            "pdf_file": (io.BytesIO(b"<html>fake</html>"), "fake.pdf"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert b"missing PDF header signature" in bad_magic.data

    # 3. Valid PDF upload saved OUTSIDE static/
    valid_pdf = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"
    ok_up = client.post(
        "/digital-library/upload",
        data={
            "title": f"Valid Notes {uid}",
            "subject": "OS Concepts",
            "department": "CSE",
            "category": "Lecture Notes",
            "semester": "Sem 4",
            "pdf_file": (io.BytesIO(valid_pdf), "../../secret_name.pdf"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert ok_up.status_code == 200
    assert b"uploaded successfully" in ok_up.data

    rows, _ = DigitalLibraryService.get_resources_paginated(search=uid, active_only=False)
    assert len(rows) == 1
    res_row = rows[0]
    storage_dir = get_digital_storage_dir()
    assert "static" not in storage_dir.lower()
    assert os.path.isfile(os.path.join(storage_dir, res_row["stored_filename"]))

    # 4. Student can view & download active PDF, cannot access /manage or /upload
    client.get("/logout")
    code = f"DIG{uid.upper()}"
    AuthService.register_student_account(code, "Dig Stu", f"dig_{uid}@college.edu", "9876543210", "CSE", 2, "Pass1234")
    client.post("/student/login", data={"identifier": code, "password": "Pass1234"})

    assert client.get("/digital-library/manage", follow_redirects=False).status_code == 403
    v_res = client.get(f"/digital-library/{res_row['id']}/view")
    assert v_res.status_code == 200
    v_res.close()
    dl = client.get(f"/digital-library/{res_row['id']}/download")
    assert dl.status_code == 200
    assert dl.data.startswith(b"%PDF-1.4")
    dl.close()

    # 5. Deactivated PDF is blocked for students
    DigitalLibraryService.toggle_status(res_row["id"])
    assert client.get(f"/digital-library/{res_row['id']}/view", follow_redirects=False).status_code == 403

    # Clean up test PDF file
    full_p = os.path.join(storage_dir, res_row["stored_filename"])
    if os.path.isfile(full_p):
        os.remove(full_p)


def test_admin_activity_logs_recording_redaction_and_rbac(monkeypatch, dig_app):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)
    uid = uuid.uuid4().hex[:6].lower()

    # Log with sensitive metadata keys -> must redact secrets/passwords/tokens
    ActivityLogService.log_action(
        action=f"TEST_ACT_{uid}",
        summary=f"Created test record {uid}",
        target_type="book",
        target_id=999,
        metadata={"password": "PlaintextSecret123", "qr_token": "secret-token", "dept": "CSE"},
        actor_username=f"actor_{uid}",
        actor_role="administrator",
    )

    logs, total = ActivityLogService.get_logs_paginated(action=f"TEST_ACT_{uid}")
    assert total == 1
    assert "PlaintextSecret123" not in (logs[0]["metadata_json"] or "")
    assert "secret-token" not in (logs[0]["metadata_json"] or "")
    assert "[REDACTED]" in (logs[0]["metadata_json"] or "")

    # Student cannot access /admin/activity-logs
    client = dig_app.test_client()
    code = f"LOG{uid.upper()}"
    AuthService.register_student_account(code, "Log Stu", f"log_{uid}@college.edu", "9876543210", "CSE", 2, "Pass1234")
    client.post("/student/login", data={"identifier": code, "password": "Pass1234"})
    assert client.get("/admin/activity-logs", follow_redirects=False).status_code == 403
    assert client.get("/admin/notifications", follow_redirects=False).status_code == 403
