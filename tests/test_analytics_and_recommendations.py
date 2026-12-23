import uuid
import pytest
from app import create_app
from config import Config, TestConfig
from database.migrations import run_migrations
from services.analytics_service import AnalyticsService
from services.auth_service import AuthService
from services.book_service import BookService
from services.loan_service import LoanService
from services.qr_service import QRService
from services.recommendation_service import RecommendationService


@pytest.fixture(scope="module")
def ana_app():
    run_migrations(TestConfig)
    app = create_app(TestConfig)
    app.config["TESTING"] = True
    return app


def test_analytics_real_data_aggregations_and_filters(monkeypatch, ana_app):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)
    uid = uuid.uuid4().hex[:6].upper()

    ok_b, bid = BookService.create_book(
        f"Analytics Book {uid}", "Author", "Pub", "AI/DS", 2024, 3, "AN-1", f"978-{uid}-AN1", department="AI/DS"
    )
    assert ok_b
    copies = QRService.get_copies_for_book(bid)
    QRService.update_copy_status(copies[0]["id"], "LOST", "Lost during inventory")

    data = AnalyticsService.get_analytics(department="AI/DS")
    assert data["kpis"]["total_books"] >= 1
    assert data["kpis"]["lost_copies"] >= 1
    assert len(data["inventory_chart"]["values"]) == 4

    # Staff can access /analytics & /analytics/data; student gets 403
    uname = f"ana_{uid.lower()}"
    AuthService.create_user("Analytics Admin", uname, "AdminPass123", role="administrator")
    client = ana_app.test_client()
    client.post("/login", data={"login_type": "staff", "username": uname, "password": "AdminPass123"})

    r_html = client.get("/analytics?department=AI/DS")
    assert r_html.status_code == 200
    assert b"Advanced Library Analytics" in r_html.data

    r_json = client.get("/analytics/data?department=AI/DS")
    assert r_json.status_code == 200
    assert r_json.get_json()["kpis"]["lost_copies"] >= 1

    client.get("/logout")
    code = f"AST{uid}"
    AuthService.register_student_account(code, "Ana Stu", f"ast_{uid.lower()}@college.edu", "9876543210", "CSE", 2, "Pass1234")
    client.post("/student/login", data={"identifier": code, "password": "Pass1234"})
    assert client.get("/analytics", follow_redirects=False).status_code == 403


def test_recommendations_with_and_without_history(monkeypatch, ana_app):
    monkeypatch.setattr(Config, "DB_NAME", TestConfig.DB_NAME)
    uid = uuid.uuid4().hex[:6].upper()

    ok_s1, sid_no_hist = AuthService.register_student_account(
        f"RH0{uid}", "New Student", f"rh0_{uid.lower()}@college.edu", "9876543210", "ECE", 1, "Pass1234"
    )
    ok_s2, sid_hist = AuthService.register_student_account(
        f"RH1{uid}", "Reader Student", f"rh1_{uid.lower()}@college.edu", "9876543211", "CSE", 3, "Pass1234"
    )
    assert ok_s1 and ok_s2

    ok_b1, bid1 = BookService.create_book(f"Rec Seed {uid}", "A", "P", "Algorithms", 2024, 2, "R-1", f"978-{uid}-RC1", department="CSE")
    ok_b2, bid2 = BookService.create_book(f"Rec Match {uid}", "B", "P", "Algorithms", 2024, 2, "R-2", f"978-{uid}-RC2", department="CSE")
    assert ok_b1 and ok_b2

    # Student without history still gets popular/recent/department fallback
    rec_new = RecommendationService.get_recommendations_for_student(sid_no_hist, limit=6)
    assert rec_new["has_history"] is False
    assert len(rec_new["recent"]) >= 1

    # Student 2 borrows bid1 -> gets personalized recommendation including reason (and excludes bid1!)
    LoanService.issue_book(sid_hist, bid1)
    rec_hist = RecommendationService.get_recommendations_for_student(sid_hist, limit=8)
    assert rec_hist["has_history"] is True
    pers_ids = [b["id"] for b in rec_hist["personalized"]]
    assert bid1 not in pers_ids
    assert any("Based on your interest" in b["reason"] for b in rec_hist["personalized"])

    client = ana_app.test_client()
    client.post("/student/login", data={"identifier": f"RH1{uid}", "password": "Pass1234"})
    res = client.get("/student/recommendations")
    assert res.status_code == 200
    assert b"Discover Recommended Books" in res.data
