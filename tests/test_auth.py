import pytest
from app import create_app
from config import Config
from services.auth_service import AuthService

class TestAuthentication:
    """Automated tests for security, password hashing, and session protection."""

    def test_password_hashing(self):
        """Passwords must be hashed using secure scrypt/pbkdf2 and never stored plaintext."""
        plain = "SuperSecret123"
        pwd_hash = AuthService.hash_password(plain)

        assert pwd_hash != plain
        assert AuthService.verify_password(plain, pwd_hash)
        assert not AuthService.verify_password("WrongPassword", pwd_hash)

    def test_unauthenticated_access_redirect(self):
        """Unauthenticated requests to management routes must be redirected to login."""
        app = create_app(Config)
        app.config["TESTING"] = True
        client = app.test_client()

        # Attempt to access dashboard without logging in
        res = client.get("/", follow_redirects=False)
        assert res.status_code == 302
        assert "/login" in res.headers["Location"]

        # Attempt to access students without logging in
        res = client.get("/students", follow_redirects=False)
        assert res.status_code == 302
        assert "/login" in res.headers["Location"]

        # Attempt to access book catalog without logging in
        res = client.get("/books", follow_redirects=False)
        assert res.status_code == 302
        assert "/login" in res.headers["Location"]

        # Attempt to access issue desk without logging in
        res = client.get("/loans/issue", follow_redirects=False)
        assert res.status_code == 302
        assert "/login" in res.headers["Location"]
