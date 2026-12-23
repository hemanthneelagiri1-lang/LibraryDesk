import csv
import io
from datetime import date
from decimal import Decimal
from flask import Blueprint, render_template, request, Response, flash, redirect, url_for
from database.connection import get_db_cursor
from services.fine_service import FineService
from utils.security import staff_required

report_bp = Blueprint("reports", __name__, url_prefix="/reports")

def sanitize_csv_cell(val):
    """
    Prevent CSV / formula injection attacks in exported spreadsheets.
    Characters like =, +, -, @, tab, or carriage return at start of cell are prefixed with a quote.
    """
    if val is None:
        return ""
    s = str(val)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s

@report_bp.route("")
@staff_required
def index():
    """Report hub displaying cards for all available institutional reports."""
    return render_template("reports/index.html")

@report_bp.route("/view/<string:report_type>")
@staff_required
def view_report(report_type):
    data, columns, title, summary_stats = get_report_dataset(report_type, request.args)
    if data is None:
        flash("Invalid report type specified.", "warning")
        return redirect(url_for("reports.index"))

    return render_template(
        "reports/report_view.html",
        report_type=report_type,
        title=title,
        columns=columns,
        data=data,
        summary_stats=summary_stats,
        filters=request.args,
        generated_at=date.today()
    )

@report_bp.route("/export/<string:report_type>")
@staff_required
def export_csv(report_type):
    data, columns, title, _ = get_report_dataset(report_type, request.args)
    if data is None:
        flash("Invalid report export requested.", "warning")
        return redirect(url_for("reports.index"))

    output = io.StringIO()
    writer = csv.writer(output, quoting=csv.QUOTE_MINIMAL)

    # Header
    writer.writerow([col["label"] for col in columns])

    # Rows
    for row in data:
        row_vals = []
        for col in columns:
            raw_val = row.get(col["key"], "")
            row_vals.append(sanitize_csv_cell(raw_val))
        writer.writerow(row_vals)

    csv_data = output.getvalue()
    filename = f"librarydesk_{report_type}_{date.today().strftime('%Y%m%d')}.csv"

    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment;filename={filename}"}
    )

