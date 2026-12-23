from flask import Blueprint, render_template, request
from services.activity_log_service import ActivityLogService
from utils.security import staff_required

activity_bp = Blueprint("activity_logs", __name__, url_prefix="/admin/activity-logs")


@activity_bp.route("")
@staff_required
def index():
    page = max(1, request.args.get("page", 1, type=int))
    limit = 30
    offset = (page - 1) * limit
    action = request.args.get("action", "").strip()
    actor = request.args.get("actor", "").strip()
    start_date = request.args.get("start_date", "").strip() or None
    end_date = request.args.get("end_date", "").strip() or None
    search = request.args.get("search", "").strip()

    logs, total = ActivityLogService.get_logs_paginated(
        action=action or None,
        actor_username=actor or None,
        start_date=start_date,
        end_date=end_date,
        search=search or None,
        limit=limit,
        offset=offset,
    )
    actions, actors = ActivityLogService.get_filter_options()
    total_pages = (total + limit - 1) // limit if total > 0 else 1

    return render_template(
        "admin/activity_logs.html",
        logs=logs,
        total=total,
        page=page,
        total_pages=total_pages,
        actions=actions,
        actors=actors,
        action=action,
        actor=actor,
        start_date=start_date or "",
        end_date=end_date or "",
        search=search,
    )
