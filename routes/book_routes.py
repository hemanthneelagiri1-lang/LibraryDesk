from flask import Blueprint, render_template, request, redirect, url_for, flash
from services.book_service import BookService
from services.recommendation_service import RecommendationService
from services.activity_log_service import ActivityLogService
from utils.security import staff_required
from utils.uploads import save_uploaded_image, remove_uploaded_image

book_bp = Blueprint("books", __name__, url_prefix="/books")
DEPARTMENTS = ["CSE", "AI/DS", "ECE", "EEE", "MECH", "CIVIL", "CHEM", "IT"]

@book_bp.route("")
@staff_required
def index():
    page = max(1, request.args.get("page", 1, type=int))
    limit = 15
    offset = (page - 1) * limit
    search = request.args.get("search", "").strip()
    category = request.args.get("category", "").strip()
    department = request.args.get("department", "").strip()
    availability = request.args.get("availability", "").strip()
    status_filter = request.args.get("status", "")
    sort = request.args.get("sort", "title_asc").strip()

    is_active = None
    if status_filter == "active":
        is_active = True
    elif status_filter == "inactive":
        is_active = False

    books, total = BookService.get_books(
        search_query=search,
        category=category,
        department=department,
        availability=availability,
        is_active=is_active,
        sort=sort,
        limit=limit,
        offset=offset
    )
    categories = BookService.get_all_categories()
    department_counts = BookService.get_department_counts(is_active=True)
    total_pages = (total + limit - 1) // limit if total > 0 else 1

    return render_template(
        "books/index.html",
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
        availability=availability,
        status_filter=status_filter,
        sort=sort,
    )

@book_bp.route("/add", methods=["GET", "POST"])
@staff_required
def add():
    categories = BookService.get_all_categories()
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        author = request.form.get("author", "").strip()
        publisher = request.form.get("publisher", "").strip()
        category = request.form.get("category", "").strip()
        department = request.form.get("department", "").strip()
        publication_year = request.form.get("publication_year", "").strip()
        total_copies = request.form.get("total_copies", "").strip()
        shelf_location = request.form.get("shelf_location", "").strip()
        isbn = request.form.get("isbn", "").strip()
        description = request.form.get("description", "").strip()

        cover_rel = None
        cover_file = request.files.get("cover_image")
        if cover_file and cover_file.filename:
            ok_img, img_res = save_uploaded_image(cover_file, "covers", "book")
            if not ok_img:
                flash(img_res, "danger")
                return render_template("books/add.html", categories=categories, departments=DEPARTMENTS)
            cover_rel = img_res

        success, result = BookService.create_book(
            title=title,
            author=author,
            publisher=publisher,
            category=category,
            publication_year=publication_year,
            total_copies=total_copies,
            shelf_location=shelf_location,
            isbn=isbn,
            description=description,
            department=department,
            cover_image=cover_rel,
        )

        if success:
            ActivityLogService.log_action("BOOK_CREATE", f"Added book '{title}'", "book", result)
            flash(f"Book '{title}' added to catalogue successfully!", "success")
            return redirect(url_for("books.view", book_id=result))
        else:
            if cover_rel:
                remove_uploaded_image(cover_rel)
            flash(result, "danger")

    return render_template("books/add.html", categories=categories, departments=DEPARTMENTS)

@book_bp.route("/<int:book_id>")
@staff_required
def view(book_id):
    detail = BookService.get_book_detail(book_id)
    if not detail:
        flash("Book record not found.", "warning")
        return redirect(url_for("books.index"))

    related_books = RecommendationService.get_related_books(book_id, limit=4)
    return render_template("books/view.html", detail=detail, related_books=related_books)

@book_bp.route("/<int:book_id>/edit", methods=["GET", "POST"])
@staff_required
def edit(book_id):
    book = BookService.get_book_by_id(book_id)
    if not book:
        flash("Book record not found.", "warning")
        return redirect(url_for("books.index"))

    categories = BookService.get_all_categories()

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        author = request.form.get("author", "").strip()
        publisher = request.form.get("publisher", "").strip()
        category = request.form.get("category", "").strip()
        department = request.form.get("department", "").strip()
        publication_year = request.form.get("publication_year", "").strip()
        total_copies = request.form.get("total_copies", "").strip()
        shelf_location = request.form.get("shelf_location", "").strip()
        isbn = request.form.get("isbn", "").strip()
        description = request.form.get("description", "").strip()
        is_active = 1 if request.form.get("is_active") == "1" else 0

        cover_rel = None
        cover_file = request.files.get("cover_image")
        if cover_file and cover_file.filename:
            ok_img, img_res = save_uploaded_image(cover_file, "covers", f"book_{book_id}")
            if not ok_img:
                flash(img_res, "danger")
                return render_template("books/edit.html", book=book, categories=categories, departments=DEPARTMENTS)
            cover_rel = img_res

        old_cover = book.cover_image
        success, msg = BookService.update_book(
            book_id=book_id,
            title=title,
            author=author,
            publisher=publisher,
            category=category,
            publication_year=publication_year,
            total_copies=total_copies,
            shelf_location=shelf_location,
            isbn=isbn,
            description=description,
            is_active=is_active,
            department=department,
            cover_image=cover_rel,
        )

        if success:
            if cover_rel and old_cover and old_cover != cover_rel:
                remove_uploaded_image(old_cover)
            ActivityLogService.log_action("BOOK_UPDATE", f"Updated book #{book_id} '{title}'", "book", book_id)
            flash("Book information updated successfully.", "success")
            return redirect(url_for("books.view", book_id=book_id))
        else:
            if cover_rel:
                remove_uploaded_image(cover_rel)
            flash(msg, "danger")

    return render_template("books/edit.html", book=book, categories=categories, departments=DEPARTMENTS)

@book_bp.route("/<int:book_id>/toggle-status", methods=["POST"])
@staff_required
def toggle_status(book_id):
    success, msg = BookService.toggle_active_status(book_id)
    if success:
        ActivityLogService.log_action("BOOK_TOGGLE", f"Book #{book_id}: {msg}", "book", book_id)
        flash(msg, "success")
    else:
        flash(msg, "danger")
    return redirect(url_for("books.view", book_id=book_id))

@book_bp.route("/<int:book_id>/delete", methods=["POST"])
@staff_required
def delete(book_id):
    success, msg = BookService.delete_book(book_id)
    if success:
        ActivityLogService.log_action("BOOK_DELETE", f"Deleted book #{book_id}", "book", book_id)
        flash(msg, "success")
        return redirect(url_for("books.index"))
    else:
        flash(msg, "danger")
        return redirect(url_for("books.view", book_id=book_id))
