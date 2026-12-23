from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from services.auth_service import AuthService
from services.activity_log_service import ActivityLogService
from utils.security import is_authenticated

auth_bp = Blueprint("auth", __name__)

DEPARTMENTS = [
    "CSE",
    "AI/DS",
    "ECE",
    "EEE",
    "MECH",
    "CIVIL",
    "CHEM",
    "IT",
]


def _redirect_for_session():
    if session.get("role") == "student":
        return redirect(url_for("student_portal.dashboard"))
    return redirect(url_for("dashboard.index"))


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if is_authenticated():
        return _redirect_for_session()

    default_tab = request.args.get("tab", "staff")
    if default_tab not in ("staff", "student"):
        default_tab = "staff"

    if request.method == "POST":
        login_type = request.form.get("login_type", "staff").strip().lower()
        if login_type == "student":
            default_tab = "student"
            identifier = request.form.get("identifier", "").strip()
            password = request.form.get("password", "")
            success, result = AuthService.authenticate_student(identifier, password)
            if success:
                student = result
                session.clear()
                session["student_id"] = student.id
                session["student_code"] = student.student_code
                session["username"] = student.student_code
                session["full_name"] = student.full_name
                session["profile_image"] = student.profile_image
                session["role"] = "student"
                flash(f"Welcome back, {student.full_name}!", "success")

                next_url = request.args.get("next")
                if next_url and next_url.startswith("/") and not next_url.startswith("//"):
                    return redirect(next_url)
                return redirect(url_for("student_portal.dashboard"))
            else:
                flash(result, "danger")
        else:
            default_tab = "staff"
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            success, result = AuthService.authenticate(username, password)
            if success:
                user = result
                session.clear()
                session["user_id"] = user.id
                session["username"] = user.username
                session["full_name"] = user.full_name
                session["role"] = user.role
                ActivityLogService.log_action(
                    "STAFF_LOGIN", f"Staff user '{user.username}' logged in", "user", user.id
                )
                flash(f"Welcome back, {user.full_name}!", "success")

                next_url = request.args.get("next")
                if next_url and next_url.startswith("/") and not next_url.startswith("//"):
                    return redirect(next_url)
                return redirect(url_for("dashboard.index"))
            else:
                flash(result, "danger")

    return render_template("login.html", default_tab=default_tab)


@auth_bp.route("/student/login", methods=["GET", "POST"])
def student_login():
    if is_authenticated():
        return _redirect_for_session()

    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip()
        password = request.form.get("password", "")
        success, result = AuthService.authenticate_student(identifier, password)
        if success:
            student = result
            session.clear()
            session["student_id"] = student.id
            session["student_code"] = student.student_code
            session["username"] = student.student_code
            session["full_name"] = student.full_name
            session["profile_image"] = student.profile_image
            session["role"] = "student"
            flash(f"Welcome back, {student.full_name}!", "success")

            next_url = request.args.get("next")
            if next_url and next_url.startswith("/") and not next_url.startswith("//"):
                return redirect(next_url)
            return redirect(url_for("student_portal.dashboard"))
        else:
            flash(result, "danger")

    return render_template("login.html", default_tab="student")


@auth_bp.route("/student/register", methods=["GET", "POST"])
def student_register():
    if is_authenticated():
        return _redirect_for_session()

    form_data = {}
    if request.method == "POST":
        student_code = request.form.get("student_code", "").strip()
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip()
        phone = request.form.get("phone", "").strip()
        department = request.form.get("department", "").strip()
        year_of_study = request.form.get("year_of_study", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        form_data = {
            "student_code": student_code,
            "full_name": full_name,
            "email": email,
            "phone": phone,
            "department": department,
            "year_of_study": year_of_study,
        }

        if password != confirm_password:
            flash("Passwords do not match.", "danger")
        else:
            success, result = AuthService.register_student_account(
                student_code=student_code,
                full_name=full_name,
                email=email,
                phone=phone,
                department=department,
                year_of_study=year_of_study,
                password=password,
            )
            if success:
                flash(
                    f"Registration successful for {student_code.upper()}! You can now sign in.",
                    "success",
                )
                return redirect(url_for("auth.student_login"))
            else:
                flash(result, "danger")

    return render_template("register_student.html", departments=DEPARTMENTS, form_data=form_data)


@auth_bp.route("/logout", methods=["GET", "POST"])
def logout():
    if session.get("user_id") and session.get("role") in ("administrator", "librarian"):
        ActivityLogService.log_action(
            "STAFF_LOGOUT", f"Staff user '{session.get('username')}' logged out", "user", session.get("user_id")
        )
    session.clear()
    flash("You have been securely logged out.", "info")
    return redirect(url_for("auth.login"))
