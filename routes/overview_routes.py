from flask import Blueprint, render_template, session
from database.connection import get_db_cursor

overview_bp = Blueprint("overview", __name__)


def _get_public_catalogue_summary(config_class=None):
    """Fetch aggregate, non-sensitive live counts from MySQL for the overview showcase."""
    summary = {
        "total_titles": 0,
        "total_physical_copies": 0,
        "departments_count": 0,
        "digital_resources": 0,
        "db_connected": False,
    }
    try:
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(
                """
                SELECT COUNT(*) AS titles,
                       COUNT(DISTINCT NULLIF(department, '')) AS depts
                FROM books
                WHERE is_active = 1
                """
            )
            b_row = cursor.fetchone() or {}
            cursor.execute("SELECT COUNT(*) AS copies FROM book_copies")
            c_row = cursor.fetchone() or {}
            cursor.execute("SELECT COUNT(*) AS docs FROM digital_resources WHERE is_active = 1")
            d_row = cursor.fetchone() or {}

            summary["total_titles"] = int(b_row.get("titles") or 0)
            summary["departments_count"] = int(b_row.get("depts") or 0)
            summary["total_physical_copies"] = int(c_row.get("copies") or 0)
            summary["digital_resources"] = int(d_row.get("docs") or 0)
            summary["db_connected"] = True
    except Exception:
        pass
    return summary


@overview_bp.route("/overview")
def index():
    summary = _get_public_catalogue_summary()
    role = session.get("role")
    is_staff = role in ("administrator", "librarian")
    is_student = role == "student"
    return render_template(
        "overview.html",
        summary=summary,
        is_staff=is_staff,
        is_student=is_student,
    )
