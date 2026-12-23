import functools
import secrets
from flask import session, redirect, url_for, request, abort, flash


def is_authenticated():
    """Return True if either a staff user or student is logged in."""
    return bool(session.get("user_id") or session.get("student_id"))


def current_role():
    """Return the active session role ('administrator', 'librarian', 'student', or None)."""
    return session.get("role")


def login_required(view_func):
    """Decorator to enforce authenticated session (staff or student)."""
    @functools.wraps(view_func)
    def decorated_function(*args, **kwargs):
        if not is_authenticated():
            flash("Please log in to access this page.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        return view_func(*args, **kwargs)
    return decorated_function


def roles_required(*allowed_roles):
    """Decorator to enforce authentication and strict role-based authorization."""
    def decorator(view_func):
        @functools.wraps(view_func)
        def decorated_function(*args, **kwargs):
            if not is_authenticated():
                flash("Please log in to access this page.", "warning")
                return redirect(url_for("auth.login", next=request.path))
            if session.get("role") not in allowed_roles:
                abort(403, description="You do not have permission to access this resource.")
            return view_func(*args, **kwargs)
        return decorated_function
    return decorator


def staff_required(view_func):
    """Allow only library staff ('administrator' or 'librarian')."""
    return roles_required("administrator", "librarian")(view_func)


def admin_required(view_func):
    """Allow only 'administrator' role."""
    return roles_required("administrator")(view_func)


def student_required(view_func):
    """Allow only authenticated students ('student' role with valid student_id)."""
    @functools.wraps(view_func)
    def decorated_function(*args, **kwargs):
        if not is_authenticated():
            flash("Please log in as a student to access this page.", "warning")
            return redirect(url_for("auth.student_login", next=request.path))
        if session.get("role") != "student" or not session.get("student_id"):
            abort(403, description="This page is restricted to student accounts.")
        return view_func(*args, **kwargs)
    return decorated_function


def generate_csrf_token():
    """Generate or retrieve the active session CSRF token."""
    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_hex(32)
    return session["_csrf_token"]


def validate_csrf():
    """Validate CSRF token for state-modifying HTTP requests."""
    if request.method in ["POST", "PUT", "PATCH", "DELETE"]:
        token = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
        expected = session.get("_csrf_token")
        if not expected or not token or not secrets.compare_digest(token, expected):
            abort(403, description="CSRF token validation failed. Please refresh the page and try again.")
