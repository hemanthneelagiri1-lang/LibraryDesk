from .auth_routes import auth_bp
from .dashboard_routes import dashboard_bp
from .student_routes import student_bp
from .book_routes import book_bp
from .loan_routes import loan_bp
from .report_routes import report_bp
from .student_portal_routes import student_portal_bp
from .qr_routes import qr_bp
from .admin_notification_routes import admin_notif_bp
from .analytics_routes import analytics_bp
from .digital_library_routes import digital_bp
from .activity_log_routes import activity_bp
from .overview_routes import overview_bp
from .home_routes import home_bp
from .mobile_connect_routes import mobile_connect_bp

__all__ = [
    "auth_bp",
    "dashboard_bp",
    "student_bp",
    "book_bp",
    "loan_bp",
    "report_bp",
    "student_portal_bp",
    "qr_bp",
    "admin_notif_bp",
    "analytics_bp",
    "digital_bp",
    "activity_bp",
    "overview_bp",
    "home_bp",
    "mobile_connect_bp",
]