def get_report_dataset(report_type, args):
    """Fetch structured data and column headers for the requested report."""
    with get_db_cursor(commit=False, dictionary=True) as (cursor, _):
        if report_type == "students":
            title = "All Registered Students Report"
            columns = [
                {"key": "student_code", "label": "Student Code"},
                {"key": "full_name", "label": "Full Name"},
                {"key": "email", "label": "Email Address"},
                {"key": "phone", "label": "Phone"},
                {"key": "department", "label": "Department"},
                {"key": "year_of_study", "label": "Year"},
                {"key": "status_label", "label": "Status"},
                {"key": "created_date", "label": "Registered On"}
            ]
            cursor.execute("""
                SELECT student_code, full_name, email, phone, department, year_of_study,
                       CASE WHEN is_active = 1 THEN 'Active' ELSE 'Inactive' END AS status_label,
                       DATE(created_at) AS created_date
                FROM students
                ORDER BY department ASC, student_code ASC
            """)
            data = cursor.fetchall()
            summary = {"Total Students": len(data)}
            return data, columns, title, summary

        elif report_type == "books":
            title = "Complete Book Catalogue Report"
            columns = [
                {"key": "isbn", "label": "ISBN"},
                {"key": "title", "label": "Title"},
                {"key": "author", "label": "Author"},
                {"key": "category", "label": "Category"},
                {"key": "publisher", "label": "Publisher"},
                {"key": "publication_year", "label": "Year"},
                {"key": "total_copies", "label": "Total Copies"},
                {"key": "available_copies", "label": "Available Copies"},
                {"key": "shelf_location", "label": "Shelf Location"}
            ]
            cursor.execute("SELECT * FROM books ORDER BY title ASC")
            data = cursor.fetchall()
            total_copies = sum(r["total_copies"] for r in data)
            avail_copies = sum(r["available_copies"] for r in data)
            summary = {"Total Titles": len(data), "Total Copies": total_copies, "Available Copies": avail_copies}
            return data, columns, title, summary

        elif report_type == "available_books":
            title = "Available Books in Circulation"
            columns = [
                {"key": "isbn", "label": "ISBN"},
                {"key": "title", "label": "Title"},
                {"key": "author", "label": "Author"},
                {"key": "category", "label": "Category"},
                {"key": "available_copies", "label": "Available Copies"},
                {"key": "total_copies", "label": "Total Copies"},
                {"key": "shelf_location", "label": "Shelf Location"}
            ]
            cursor.execute("SELECT * FROM books WHERE available_copies > 0 AND is_active = 1 ORDER BY title ASC")
            data = cursor.fetchall()
            avail_copies = sum(r["available_copies"] for r in data)
            summary = {"Available Titles": len(data), "Total Copies Available": avail_copies}
            return data, columns, title, summary

        elif report_type == "issued_books":
            title = "Currently Issued (Active) Books Report"
            columns = [
                {"key": "student_code", "label": "Student Code"},
                {"key": "student_name", "label": "Student Name"},
                {"key": "book_title", "label": "Book Title"},
                {"key": "author", "label": "Author"},
                {"key": "issue_date", "label": "Issue Date"},
                {"key": "due_date", "label": "Due Date"},
                {"key": "status_text", "label": "Status"},
                {"key": "estimated_fine", "label": "Current Estimated Fine (₹)"}
            ]
            cursor.execute("""
                SELECT l.id, l.issue_date, l.due_date,
                       s.student_code, s.full_name AS student_name,
                       b.title AS book_title, b.author
                FROM loans l
                JOIN students s ON l.student_id = s.id
                JOIN books b ON l.book_id = b.id
                WHERE l.status = 'ACTIVE'
                ORDER BY l.due_date ASC
            """)
            raw_data = cursor.fetchall()
            data = []
            total_est_fine = Decimal("0.00")
            for r in raw_data:
                overdue = FineService.calculate_overdue_days(None, r["due_date"])
                est_fine = FineService.calculate_fine(None, r["due_date"])
                total_est_fine += est_fine
                r["status_text"] = f"Overdue ({overdue} days)" if overdue > 0 else "Active (On Time)"
                r["estimated_fine"] = f"{est_fine:.2f}"
                data.append(r)
            summary = {"Total Active Issues": len(data), "Current Accrued Fines": f"₹{total_est_fine:.2f}"}
            return data, columns, title, summary

        elif report_type == "overdue_books":
            title = "Overdue Books & Defaulters Report"
            columns = [
                {"key": "student_code", "label": "Student Code"},
                {"key": "student_name", "label": "Student Name"},
                {"key": "phone", "label": "Phone"},
                {"key": "book_title", "label": "Book Title"},
                {"key": "issue_date", "label": "Issue Date"},
                {"key": "due_date", "label": "Due Date"},
                {"key": "overdue_days", "label": "Days Overdue"},
                {"key": "estimated_fine", "label": "Accrued Fine (₹)"}
            ]
            cursor.execute("""
                SELECT l.id, l.issue_date, l.due_date,
                       s.student_code, s.full_name AS student_name, s.phone,
                       b.title AS book_title
                FROM loans l
                JOIN students s ON l.student_id = s.id
                JOIN books b ON l.book_id = b.id
                WHERE l.status = 'ACTIVE' AND l.due_date < CURRENT_DATE()
                ORDER BY l.due_date ASC
            """)
            raw_data = cursor.fetchall()
            data = []
            total_est = Decimal("0.00")
            for r in raw_data:
                overdue = FineService.calculate_overdue_days(None, r["due_date"])
                est = FineService.calculate_fine(None, r["due_date"])
                total_est += est
                r["overdue_days"] = overdue
                r["estimated_fine"] = f"{est:.2f}"
                data.append(r)
            summary = {"Total Overdue Loans": len(data), "Total Estimated Fines": f"₹{total_est:.2f}"}
            return data, columns, title, summary

        elif report_type == "returned_books":
            title = "Completed Book Returns Report"
            columns = [
                {"key": "student_code", "label": "Student Code"},
                {"key": "student_name", "label": "Student Name"},
                {"key": "book_title", "label": "Book Title"},
                {"key": "issue_date", "label": "Issue Date"},
                {"key": "due_date", "label": "Due Date"},
                {"key": "return_date", "label": "Returned On"},
                {"key": "fine_amount", "label": "Assessed Fine (₹)"}
            ]
            cursor.execute("""
                SELECT l.id, l.issue_date, l.due_date, l.return_date, l.fine_amount,
                       s.student_code, s.full_name AS student_name,
                       b.title AS book_title
                FROM loans l
                JOIN students s ON l.student_id = s.id
                JOIN books b ON l.book_id = b.id
                WHERE l.status = 'RETURNED'
                ORDER BY l.return_date DESC
            """)
            data = cursor.fetchall()
            total_assessed = sum((Decimal(str(r["fine_amount"])) for r in data), Decimal("0.00"))
            summary = {"Total Completed Returns": len(data), "Total Fines Assessed": f"₹{total_assessed:.2f}"}
            return data, columns, title, summary

        elif report_type == "fine_collections":
            title = "Fine Collections and Payments Audit Report"
            columns = [
                {"key": "receipt_number", "label": "Receipt No"},
                {"key": "payment_date", "label": "Payment Date"},
                {"key": "student_code", "label": "Student Code"},
                {"key": "student_name", "label": "Student Name"},
                {"key": "book_title", "label": "Book Title"},
                {"key": "amount", "label": "Amount Paid (₹)"},
                {"key": "payment_method", "label": "Payment Method"},
                {"key": "received_by_name", "label": "Received By"}
            ]
            cursor.execute("""
                SELECT p.receipt_number, p.payment_date, p.amount, p.payment_method,
                       s.student_code, s.full_name AS student_name,
                       b.title AS book_title,
                       u.full_name AS received_by_name
                FROM fine_payments p
                JOIN loans l ON p.loan_id = l.id
                JOIN students s ON l.student_id = s.id
                JOIN books b ON l.book_id = b.id
                LEFT JOIN users u ON p.received_by = u.id
                ORDER BY p.payment_date DESC
            """)
            data = cursor.fetchall()
            total_col = sum((Decimal(str(r["amount"])) for r in data), Decimal("0.00"))
            summary = {"Total Transactions": len(data), "Total Collected": f"₹{total_col:.2f}"}
            return data, columns, title, summary

        elif report_type == "outstanding_fines":
            title = "Outstanding Fine Balances Report"
            columns = [
                {"key": "student_code", "label": "Student Code"},
                {"key": "student_name", "label": "Student Name"},
                {"key": "book_title", "label": "Book Title"},
                {"key": "status", "label": "Loan Status"},
                {"key": "assessed_fine", "label": "Assessed/Live Fine (₹)"},
                {"key": "total_paid", "label": "Paid (₹)"},
                {"key": "outstanding_balance", "label": "Balance Due (₹)"}
            ]
            cursor.execute("""
                SELECT l.id, l.status, l.due_date, l.return_date, l.fine_amount,
                       s.student_code, s.full_name AS student_name,
                       b.title AS book_title
                FROM loans l
                JOIN students s ON l.student_id = s.id
                JOIN books b ON l.book_id = b.id
                WHERE (l.status = 'RETURNED' AND l.fine_amount > 0)
                   OR (l.status = 'ACTIVE' AND l.due_date < CURRENT_DATE())
            """)
            raw_data = cursor.fetchall()
            data = []
            total_due = Decimal("0.00")
            for r in raw_data:
                if r["status"] == "RETURNED":
                    assessed = Decimal(str(r["fine_amount"]))
                else:
                    assessed = FineService.calculate_fine(None, r["due_date"])

                cursor.execute("SELECT COALESCE(SUM(amount), 0.00) AS paid FROM fine_payments WHERE loan_id = %s", (r["id"],))
                paid = Decimal(str(cursor.fetchone()["paid"]))
                bal = assessed - paid
                if bal > Decimal("0.00"):
                    r["assessed_fine"] = f"{assessed:.2f}"
                    r["total_paid"] = f"{paid:.2f}"
                    r["outstanding_balance"] = f"{bal:.2f}"
                    total_due += bal
                    data.append(r)
            summary = {"Defaulters / Pending Loans": len(data), "Total Outstanding Balance": f"₹{total_due:.2f}"}
            return data, columns, title, summary

        return None, None, None, None
