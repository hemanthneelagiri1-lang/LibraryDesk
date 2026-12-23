import os
from decimal import Decimal
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()


class Config:
    """Base application configuration parameters."""
    SECRET_KEY = os.getenv("SECRET_KEY", "default-dev-secret-key-change-in-production")
    FLASK_ENV = os.getenv("FLASK_ENV", "development")
    DEBUG = os.getenv("FLASK_DEBUG", "0") == "1"
    HOST = os.getenv("HOST", "0.0.0.0")
    PORT = int(os.getenv("PORT", 5000))

    # Database Configuration
    DB_HOST = os.getenv("DB_HOST", "localhost")
    DB_PORT = int(os.getenv("DB_PORT", 3306))
    DB_USER = os.getenv("DB_USER", "root")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    DB_NAME = os.getenv("DB_NAME", "library_management")
    DB_POOL_SIZE = int(os.getenv("DB_POOL_SIZE", 8))

    # Business Rules
    MAX_ACTIVE_BOOKS = int(os.getenv("MAX_ACTIVE_BOOKS", 3))
    DEFAULT_LOAN_DAYS = int(os.getenv("DEFAULT_LOAN_DAYS", 14))
    FINE_RATE_PER_DAY = Decimal(str(os.getenv("FINE_RATE_PER_DAY", "2.00")))
    RESERVATION_EXPIRY_HOURS = int(os.getenv("RESERVATION_EXPIRY_HOURS", 48))

    # Upload & Request Limits
    MAX_CONTENT_LENGTH = int(os.getenv("MAX_CONTENT_LENGTH", 20 * 1024 * 1024))  # 20 MB (supports PDF resources)
    UPLOAD_ROOT = os.getenv("UPLOAD_ROOT", "")
    DIGITAL_UPLOAD_ROOT = os.getenv("DIGITAL_UPLOAD_ROOT", "")
    PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
    LAN_BASE_URL = os.getenv("LAN_BASE_URL", "").strip().rstrip("/")
    PAIRING_TOKEN_SECONDS = int(os.getenv("PAIRING_TOKEN_SECONDS", 180))

    # Email / SMTP Notification Settings
    MAIL_ENABLED = os.getenv("MAIL_ENABLED", "0") == "1"
    SMTP_HOST = os.getenv("SMTP_HOST", "")
    SMTP_PORT = int(os.getenv("SMTP_PORT", 587))
    SMTP_USERNAME = os.getenv("SMTP_USERNAME", "")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
    SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "1") == "1"
    MAIL_FROM_EMAIL = os.getenv("MAIL_FROM_EMAIL", "noreply@librarydesk.local")
    MAIL_FROM_NAME = os.getenv("MAIL_FROM_NAME", "LibraryDesk College Library")

    # Session Security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "0") == "1"
    PERMANENT_SESSION_LIFETIME = 86400  # 24 hours in seconds


class ProductionConfig(Config):
    """Hardened configuration when FLASK_ENV=production is explicitly enabled."""
    DEBUG = False
    FLASK_ENV = "production"
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "1") == "1"
    PREFERRED_URL_SCHEME = "https"


class TestConfig(Config):
    """Configuration for automated testing."""
    TESTING = True
    DEBUG = True
    SESSION_COOKIE_SECURE = False
    DB_NAME = os.getenv("TEST_DB_NAME", "library_management_test")
    SECRET_KEY = "test-secret-key-do-not-use-in-production"


def get_config():
    """Select active configuration class based on FLASK_ENV."""
    env = os.getenv("FLASK_ENV", "development").strip().lower()
    if env == "production":
        return ProductionConfig
    return Config
