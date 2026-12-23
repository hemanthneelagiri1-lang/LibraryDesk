import os
from decimal import Decimal
from datetime import date, datetime
from flask import Flask, render_template, request, session, url_for
from config import Config
from utils.security import generate_csrf_token, validate_csrf
from routes import auth_bp, dashboard_bp, student_bp, book_bp, loan_bp, report_bp, student_portal_bp

def create_app(config_class=Config):
    """Application factory for LibraryDesk."""
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Register blueprints
    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(student_bp)
    app.register_blueprint(book_bp)
    app.register_blueprint(loan_bp)
    app.register_blueprint(report_bp)
    app.register_blueprint(student_portal_bp)

    # Global CSRF validation before each state-modifying request
    @app.before_request
    def before_request_security():
        # Exclude when testing with testing flag enabled
        if app.config.get("TESTING"):
            return
        validate_csrf()

    # Template Context Processors & Helpers
    @app.template_global("page_url")
    def page_url(target_page):
        args = request.args.copy()
        args["page"] = target_page
        return url_for(request.endpoint, **args)

    @app.context_processor
    def inject_global_template_vars():
        is_logged_in = bool(session.get("user_id") or session.get("student_id"))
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
            "app_name": "LibraryDesk",
            "today_date": date.today()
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
        description = getattr(error, 'description', "You do not have permission to access this resource or CSRF validation failed.")
        return render_template("errors/403.html", error_message=description), 403

    @app.errorhandler(404)
    def not_found_error(error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def internal_server_error(error):
        return render_template("errors/500.html"), 500

    return app

app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=Config.PORT, debug=Config.DEBUG)
