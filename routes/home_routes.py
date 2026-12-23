from flask import Blueprint, render_template, session
from routes.overview_routes import _get_public_catalogue_summary

home_bp = Blueprint("home", __name__)


@home_bp.route("/home")
def index():
    """Public LOOOP-inspired LibraryDesk landing page with real aggregate DB metrics."""
    summary = _get_public_catalogue_summary()
    role = session.get("role")
    is_staff = role in ("administrator", "librarian")
    is_student = role == "student"
    return render_template(
        "home.html",
        summary=summary,
        is_staff=is_staff,
        is_student=is_student,
    )
