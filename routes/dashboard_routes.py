from flask import Blueprint, render_template, redirect, url_for, session
from services.loan_service import LoanService
from utils.security import login_required, staff_required

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/")
@login_required
def index():
    if session.get("role") == "student":
        return redirect(url_for("student_portal.dashboard"))
    if session.get("role") not in ("administrator", "librarian"):
        from flask import abort
        abort(403, description="You do not have permission to access this resource.")
    metrics = LoanService.get_dashboard_metrics()
    return render_template("dashboard.html", metrics=metrics)


@dashboard_bp.route("/dashboard")
@staff_required
def staff_dashboard():
    metrics = LoanService.get_dashboard_metrics()
    return render_template("dashboard.html", metrics=metrics)
