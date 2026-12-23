from datetime import date, datetime
from decimal import Decimal
from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from services.loan_service import LoanService
from services.fine_service import FineService
from services.student_service import StudentService
from services.book_service import BookService
from services.reservation_service import ReservationService
from services.activity_log_service import ActivityLogService
from utils.security import staff_required

loan_bp = Blueprint("loans", __name__)

@loan_bp.route("/loans/issue", methods=["GET", "POST"])
@staff_required
def issue_book():
    if request.method == "POST":
        student_id = request.form.get("student_id", type=int)
        book_id = request.form.get("book_id", type=int)
        copy_id = request.form.get("copy_id", type=int)
        issued_by_id = session.get("user_id")

        if not student_id or not book_id:
            flash("Please select both a valid student and a book to issue.", "danger")
            return redirect(url_for("loans.issue_book"))

        success, result = LoanService.issue_book(
            student_id=student_id,
            book_id=book_id,
            issued_by_id=issued_by_id,
            copy_id=copy_id,
        )

        if success:
            ActivityLogService.log_action(
                "BOOK_ISSUE",
                f"Issued '{result['book_title']}' to {result['student_name']}",
                "loan",
                result["loan_id"],
                {"student_id": student_id, "book_id": book_id, "copy_code": result.get("copy_code")},
            )
            due_fmt = result["due_date"].strftime("%d %b %Y")
            flash(
                f"Successfully issued '{result['book_title']}' to {result['student_name']}. Due date: {due_fmt}. Remaining capacity: {result['remaining_capacity']} book(s).",
                "success"
            )
            return redirect(url_for("loans.history", status="ACTIVE"))
        else:
            flash(result, "danger")
            return redirect(url_for("loans.issue_book", selected_student=student_id, selected_book=book_id))

    # GET request: load active students and books with available copies
    pre_student_id = request.args.get("selected_student", type=int)
    pre_book_id = request.args.get("selected_book", type=int)

    students, _ = StudentService.get_students(is_active=True, limit=500)
    books, _ = BookService.get_books(availability="available", is_active=True, limit=1000)

    # Calculate preview due date
    preview_due_date = FineService.calculate_due_date(date.today())

    return render_template(
        "loans/issue.html",
        students=students,
        books=books,
        pre_student_id=pre_student_id,
        pre_book_id=pre_book_id,
        issue_date=date.today(),
        preview_due_date=preview_due_date
    )

@loan_bp.route("/loans/return", methods=["GET", "POST"])
@staff_required
def return_workflow():
    if request.method == "POST":
        loan_id = request.form.get("loan_id", type=int)
        returned_by_id = session.get("user_id")

        if not loan_id:
            flash("Invalid loan selection.", "danger")
            return redirect(url_for("loans.return_workflow"))

        success, result = LoanService.return_book(
            loan_id=loan_id,
            returned_by_id=returned_by_id
        )

        if success:
            ActivityLogService.log_action(
                "BOOK_RETURN",
                f"Processed return of '{result['book_title']}' from {result['student_name']}",
                "loan",
                result["loan_id"],
                {"fine_amount": str(result["fine_amount"])},
            )
            fine_msg = f"Final assessed fine: ₹{result['fine_amount']}" if result['fine_amount'] > Decimal("0.00") else "No fine assessed (returned on time)."
            flash(
                f"Successfully processed return of '{result['book_title']}' from {result['student_name']}. {fine_msg}",
                "success"
            )
            if result['fine_amount'] > Decimal("0.00"):
                return redirect(url_for("loans.pay_fine", loan_id=result["loan_id"]))
            return redirect(url_for("loans.history", status="RETURNED"))
        else:
            flash(result, "danger")
            return redirect(url_for("loans.return_workflow"))

    # GET: Active loans with live calculated fines
    search = request.args.get("search", "").strip()
    active_loans, total = LoanService.get_loans(status="ACTIVE", search=search, limit=50)

    return render_template(
        "loans/return.html",
        active_loans=active_loans,
        total=total,
        search=search,
        today=date.today()
    )

