from flask import Blueprint, render_template, request, redirect, url_for, flash
from services.student_service import StudentService
from services.activity_log_service import ActivityLogService
from utils.security import staff_required

student_bp = Blueprint("students", __name__, url_prefix="/students")

@student_bp.route("")
@staff_required
def index():
    page = max(1, request.args.get("page", 1, type=int))
    limit = 15
    offset = (page - 1) * limit
    search = request.args.get("search", "").strip()
    department = request.args.get("department", "").strip()
    status_filter = request.args.get("status", "")

    is_active = None
    if status_filter == "active":
        is_active = True
    elif status_filter == "inactive":
        is_active = False

    students, total = StudentService.get_students(
        search_query=search,
        department=department,
        is_active=is_active,
        limit=limit,
        offset=offset
    )
    total_pages = (total + limit - 1) // limit if total > 0 else 1

    return render_template(
        "students/index.html",
        students=students,
        total=total,
        page=page,
        total_pages=total_pages,
        search=search,
        department=department,
        status_filter=status_filter
    )

@student_bp.route("/register", methods=["GET", "POST"])
@staff_required
def register():
    if request.method == "POST":
        student_code = request.form.get("student_code", "").strip()
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip()
        phone = request.form.get("phone", "").strip()
        department = request.form.get("department", "").strip()
        year_of_study = request.form.get("year_of_study", "").strip()

        success, result = StudentService.create_student(
            student_code=student_code,
            full_name=full_name,
            email=email,
            phone=phone,
            department=department,
            year_of_study=year_of_study
        )

        if success:
            ActivityLogService.log_action("STUDENT_CREATE", f"Registered student '{full_name}' ({student_code.upper()})", "student", result)
            flash(f"Student '{full_name}' ({student_code.upper()}) registered successfully!", "success")
            return redirect(url_for("students.view", student_id=result))
        else:
            flash(result, "danger")

    return render_template("students/add.html")

@student_bp.route("/<int:student_id>")
@staff_required
def view(student_id):
    profile = StudentService.get_student_profile(student_id)
    if not profile:
        flash("Student record not found.", "warning")
        return redirect(url_for("students.index"))

    return render_template("students/view.html", profile=profile)

@student_bp.route("/<int:student_id>/edit", methods=["GET", "POST"])
@staff_required
def edit(student_id):
    student = StudentService.get_student_by_id(student_id)
    if not student:
        flash("Student record not found.", "warning")
        return redirect(url_for("students.index"))

    if request.method == "POST":
        student_code = request.form.get("student_code", "").strip()
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip()
        phone = request.form.get("phone", "").strip()
        department = request.form.get("department", "").strip()
        year_of_study = request.form.get("year_of_study", "").strip()
        is_active = True if request.form.get("is_active") == "1" else False

        success, msg = StudentService.update_student(
            student_id=student_id,
            student_code=student_code,
            full_name=full_name,
            email=email,
            phone=phone,
            department=department,
            year_of_study=year_of_study,
            is_active=is_active
        )

        if success:
            ActivityLogService.log_action("STUDENT_UPDATE", f"Updated student #{student_id} ({student_code.upper()})", "student", student_id)
            flash("Student details updated successfully.", "success")
            return redirect(url_for("students.view", student_id=student_id))
        else:
            flash(msg, "danger")

    return render_template("students/edit.html", student=student)

@student_bp.route("/<int:student_id>/toggle-status", methods=["POST"])
@staff_required
def toggle_status(student_id):
    success, msg = StudentService.toggle_active_status(student_id)
    if success:
        ActivityLogService.log_action("STUDENT_TOGGLE", f"Student #{student_id}: {msg}", "student", student_id)
        flash(msg, "success")
    else:
        flash(msg, "danger")
    return redirect(url_for("students.view", student_id=student_id))

@student_bp.route("/<int:student_id>/delete", methods=["POST"])
@staff_required
def delete(student_id):
    success, msg = StudentService.delete_student(student_id)
    if success:
        ActivityLogService.log_action("STUDENT_DELETE", f"Deleted student #{student_id}", "student", student_id)
        flash(msg, "success")
        return redirect(url_for("students.index"))
    else:
        flash(msg, "danger")
        return redirect(url_for("students.view", student_id=student_id))
