from datetime import date, datetime, timedelta
from decimal import Decimal
import uuid
from config import Config
from database.connection import get_db_cursor

class FineService:
    """Handles fine calculations, balance tracking, and receipt generation."""

    @staticmethod
    def calculate_due_date(issue_date=None, borrowing_days=None):
        """
        Calculate the due date from issue date.
        Default borrowing period: 14 days.
        """
        if issue_date is None:
            issue_date = date.today()
        elif isinstance(issue_date, datetime):
            issue_date = issue_date.date()
        elif isinstance(issue_date, str):
            issue_date = datetime.strptime(issue_date, "%Y-%m-%d").date()

        days = borrowing_days if borrowing_days is not None else Config.DEFAULT_LOAN_DAYS
        return issue_date + timedelta(days=days)

    @staticmethod
    def calculate_overdue_days(effective_date, due_date):
        """
        Calculate number of overdue days.
        Overdue days = max(0, effective_date - due_date).
        """
        if effective_date is None:
            effective_date = date.today()
        elif isinstance(effective_date, datetime):
            effective_date = effective_date.date()
        elif isinstance(effective_date, str):
            effective_date = datetime.strptime(effective_date, "%Y-%m-%d").date()

        if isinstance(due_date, datetime):
            due_date = due_date.date()
        elif isinstance(due_date, str):
            due_date = datetime.strptime(due_date, "%Y-%m-%d").date()

        delta = (effective_date - due_date).days
        return max(0, delta)

    @staticmethod
    def calculate_fine(effective_date, due_date, fine_rate=None):
        """
        Rule 5: Calculate fine based on overdue days and fine rate.
        Formula: overdue_days * fine_rate.
        Uses Decimal for high precision financial calculations.
        """
        rate = fine_rate if fine_rate is not None else Config.FINE_RATE_PER_DAY
        if not isinstance(rate, Decimal):
            rate = Decimal(str(rate))

        overdue_days = FineService.calculate_overdue_days(effective_date, due_date)
        fine_amount = (Decimal(overdue_days) * rate).quantize(Decimal("0.01"))
        return fine_amount

    @staticmethod
    def get_loan_fine_details(loan_id, config_class=None):
        """
        Retrieve assessed fine, payments total, and outstanding balance for a loan.
        """
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute("""
                SELECT l.id, l.student_id, l.book_id, l.issue_date, l.due_date,
                       l.return_date, l.fine_amount, l.status,
                       s.student_code, s.full_name AS student_name, s.department AS student_dept,
                       b.title AS book_title, b.author AS book_author
                FROM loans l
                JOIN students s ON l.student_id = s.id
                JOIN books b ON l.book_id = b.id
                WHERE l.id = %s
            """, (loan_id,))
            loan = cursor.fetchone()
            if not loan:
                return None

            # Calculate total paid
            cursor.execute("""
                SELECT COALESCE(SUM(amount), 0.00) AS total_paid
                FROM fine_payments
                WHERE loan_id = %s
            """, (loan_id,))
            paid_row = cursor.fetchone()
            total_paid = Decimal(str(paid_row["total_paid"])) if paid_row else Decimal("0.00")

            # Assessed or live fine
            if loan["status"] == "RETURNED":
                assessed_fine = Decimal(str(loan["fine_amount"]))
                overdue_days = FineService.calculate_overdue_days(loan["return_date"], loan["due_date"])
            else:
                overdue_days = FineService.calculate_overdue_days(date.today(), loan["due_date"])
                assessed_fine = FineService.calculate_fine(date.today(), loan["due_date"])

            outstanding_balance = max(Decimal("0.00"), assessed_fine - total_paid)

            loan["total_paid"] = total_paid
            loan["assessed_fine"] = assessed_fine
            loan["overdue_days"] = overdue_days
            loan["outstanding_balance"] = outstanding_balance
            return loan

    @staticmethod
    def generate_receipt_number(loan_id):
        """Generate a professional and unique payment receipt number."""
        date_str = datetime.now().strftime("%Y%m%d")
        unique_suffix = uuid.uuid4().hex[:6].upper()
        return f"REC-{date_str}-{loan_id}-{unique_suffix}"

    @staticmethod
    def record_payment(loan_id, amount, payment_method, received_by_id, notes="", config_class=None):
        """
        Rule 7: Record a fine payment with full transaction locking.
        Validates:
        - Loan exists
        - Amount is strictly positive Decimal
        - Amount does not exceed current outstanding balance
        """
        try:
            amt = Decimal(str(amount)).quantize(Decimal("0.01"))
        except Exception:
            return False, "Invalid payment amount format."

        if amt <= Decimal("0.00"):
            return False, "Payment amount must be greater than zero."

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, conn):
            # Lock the loan record
            cursor.execute("SELECT id, fine_amount, status, due_date, return_date FROM loans WHERE id = %s FOR UPDATE", (loan_id,))
            loan = cursor.fetchone()
            if not loan:
                conn.rollback()
                return False, "Loan transaction record not found."

            if loan["status"] == "ACTIVE":
                # For an active unreturned loan, assessed fine is live estimated
                assessed_fine = FineService.calculate_fine(date.today(), loan["due_date"])
            else:
                assessed_fine = Decimal(str(loan["fine_amount"]))

            if assessed_fine <= Decimal("0.00"):
                conn.rollback()
                return False, "No fine is assessed for this loan."

            # Calculate total paid so far
            cursor.execute("SELECT COALESCE(SUM(amount), 0.00) AS total_paid FROM fine_payments WHERE loan_id = %s FOR UPDATE", (loan_id,))
            paid_row = cursor.fetchone()
            total_paid = Decimal(str(paid_row["total_paid"])) if paid_row else Decimal("0.00")

            outstanding = assessed_fine - total_paid
            if amt > outstanding:
                conn.rollback()
                return False, f"Payment amount ₹{amt} exceeds outstanding balance ₹{outstanding}."

            receipt_number = FineService.generate_receipt_number(loan_id)
            cursor.execute("""
                INSERT INTO fine_payments (loan_id, amount, payment_method, receipt_number, received_by, notes)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (loan_id, amt, payment_method, receipt_number, received_by_id, notes))
            payment_id = cursor.lastrowid
            conn.commit()

            try:
                from services.email_service import EmailService
                EmailService.notify_student_event(
                    student_id=loan["student_id"],
                    category="FINE",
                    title="Fine Payment Recorded",
                    message=f"Payment of ₹{amt:.2f} received ({payment_method}). Receipt #{receipt_number}. Remaining balance: ₹{(outstanding - amt):.2f}.",
                    link_url="/student/dashboard",
                    dedup_key=f"fine_pay_{payment_id}",
                    config_class=config_class,
                )
            except Exception:
                pass

            return True, {
                "payment_id": payment_id,
                "receipt_number": receipt_number,
                "amount": amt,
                "outstanding_balance": outstanding - amt
            }

    @staticmethod
    def get_payment_by_receipt(receipt_number, config_class=None):
        """Retrieve full payment details for printable receipt."""
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute("""
                SELECT p.id, p.loan_id, p.amount, p.payment_date, p.payment_method,
                       p.receipt_number, p.notes,
                       u.full_name AS received_by_name,
                       s.student_code, s.full_name AS student_name, s.department AS student_dept,
                       b.title AS book_title, b.author AS book_author,
                       l.issue_date, l.due_date, l.return_date, l.fine_amount AS assessed_fine
                FROM fine_payments p
                LEFT JOIN users u ON p.received_by = u.id
                JOIN loans l ON p.loan_id = l.id
                JOIN students s ON l.student_id = s.id
                JOIN books b ON l.book_id = b.id
                WHERE p.receipt_number = %s
            """, (receipt_number,))
            return cursor.fetchone()

    @staticmethod
    def get_all_payments(limit=50, offset=0, student_search=None, config_class=None):
        """Retrieve paginated fine payments."""
        query = """
            SELECT p.id, p.loan_id, p.amount, p.payment_date, p.payment_method,
                   p.receipt_number, p.notes,
                   u.full_name AS received_by_name,
                   s.student_code, s.full_name AS student_name,
                   b.title AS book_title
            FROM fine_payments p
            LEFT JOIN users u ON p.received_by = u.id
            JOIN loans l ON p.loan_id = l.id
            JOIN students s ON l.student_id = s.id
            JOIN books b ON l.book_id = b.id
        """
        params = []
        if student_search:
            query += " WHERE (s.student_code LIKE %s OR s.full_name LIKE %s) "
            pattern = f"%{student_search}%"
            params.extend([pattern, pattern])

        query += " ORDER BY p.payment_date DESC LIMIT %s OFFSET %s"
        params.extend([limit, offset])

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(query, params)
            return cursor.fetchall()

    @staticmethod
    def get_payments_paginated(limit=20, offset=0, student_search=None, config_class=None):
        """Retrieve paginated fine payments along with total count."""
        base_from = """
            FROM fine_payments p
            LEFT JOIN users u ON p.received_by = u.id
            JOIN loans l ON p.loan_id = l.id
            JOIN students s ON l.student_id = s.id
            JOIN books b ON l.book_id = b.id
            WHERE 1=1
        """
        params = []
        if student_search and student_search.strip():
            base_from += " AND (s.student_code LIKE %s OR s.full_name LIKE %s OR p.receipt_number LIKE %s) "
            pat = f"%{student_search.strip()}%"
            params.extend([pat, pat, pat])

        count_q = f"SELECT COUNT(*) AS total {base_from}"
        data_q = f"""
            SELECT p.id, p.loan_id, p.amount, p.payment_date, p.payment_method,
                   p.receipt_number, p.notes,
                   u.full_name AS received_by_name,
                   s.student_code, s.full_name AS student_name,
                   b.title AS book_title
            {base_from}
            ORDER BY p.payment_date DESC
            LIMIT %s OFFSET %s
        """
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(count_q, tuple(params))
            total = cursor.fetchone()["total"]
            cursor.execute(data_q, tuple(params + [limit, offset]))
            return cursor.fetchall(), total
