from flask import Blueprint, jsonify, render_template, request
from services.analytics_service import AnalyticsService
from utils.security import staff_required

analytics_bp = Blueprint("analytics", __name__, url_prefix="/analytics")
DEPARTMENTS = ["CSE", "AI/DS", "ECE", "EEE", "MECH", "CIVIL", "CHEM", "IT"]


@analytics_bp.route("")
@staff_required
def index():
    start_date = request.args.get("start_date", "").strip() or None
    end_date = request.args.get("end_date", "").strip() or None
    department = request.args.get("department", "").strip()

    data = AnalyticsService.get_analytics(
        start_date=start_date,
        end_date=end_date,
        department=department or None,
    )
    return render_template(
        "admin/analytics.html",
        analytics=data,
        departments=DEPARTMENTS,
        start_date=start_date or "",
        end_date=end_date or "",
        department=department,
    )


@analytics_bp.route("/data")
@staff_required
def json_data():
    start_date = request.args.get("start_date", "").strip() or None
    end_date = request.args.get("end_date", "").strip() or None
    department = request.args.get("department", "").strip()
    data = AnalyticsService.get_analytics(
        start_date=start_date,
        end_date=end_date,
        department=department or None,
    )
    # Convert Decimal KPI fields for JSON serialization
    kpis = dict(data["kpis"])
    for k in ("fines_assessed", "fines_collected", "outstanding_fines"):
        kpis[k] = float(kpis[k])
    data["kpis"] = kpis
    return jsonify(data), 200
