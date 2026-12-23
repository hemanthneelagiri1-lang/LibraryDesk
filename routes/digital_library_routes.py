from flask import Blueprint, render_template, request, redirect, url_for, session, flash, send_from_directory, abort
from services.digital_library_service import DigitalLibraryService
from services.activity_log_service import ActivityLogService
from utils.security import login_required, staff_required

digital_bp = Blueprint("digital_library", __name__, url_prefix="/digital-library")

DEPARTMENTS = ["CSE", "AI/DS", "ECE", "EEE", "MECH", "CIVIL", "CHEM", "IT"]
CATEGORIES = ["Lecture Notes", "Textbook / Reference", "Lab Manual", "Question Bank", "Research Paper", "Project Guide"]
SEMESTERS = ["Sem 1", "Sem 2", "Sem 3", "Sem 4", "Sem 5", "Sem 6", "Sem 7", "Sem 8"]


@digital_bp.route("")
@login_required
def index():
    page = max(1, request.args.get("page", 1, type=int))
    limit = 12
    offset = (page - 1) * limit
    search = request.args.get("search", "").strip()
    department = request.args.get("department", "").strip()
    category = request.args.get("category", "").strip()
    semester = request.args.get("semester", "").strip()

    is_staff = session.get("role") in ("administrator", "librarian")
    resources, total = DigitalLibraryService.get_resources_paginated(
        search=search or None,
        department=department or None,
        category=category or None,
        semester=semester or None,
        active_only=True,
        limit=limit,
        offset=offset,
    )
    total_pages = (total + limit - 1) // limit if total > 0 else 1

    return render_template(
        "digital_library/index.html",
        resources=resources,
        total=total,
        page=page,
        total_pages=total_pages,
        departments=DEPARTMENTS,
        categories=CATEGORIES,
        semesters=SEMESTERS,
        search=search,
        department=department,
        category=category,
        semester=semester,
        is_staff=is_staff,
    )


@digital_bp.route("/manage")
@staff_required
def manage():
    page = max(1, request.args.get("page", 1, type=int))
    limit = 20
    offset = (page - 1) * limit
    search = request.args.get("search", "").strip()
    department = request.args.get("department", "").strip()

    resources, total = DigitalLibraryService.get_resources_paginated(
        search=search or None,
        department=department or None,
        active_only=False,
        limit=limit,
        offset=offset,
    )
    total_pages = (total + limit - 1) // limit if total > 0 else 1

    return render_template(
        "digital_library/manage.html",
        resources=resources,
        total=total,
        page=page,
        total_pages=total_pages,
        departments=DEPARTMENTS,
        categories=CATEGORIES,
        semesters=SEMESTERS,
        search=search,
        department=department,
    )


@digital_bp.route("/upload", methods=["POST"])
@staff_required
def upload():
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    department = request.form.get("department", "").strip()
    subject = request.form.get("subject", "").strip()
    category = request.form.get("category", "").strip()
    semester = request.form.get("semester", "").strip()
    pdf_file = request.files.get("pdf_file")

    ok, res = DigitalLibraryService.create_resource(
        title=title,
        description=description,
        department=department,
        subject=subject,
        category=category,
        semester=semester,
        file_storage=pdf_file,
        uploaded_by=session.get("user_id"),
    )
    if ok:
        ActivityLogService.log_action(
            action="DIGITAL_UPLOAD",
            summary=f"Uploaded PDF resource '{title}' ({department})",
            target_type="digital_resource",
            target_id=res,
            metadata={"department": department, "subject": subject, "category": category},
        )
        flash(f"PDF resource '{title}' uploaded successfully.", "success")
    else:
        flash(res, "danger")
    return redirect(url_for("digital_library.manage"))


@digital_bp.route("/<int:resource_id>/toggle", methods=["POST"])
@staff_required
def toggle(resource_id):
    ok, msg = DigitalLibraryService.toggle_status(resource_id)
    if ok:
        ActivityLogService.log_action(
            action="DIGITAL_TOGGLE",
            summary=msg,
            target_type="digital_resource",
            target_id=resource_id,
        )
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("digital_library.manage"))


def _serve_pdf(resource_id: int, as_attachment: bool):
    resource = DigitalLibraryService.get_resource_by_id(resource_id)
    if not resource:
        abort(404)
    is_staff = session.get("role") in ("administrator", "librarian")
    if not resource["is_active"] and not is_staff:
        abort(403, description="This digital resource is currently inactive.")

    storage_dir, stored_name = DigitalLibraryService.get_safe_file_path(resource)
    if not storage_dir:
        abort(404)

    return send_from_directory(
        storage_dir,
        stored_name,
        mimetype="application/pdf",
        as_attachment=as_attachment,
        download_name=resource["original_filename"],
    )


@digital_bp.route("/<int:resource_id>/view")
@login_required
def view_pdf(resource_id):
    return _serve_pdf(resource_id, as_attachment=False)


@digital_bp.route("/<int:resource_id>/download")
@login_required
def download_pdf(resource_id):
    return _serve_pdf(resource_id, as_attachment=True)
