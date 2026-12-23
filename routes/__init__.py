from .auth_routes import auth_bp
from .dashboard_routes import dashboard_bp
from .student_routes import student_bp
from .book_routes import book_bp
from .loan_routes import loan_bp
from .report_routes import report_bp
from .student_portal_routes import student_portal_bp

__all__ = [
    "auth_bp",
    "dashboard_bp",
    "student_bp",
    "book_bp",
    "loan_bp",
    "report_bp",
    "student_portal_bp",
]
