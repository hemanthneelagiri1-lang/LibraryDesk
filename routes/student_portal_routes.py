from flask import Blueprint, render_template, session, redirect, url_for, flash, request
from services.student_service import StudentService
from services.auth_service import AuthService
from services.book_service import BookService
from services.reservation_service import ReservationService
from services.notification_service import NotificationService
from services.recommendation_service import RecommendationService
from utils.security import student_required
from utils.uploads import save_uploaded_image, remove_uploaded_image

student_portal_bp = Blueprint("student_portal", __name__, url_prefix="/student")

DEPARTMENTS = ["CSE", "AI/DS", "ECE", "EEE", "MECH", "CIVIL", "CHEM", "IT"]


@student_portal_bp.route("/dashboard")
@student_required
def dashboard():
    student_id = session.get("student_id")
    profile = StudentService.get_student_profile(student_id)
    if not profile:
        session.clear()
        flash("Student account not found.", "warning")
        return redirect(url_for("auth.student_login"))
    recommendations = RecommendationService.get_recommendations_for_student(student_id, limit=4)
    return render_template("student_portal/dashboard.html", profile=profile, recommendations=recommendations)


@student_portal_bp.route("/recommendations")
@student_required
def recommendations():
    student_id = session.get("student_id")
    recs = RecommendationService.get_recommendations_for_student(student_id, limit=8)
    return render_template("student_portal/recommendations.html", recs=recs)


@student_portal_bp.route("/profile", methods=["GET", "POST"])
@student_required
def profile():
    student_id = session.get("student_id")
    student = StudentService.get_student_by_id(student_id)
    if not student:
        session.clear()
        flash("Student account not found.", "warning")
        return redirect(url_for("auth.student_login"))

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip()
        phone = request.form.get("phone", "").strip()
        department = request.form.get("department", "").strip()
        year_of_study = request.form.get("year_of_study", "").strip()
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")

        uploaded_rel_path = None
        photo_file = request.files.get("profile_image")
        if photo_file and photo_file.filename:
            ok_img, img_res = save_uploaded_image(photo_file, "profiles", f"stu_{student_id}")
            if not ok_img:
                flash(img_res, "danger")
                return render_template("student_portal/profile.html", student=student, departments=DEPARTMENTS)
            uploaded_rel_path = img_res

        if new_password or confirm_password:
            if new_password != confirm_password:
                if uploaded_rel_path:
                    remove_uploaded_image(uploaded_rel_path)
                flash("New passwords do not match.", "danger")
                return render_template("student_portal/profile.html", student=student, departments=DEPARTMENTS)
            if len(new_password) < 6:
                if uploaded_rel_path:
                    remove_uploaded_image(uploaded_rel_path)
                flash("New password must be at least 6 characters long.", "danger")
                return render_template("student_portal/profile.html", student=student, departments=DEPARTMENTS)

        old_image = student.profile_image
        ok, msg = StudentService.update_own_profile(
            student_id=student_id,
            full_name=full_name,
            email=email,
            phone=phone,
            department=department,
            year_of_study=year_of_study,
            profile_image=uploaded_rel_path,
        )
        if not ok:
            if uploaded_rel_path:
                remove_uploaded_image(uploaded_rel_path)
            flash(msg, "danger")
            return render_template("student_portal/profile.html", student=student, departments=DEPARTMENTS)

        if uploaded_rel_path and old_image and old_image != uploaded_rel_path:
            remove_uploaded_image(old_image)

        if new_password:
            AuthService.set_student_password(student_id, new_password)

        updated_student = StudentService.get_student_by_id(student_id)
        session["full_name"] = updated_student.full_name
        session["profile_image"] = updated_student.profile_image

        flash("Your profile has been updated successfully.", "success")
        return redirect(url_for("student_portal.profile"))

    return render_template("student_portal/profile.html", student=student, departments=DEPARTMENTS)


@student_portal_bp.route("/catalogue")
@student_required
def catalogue():
    page = max(1, request.args.get("page", 1, type=int))
    limit = 15
    offset = (page - 1) * limit
    search = request.args.get("search", "").strip()
    category = request.args.get("category", "").strip()
    department = request.args.get("department", "").strip()
    sort = request.args.get("sort", "title_asc").strip()

    books, total = BookService.get_books(
        search_query=search,
        category=category,
        department=department,
        is_active=True,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    categories = BookService.get_all_categories()
    department_counts = BookService.get_department_counts(is_active=True)
    total_pages = (total + limit - 1) // limit if total > 0 else 1

    return render_template(
        "student_portal/catalogue.html",
        books=books,
        total=total,
        page=page,
        total_pages=total_pages,
        categories=categories,
        departments=DEPARTMENTS,
        department_counts=department_counts,
        search=search,
        category=category,
        department=department,
        sort=sort,
    )


@student_portal_bp.route("/reservations")
@student_required
def reservations():
    student_id = session.get("student_id")
    items = ReservationService.get_student_reservations(student_id)
    return render_template("student_portal/reservations.html", reservations=items)


@student_portal_bp.route("/reservations/create/<int:book_id>", methods=["POST"])
@student_required
def create_reservation(book_id):
    student_id = session.get("student_id")
    ok, result = ReservationService.reserve_book(student_id=student_id, book_id=book_id)
    if ok:
        if result["status"] == "READY_FOR_PICKUP":
            flash(
                f"Book '{result['book_title']}' is reserved and READY FOR PICKUP within 48 hours!",
                "success",
            )
        else:
            flash(
                f"All copies are currently out. You joined the FIFO queue for '{result['book_title']}' at position #{result['queue_position']}.",
                "info",
            )
        return redirect(url_for("student_portal.reservations"))
    else:
        flash(result, "danger")
        return redirect(request.referrer or url_for("student_portal.catalogue"))


@student_portal_bp.route("/reservations/cancel/<int:reservation_id>", methods=["POST"])
@student_required
def cancel_reservation(reservation_id):
    student_id = session.get("student_id")
    ok, msg = ReservationService.cancel_reservation(
        reservation_id=reservation_id,
        actor_student_id=student_id,
        is_staff=False,
    )
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("student_portal.reservations"))


@student_portal_bp.route("/notifications")
@student_required
def notifications():
    student_id = session.get("student_id")
    page = max(1, request.args.get("page", 1, type=int))
    filter_mode = request.args.get("filter", "all").strip().lower()
    unread_only = filter_mode == "unread"
    limit = 15
    offset = (page - 1) * limit

    items, total = NotificationService.get_student_notifications(
        student_id=student_id,
        unread_only=unread_only,
        limit=limit,
        offset=offset,
    )
    unread_count = NotificationService.get_unread_count(student_id)
    total_pages = (total + limit - 1) // limit if total > 0 else 1

    return render_template(
        "student_portal/notifications.html",
        notifications=items,
        total=total,
        unread_count=unread_count,
        filter_mode=filter_mode,
        page=page,
        total_pages=total_pages,
    )


@student_portal_bp.route("/notifications/<int:notif_id>/read", methods=["POST"])
@student_required
def mark_notification_read(notif_id):
    student_id = session.get("student_id")
    NotificationService.mark_as_read(notif_id, student_id)
    return redirect(request.referrer or url_for("student_portal.notifications"))


@student_portal_bp.route("/notifications/read-all", methods=["POST"])
@student_required
def mark_all_notifications_read():
    student_id = session.get("student_id")
    count = NotificationService.mark_all_as_read(student_id)
    flash(f"Marked {count} notification(s) as read.", "success")
    return redirect(request.referrer or url_for("student_portal.notifications"))

