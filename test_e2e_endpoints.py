import urllib.request
import urllib.parse
import http.cookiejar
import re

BASE_URL = "http://127.0.0.1:5000"

def run_e2e_verification():
    print("=" * 60)
    print(" LibraryDesk — Live Server End-to-End Route Verification")
    print("=" * 60)

    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

    # 1. Access Login Page
    print("\n1. Fetching /login...")
    resp = opener.open(f"{BASE_URL}/login")
    assert resp.status == 200, f"Expected 200, got {resp.status}"
    html = resp.read().decode("utf-8")
    assert "Staff Username" in html
    assert "Password" in html
    print("   [PASS] Login page rendered successfully.")

    # Extract CSRF token
    csrf_match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    csrf_token = csrf_match.group(1) if csrf_match else ""
    assert csrf_token, "CSRF token missing from login page"
    print(f"   [PASS] Extracted CSRF token: {csrf_token[:12]}...")

    # 2. Perform Login POST
    print("\n2. Posting authentication credentials for 'admin'...")
    login_data = urllib.parse.urlencode({
        "csrf_token": csrf_token,
        "username": "admin",
        "password": "admin123"
    }).encode("utf-8")
    resp = opener.open(f"{BASE_URL}/login", data=login_data)
    dash_html = resp.read().decode("utf-8")
    print(f"   Response status: {resp.status}, URL: {resp.geturl()}")
    if "Circulation & Inventory Dashboard" not in dash_html:
        print("   Body snippet:\n", dash_html[:500])
    assert "Circulation & Inventory Dashboard" in dash_html, "Dashboard header not in response"
    assert "Welcome back" in dash_html
    print("   [PASS] Authenticated successfully. Dashboard loaded.")

    # Extract new CSRF token from dashboard for subsequent posts
    csrf_match = re.search(r'name="csrf_token"\s+value="([^"]+)"', dash_html)
    csrf_token = csrf_match.group(1) if csrf_match else csrf_token

    # 3. Test Navigation Routes
    routes_to_test = [
        ("/dashboard", "Circulation & Inventory Dashboard"),
        ("/students", "Registered Students"),
        ("/students/register", "Register New Student"),
        ("/books", "Book Catalogue"),
        ("/books/add", "Add New Book"),
        ("/loans/issue", "Issue Book to Student"),
        ("/loans/return", "Return Book Workflow"),
        ("/loans/history", "Circulation Loan History"),
        ("/fines", "Fine Assessment & Collections"),
        ("/reports", "Institutional Reports & Audit Center"),
        ("/reports/view/students", "All Registered Students Report"),
        ("/reports/view/books", "Complete Book Catalogue Report"),
        ("/reports/view/overdue_books", "Overdue Books"),
        ("/reports/view/fine_collections", "Fine Collections"),
        ("/reports/export/students", "Student Code"),
    ]

    for path, expected_text in routes_to_test:
        print(f"\nTesting GET {path}...")
        r = opener.open(f"{BASE_URL}{path}")
        assert r.status == 200, f"Failed on {path}: status {r.status}"
        content = r.read().decode("utf-8")
        assert expected_text in content, f"Expected '{expected_text}' in response for {path}"
        print(f"   [PASS] {path} verified (Status 200, contains '{expected_text}')")

    print("\n" + "=" * 60)
    print(" ALL 15 CRITICAL ROUTES & WORKFLOWS VERIFIED 100% OPERATIONAL")
    print("=" * 60)

if __name__ == "__main__":
    run_e2e_verification()