@loan_bp.route("/loans/history")
@staff_required
def history():
    page = max(1, request.args.get("page", 1, type=int))
    limit = 20
    offset = (page - 1) * limit
    status = request.args.get("status", "")
    search = request.args.get("search", "").strip()
    start_date = request.args.get("start_date", "").strip() or None
    end_date = request.args.get("end_date", "").strip() or None

    loans, total = LoanService.get_loans(
        status=status if status in ["ACTIVE", "OVERDUE", "RETURNED"] else None,
        search=search,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
        offset=offset
    )
    total_pages = (total + limit - 1) // limit if total > 0 else 1

    return render_template(
        "loans/history.html",
        loans=loans,
        total=total,
        page=page,
        total_pages=total_pages,
        status=status,
        search=search,
        start_date=start_date,
        end_date=end_date
    )

@loan_bp.route("/fines")
@staff_required
def fines_overview():
    page = max(1, request.args.get("page", 1, type=int))
    limit = 20
    offset = (page - 1) * limit
    search = request.args.get("search", "").strip()

    payments, total = FineService.get_payments_paginated(limit=limit, offset=offset, student_search=search)
    total_pages = (total + limit - 1) // limit if total > 0 else 1
    fine_summary = LoanService.get_fine_summary()

    return render_template(
        "fines/index.html",
        payments=payments,
        fines_assessed=fine_summary["fines_assessed"],
        fines_collected=fine_summary["fines_collected"],
        outstanding_balance=fine_summary["outstanding_balance"],
        search=search,
        page=page,
        total=total,
        total_pages=total_pages,
    )

@loan_bp.route("/fines/pay/<int:loan_id>", methods=["GET", "POST"])
@staff_required
def pay_fine(loan_id):
    loan = FineService.get_loan_fine_details(loan_id)
    if not loan:
        flash("Loan record not found.", "warning")
        return redirect(url_for("loans.fines_overview"))

    if request.method == "POST":
        amount = request.form.get("amount", "").strip()
        payment_method = request.form.get("payment_method", "Cash").strip()
        notes = request.form.get("notes", "").strip()
        received_by_id = session.get("user_id")

        success, result = FineService.record_payment(
            loan_id=loan_id,
            amount=amount,
            payment_method=payment_method,
            received_by_id=received_by_id,
            notes=notes
        )

        if success:
            ActivityLogService.log_action(
                "FINE_PAYMENT",
                f"Recorded fine payment ₹{result['amount']} ({result['receipt_number']})",
                "fine_payment",
                result["payment_id"],
                {"loan_id": loan_id, "method": payment_method},
            )
            flash(f"Payment of ₹{result['amount']} recorded successfully! Receipt: {result['receipt_number']}", "success")
            return redirect(url_for("loans.receipt", receipt_number=result["receipt_number"]))
        else:
            flash(result, "danger")

    return render_template("fines/pay.html", loan=loan)

@loan_bp.route("/fines/receipt/<string:receipt_number>")
@staff_required
def receipt(receipt_number):
    payment = FineService.get_payment_by_receipt(receipt_number)
    if not payment:
        flash("Payment receipt not found.", "warning")
        return redirect(url_for("loans.fines_overview"))

    return render_template("fines/receipt.html", payment=payment)


@loan_bp.route("/loans/reservations")
@staff_required
def reservations():
    page = max(1, request.args.get("page", 1, type=int))
    limit = 25
    offset = (page - 1) * limit
    status = request.args.get("status", "").strip()
    search = request.args.get("search", "").strip()

    items, total = ReservationService.get_all_reservations(
        status=status or None,
        search=search,
        limit=limit,
        offset=offset,
    )
    total_pages = (total + limit - 1) // limit if total > 0 else 1

    return render_template(
        "loans/reservations.html",
        reservations=items,
        total=total,
        page=page,
        total_pages=total_pages,
        status=status,
        search=search,
    )


@loan_bp.route("/loans/reservations/expire", methods=["POST"])
@staff_required
def sweep_expired_reservations():
    count = ReservationService.expire_overdue_reservations()
    ActivityLogService.log_action("RESERVATION_EXPIRE", f"Swept {count} expired reservation(s)", "reservation")
    flash(f"Expiry sweep completed. {count} overdue reservation(s) expired and reallocated.", "info")
    return redirect(url_for("loans.reservations"))


@loan_bp.route("/loans/reservations/<int:reservation_id>/cancel", methods=["POST"])
@staff_required
def cancel_reservation_staff(reservation_id):
    ok, msg = ReservationService.cancel_reservation(reservation_id=reservation_id, is_staff=True)
    if ok:
        ActivityLogService.log_action("RESERVATION_CANCEL", f"Staff cancelled reservation #{reservation_id}", "reservation", reservation_id)
    flash(msg, "success" if ok else "danger")
    return redirect(url_for("loans.reservations"))

