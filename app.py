import logging
import os
from decimal import Decimal
from datetime import date, datetime
from flask import Flask, jsonify, render_template, request, session, url_for
from werkzeug.middleware.proxy_fix import ProxyFix
from config import Config, get_config
from database.connection import get_db_cursor
from utils.security import generate_csrf_token, validate_csrf
from routes import (
    auth_bp,
    dashboard_bp,
    student_bp,
    book_bp,
    loan_bp,
    report_bp,
    student_portal_bp,
    qr_bp,
    admin_notif_bp,
    analytics_bp,
    digital_bp,
    activity_bp,
    overview_bp,
    home_bp,
    mobile_connect_bp,
)


def create_app(config_class=None):
    """Application factory for LibraryDesk."""
    if config_class is None:
        config_class = get_config()

    app = Flask(__name__)
    app.config.from_object(config_class)

    # Respect reverse proxy headers (Render, Railway, Nginx) for HTTPS scheme & client IP
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    # Structured production logging
    if not app.debug and not app.testing:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        )
        if app.config.get("SECRET_KEY") == "default-dev-secret-key-change-in-production":
            app.logger.warning("SECRET_KEY is using the default development fallback. Set SECRET_KEY in environment!")

    # Register blueprints
    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(student_bp)
    app.register_blueprint(book_bp)
    app.register_blueprint(loan_bp)
    app.register_blueprint(report_bp)
    app.register_blueprint(student_portal_bp)
    app.register_blueprint(qr_bp)
    app.register_blueprint(admin_notif_bp)
    app.register_blueprint(analytics_bp)
    app.register_blueprint(digital_bp)
    app.register_blueprint(activity_bp)
    app.register_blueprint(overview_bp)
    app.register_blueprint(home_bp)
    app.register_blueprint(mobile_connect_bp)

    # Health check endpoint for hosting providers (Render, Railway, uptime monitors)
    @app.route("/health")
    def health_check():
        try:
            with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
                cursor.execute("SELECT 1 AS ok")
                cursor.fetchone()
            return jsonify({"status": "ok", "database": "connected"}), 200
        except Exception:
            return jsonify({"status": "degraded", "database": "unavailable"}), 503

    # Global CSRF validation before each state-modifying request
    @app.before_request
    def before_request_security():
        if app.config.get("TESTING"):
            return
        validate_csrf()

    # HTTP Security Headers on every response
    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
        return response

    # Template Context Processors & Helpers
    @app.template_global("page_url")
    def page_url(target_page):
        args = request.args.copy()
        args["page"] = target_page
        return url_for(request.endpoint, **args)

    @app.context_processor
    def inject_global_template_vars():
        is_logged_in = bool(session.get("user_id") or session.get("student_id"))
        unread_notif_count = 0
        recent_notifications = []
        if session.get("role") == "student" and session.get("student_id"):
            try:
                from services.notification_service import NotificationService
                sid = session.get("student_id")
                unread_notif_count, recent_notifications = NotificationService.get_bell_summary(sid, limit=5)
            except Exception:
                unread_notif_count = 0
                recent_notifications = []
        return {
            "csrf_token": generate_csrf_token,
            "current_user": {
                "id": session.get("user_id"),
                "student_id": session.get("student_id"),
                "student_code": session.get("student_code"),
                "username": session.get("username"),
                "full_name": session.get("full_name"),
                "role": session.get("role"),
                "profile_image": session.get("profile_image"),
            } if is_logged_in else None,
            "unread_notif_count": unread_notif_count,
            "recent_notifications": recent_notifications,
            "app_name": "LibraryDesk",
            "today_date": date.today(),
        }

    # Custom Jinja2 Filters
    @app.template_filter("currency")
    def currency_filter(val):
        if val is None:
            return "₹0.00"
        try:
            d = Decimal(str(val))
            return f"₹{d:,.2f}"
        except Exception:
            return f"₹{val}"

    @app.template_filter("format_date")
    def format_date_filter(val, fmt="%d %b %Y"):
        if not val:
            return "—"
        if isinstance(val, (date, datetime)):
            return val.strftime(fmt)
        try:
            dt = datetime.strptime(str(val)[:10], "%Y-%m-%d")
            return dt.strftime(fmt)
        except Exception:
            return str(val)

    # HTTP Error Handlers
    @app.errorhandler(403)
    def forbidden_error(error):
        description = getattr(
            error,
            "description",
            "You do not have permission to access this resource or CSRF validation failed.",
        )
        return render_template("errors/403.html", error_message=description), 403

    @app.errorhandler(404)
    def not_found_error(error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(413)
    def payload_too_large_error(error):
        return render_template("errors/403.html", error_message="Uploaded file exceeds the maximum allowed request size (20 MB)."), 413

    @app.errorhandler(500)
    def internal_server_error(error):
        return render_template("errors/500.html"), 500

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=Config.PORT, debug=Config.DEBUG)
