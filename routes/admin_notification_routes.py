import uuid
from flask import Blueprint, render_template, request, redirect, url_for, flash
from services.email_service import EmailService
from services.notification_service import NotificationService
from services.activity_log_service import ActivityLogService
from utils.security import staff_required

admin_notif_bp = Blueprint("admin_notifications", __name__, url_prefix="/admin/notifications")


@admin_notif_bp.route("", methods=["GET"])
@staff_required
def index():
    page = max(1, request.args.get("page", 1, type=int))
    status = request.args.get("status", "").strip()
    category = request.args.get("category", "").strip()
    limit = 20
    offset = (page - 1) * limit

    prefs = EmailService.get_preferences()
    logs, total = EmailService.get_email_logs(
        limit=limit, offset=offset, status=status or None, category=category or None
    )
    total_pages = (total + limit - 1) // limit if total > 0 else 1

    return render_template(
        "admin/notifications.html",
        prefs=prefs,
        logs=logs,
        total=total,
        page=page,
        total_pages=total_pages,
        status=status,
        category=category,
    )


@admin_notif_bp.route("/preferences", methods=["POST"])
@staff_required
def update_preferences():
    prefs = EmailService.get_preferences()
    for p in prefs:
        cat = p["category"]
        enabled = request.form.get(f"pref_{cat}") == "1"
        EmailService.update_preference(cat, enabled)
    ActivityLogService.log_action("NOTIF_PREFS_UPDATE", "Updated email notification category preferences", "notification_preferences")
    flash("Notification preferences updated successfully.", "success")
    return redirect(url_for("admin_notifications.index"))


@admin_notif_bp.route("/announce", methods=["POST"])
@staff_required
def send_announcement():
    title = request.form.get("title", "").strip()
    message = request.form.get("message", "").strip()
    if not title or not message:
        flash("Both announcement title and message are required.", "danger")
        return redirect(url_for("admin_notifications.index"))

    dedup_prefix = f"ann_{uuid.uuid4().hex[:10]}"
    students = NotificationService.broadcast_announcement(title, message, dedup_prefix=dedup_prefix)
    for stu in students:
        if stu.get("email"):
            EmailService.send_notification_email(
                recipient_email=stu["email"],
                category="ANNOUNCEMENT",
                subject=f"LibraryDesk Announcement: {title}",
                title=title,
                body_text=message,
                action_url="/student/notifications",
                student_id=stu["id"],
                dedup_key=f"{dedup_prefix}_{stu['id']}",
            )
    ActivityLogService.log_action("ANNOUNCEMENT_BROADCAST", f"Broadcast announcement '{title}' to {len(students)} student(s)", "announcement")
    flash(f"Announcement dispatched to {len(students)} active student(s).", "success")
    return redirect(url_for("admin_notifications.index"))


@admin_notif_bp.route("/sweep", methods=["POST"])
@staff_required
def sweep_reminders():
    cnt = EmailService.run_due_and_overdue_sweep()
    flash(f"Due-date & overdue reminder sweep completed ({cnt} event(s) processed).", "success")
    return redirect(url_for("admin_notifications.index"))
