from flask import Blueprint, jsonify, render_template, request, redirect, url_for, session, flash
from services.book_service import BookService
from services.qr_service import QRService
from services.student_service import StudentService
from services.activity_log_service import ActivityLogService
from utils.network import resolve_phone_base_url
from utils.security import login_required, staff_required

qr_bp = Blueprint("qr", __name__)


def _book_qr_scan_url(qr_token: str) -> str:
    ctx = resolve_phone_base_url(request.url_root)
    base = ctx.get("base_url")
    path = url_for("qr.view_copy", token=qr_token)
    return f"{base}{path}" if base else path

DEPARTMENTS = ["CSE", "AI/DS", "ECE", "EEE", "MECH", "CIVIL", "CHEM", "IT"]


@qr_bp.route("/qr/manage")
@staff_required
def manage():
    page = max(1, request.args.get("page", 1, type=int))
    limit = 24
    offset = (page - 1) * limit
    department = request.args.get("department", "").strip()
    status = request.args.get("status", "").strip()
    search = request.args.get("search", "").strip()

    copies, total = QRService.get_all_copies_paginated(
        department=department or None,
        status=status or None,
        search=search or None,
        limit=limit,
        offset=offset,
    )
    total_pages = (total + limit - 1) // limit if total > 0 else 1

    return render_template(
        "qr/manage.html",
        copies=copies,
        total=total,
        page=page,
        total_pages=total_pages,
        departments=DEPARTMENTS,
        department=department,
        status=status,
        search=search,
    )


@qr_bp.route("/qr/bulk-generate", methods=["POST"])
@staff_required
def bulk_generate():
    created = QRService.bulk_generate_missing_copies()
    ActivityLogService.log_action("QR_BULK_GENERATE", f"Generated {created} missing physical copy QR codes", "book_copies")
    flash(f"Bulk QR generation completed: {created} missing physical copy QR code(s) created.", "success")
    return redirect(url_for("qr.manage"))


@qr_bp.route("/books/<int:book_id>/qr")
@staff_required
def book_copies(book_id):
    book = BookService.get_book_by_id(book_id)
    if not book:
        flash("Book record not found.", "warning")
        return redirect(url_for("books.index"))

    copies = QRService.get_copies_for_book(book_id)
    for c in copies:
        c["qr_svg"] = QRService.generate_qr_svg(_book_qr_scan_url(c["qr_token"]), box_size=5)

    return render_template("qr/book_copies.html", book=book, copies=copies)


@qr_bp.route("/books/<int:book_id>/qr/generate", methods=["POST"])
@staff_required
def generate_book_copies(book_id):
    extra = request.form.get("extra_copies", 0, type=int)
    extra = max(0, min(extra, 50))
    ok, res = QRService.generate_missing_copies_for_book(book_id, extra_copies=extra)
    if ok:
        ActivityLogService.log_action("QR_COPY_GENERATE", f"Generated {res} copy QR(s) for book #{book_id}", "book", book_id)
        flash(f"Generated {res} physical copy QR code(s) for this book.", "success")
    else:
        flash(res, "danger")
    return redirect(url_for("qr.book_copies", book_id=book_id))


@qr_bp.route("/qr/copy/<int:copy_id>/status", methods=["POST"])
@staff_required
def update_copy_status(copy_id):
    new_status = request.form.get("status", "").strip().upper()
    notes = request.form.get("condition_notes", "").strip()
    book_id = request.form.get("book_id", type=int)
    ok, msg = QRService.update_copy_status(copy_id, new_status, notes)
    if ok:
        ActivityLogService.log_action("QR_COPY_STATUS", msg, "book_copy", copy_id, {"status": new_status})
    flash(msg, "success" if ok else "danger")
    if book_id:
        return redirect(url_for("qr.book_copies", book_id=book_id))
    return redirect(url_for("qr.manage"))


@qr_bp.route("/books/qr-labels")
@staff_required
def printable_labels():
    book_id = request.args.get("book_id", type=int)
    department = request.args.get("department", "").strip()
    limit = request.args.get("limit", 36, type=int)
    limit = max(1, min(limit, 120))

    copies, total = QRService.get_all_copies_paginated(
        book_id=book_id,
        department=department or None,
        limit=limit,
        offset=0,
    )
    for c in copies:
        c["qr_svg"] = QRService.generate_qr_svg(_book_qr_scan_url(c["qr_token"]), box_size=4)

    return render_template(
        "qr/labels.html",
        copies=copies,
        total=total,
        book_id=book_id,
        department=department,
        departments=DEPARTMENTS,
    )


@qr_bp.route("/qr/scan")
@login_required
def scan():
    is_staff = session.get("role") in ("administrator", "librarian")
    students = []
    if is_staff:
        students, _ = StudentService.get_students(is_active=True, limit=500)
    return render_template("qr/scan.html", is_staff=is_staff, students=students)


@qr_bp.route("/qr/lookup", methods=["GET", "POST"])
@login_required
def lookup():
    token = (request.values.get("token") or "").strip()
    is_staff = session.get("role") in ("administrator", "librarian")
    copy_info = QRService.lookup_by_token_or_code(token, include_borrower=is_staff)
    if not copy_info:
        return jsonify({"found": False, "error": "No physical book copy matched that QR token or copy ID."}), 404

    payload = {
        "found": True,
        "copy_id": copy_info["id"],
        "copy_code": copy_info["copy_code"],
        "qr_token": copy_info["qr_token"],
        "status": copy_info["status"],
        "book_id": copy_info["book_id"],
        "title": copy_info["title"],
        "author": copy_info["author"],
        "department": copy_info["department"] or copy_info["category"],
        "shelf_location": copy_info["shelf_location"],
        "available_copies": copy_info["available_copies"],
        "total_copies": copy_info["total_copies"],
        "view_url": url_for("qr.view_copy", token=copy_info["qr_token"]),
    }
    if is_staff:
        payload["active_loan_id"] = copy_info.get("active_loan_id")
        payload["borrower_code"] = copy_info.get("borrower_code")
        payload["borrower_name"] = copy_info.get("borrower_name")
        payload["active_due_date"] = str(copy_info["active_due_date"]) if copy_info.get("active_due_date") else None
    return jsonify(payload), 200


@qr_bp.route("/qr/view/<string:token>")
@login_required
def view_copy(token):
    is_staff = session.get("role") in ("administrator", "librarian")
    copy_info = QRService.lookup_by_token_or_code(token, include_borrower=is_staff)
    if not copy_info:
        flash("Scanned QR code or copy token was not found.", "warning")
        return redirect(url_for("qr.scan"))

    students = []
    if is_staff and copy_info["status"] == "AVAILABLE":
        students, _ = StudentService.get_students(is_active=True, limit=500)

    qr_svg = QRService.generate_qr_svg(_book_qr_scan_url(copy_info["qr_token"]), box_size=5)
    return render_template(
        "qr/view_copy.html",
        copy=copy_info,
        is_staff=is_staff,
        students=students,
        qr_svg=qr_svg,
    )
