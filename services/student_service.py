import re
from decimal import Decimal
from config import Config
from database.connection import get_db_cursor
from models.student_model import Student
from models.loan_model import FinePayment
from services.fine_service import FineService

class StudentService:
    """Manages student records and borrowing profile data."""

    EMAIL_REGEX = re.compile(r"^[\w\.-]+@[\w\.-]+\.\w+$")
    PHONE_REGEX = re.compile(r"^\+?[0-9\s\-]{7,15}$")

    @staticmethod
    def validate_student_data(student_code, full_name, email, phone, department, year_of_study):
        """Validates all student inputs server-side."""
        if not student_code or not student_code.strip():
            return False, "Student Code / Roll Number is required."
        if not full_name or not full_name.strip():
            return False, "Full Name is required."
        if not email or not StudentService.EMAIL_REGEX.match(email.strip()):
            return False, "A valid email address is required."
        if not phone or not StudentService.PHONE_REGEX.match(phone.strip()):
            return False, "A valid phone number (7-15 digits) is required."
        if not department or not department.strip():
            return False, "Department is required."
        try:
            year = int(year_of_study)
            if year < 1 or year > 6:
                return False, "Year of study must be between 1 and 6."
        except (ValueError, TypeError):
            return False, "Year of study must be a valid integer."

        return True, ""

    @staticmethod
    def get_students(search_query=None, department=None, is_active=None, limit=15, offset=0, config_class=None):
        """Retrieve paginated and filtered students with single-pass active loan counts (no N+1 queries)."""
        where_clause = "WHERE 1=1"
        params = []

        if search_query and search_query.strip():
            where_clause += " AND (s.student_code LIKE %s OR s.full_name LIKE %s OR s.email LIKE %s)"
            pattern = f"%{search_query.strip()}%"
            params.extend([pattern, pattern, pattern])

        if department and department.strip():
            where_clause += " AND s.department = %s"
            params.append(department.strip())

        if is_active is not None:
            where_clause += " AND s.is_active = %s"
            params.append(1 if is_active else 0)

        count_query = f"SELECT COUNT(*) AS total FROM students s {where_clause}"
        query = f"""
            SELECT s.*, COALESCE(al.active_count, 0) AS active_loans
            FROM students s
            LEFT JOIN (
                SELECT student_id, COUNT(*) AS active_count
                FROM loans
                WHERE status = 'ACTIVE'
                GROUP BY student_id
            ) al ON al.student_id = s.id
            {where_clause}
            ORDER BY s.created_at DESC
            LIMIT %s OFFSET %s
        """

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(count_query, tuple(params))
            total = cursor.fetchone()["total"]

            cursor.execute(query, tuple(params + [limit, offset]))
            rows = cursor.fetchall()
            for r in rows:
                r["active_loans"] = int(r.get("active_count", r.get("active_loans", 0)) or 0)

            return rows, total

    @staticmethod
    def get_student_by_id(student_id, config_class=None):
        """Fetch student record by primary key."""
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute("SELECT * FROM students WHERE id = %s", (student_id,))
            data = cursor.fetchone()
            return Student.from_dict(data)

    @staticmethod
    def get_student_profile(student_id, config_class=None):
        """
        Fetch full student profile including borrowing metrics, active books,
        borrowing history, and assessed vs paid fine balances.
        """
        student = StudentService.get_student_by_id(student_id, config_class)
        if not student:
            return None

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            # Active loans
            cursor.execute("""
                SELECT l.*, b.title AS book_title, b.author AS book_author, b.isbn AS book_isbn
                FROM loans l
                JOIN books b ON l.book_id = b.id
                WHERE l.student_id = %s AND l.status = 'ACTIVE'
                ORDER BY l.due_date ASC
            """, (student_id,))
            active_loans_raw = cursor.fetchall()

            active_loans = []
            live_active_fines = Decimal("0.00")
            for loan in active_loans_raw:
                overdue = FineService.calculate_overdue_days(None, loan["due_date"])
                est_fine = FineService.calculate_fine(None, loan["due_date"])
                loan["overdue_days"] = overdue
                loan["estimated_fine"] = est_fine
                live_active_fines += est_fine
                active_loans.append(loan)

            # Borrowing history (returned loans)
            cursor.execute("""
                SELECT l.*, b.title AS book_title, b.author AS book_author, b.isbn AS book_isbn
                FROM loans l
                JOIN books b ON l.book_id = b.id
                WHERE l.student_id = %s
                ORDER BY l.created_at DESC
            """, (student_id,))
            history_loans = cursor.fetchall()

            # Fines and payments calculation
            cursor.execute("""
                SELECT COALESCE(SUM(l.fine_amount), 0.00) AS total_returned_fines
                FROM loans l
                WHERE l.student_id = %s AND l.status = 'RETURNED'
            """, (student_id,))
            total_returned_fines = Decimal(str(cursor.fetchone()["total_returned_fines"]))

            cursor.execute("""
                SELECT COALESCE(SUM(p.amount), 0.00) AS total_paid
                FROM fine_payments p
                JOIN loans l ON p.loan_id = l.id
                WHERE l.student_id = %s
            """, (student_id,))
            total_paid = Decimal(str(cursor.fetchone()["total_paid"]))

            cursor.execute("""
                SELECT fp.*, l.fine_amount, b.title AS book_title
                FROM fine_payments fp
                JOIN loans l ON fp.loan_id = l.id
                JOIN books b ON l.book_id = b.id
                WHERE l.student_id = %s
                ORDER BY fp.payment_date DESC
            """, (student_id,))
            payments = [FinePayment.from_dict(r) for r in cursor.fetchall()]

            total_assessed_fines = total_returned_fines + live_active_fines
            outstanding_balance = max(Decimal("0.00"), total_assessed_fines - total_paid)

            cfg = config_class or Config
            max_books = cfg.MAX_ACTIVE_BOOKS
            active_count = len(active_loans)
            remaining_capacity = max(0, max_books - active_count)

            cursor.execute("""
                SELECT
                    SUM(CASE WHEN status = 'READY_FOR_PICKUP' THEN 1 ELSE 0 END) AS ready_cnt,
                    SUM(CASE WHEN status = 'QUEUED' THEN 1 ELSE 0 END) AS queued_cnt
                FROM reservations
                WHERE student_id = %s AND status IN ('READY_FOR_PICKUP', 'QUEUED')
            """, (student_id,))
            res_summary = cursor.fetchone() or {}
            ready_reservations_count = int(res_summary.get("ready_cnt") or 0)
            queued_reservations_count = int(res_summary.get("queued_cnt") or 0)

            return {
                "student": student,
                "active_loans": active_loans,
                "history_loans": history_loans,
                "payments": payments,
                "active_count": active_count,
                "remaining_capacity": remaining_capacity,
                "max_allowed": max_books,
                "total_loans": len(history_loans),
                "live_active_fines": live_active_fines,
                "total_assessed_fines": total_assessed_fines,
                "total_paid": total_paid,
                "outstanding_balance": outstanding_balance,
                "ready_reservations_count": ready_reservations_count,
                "queued_reservations_count": queued_reservations_count,
            }

    @staticmethod
    def create_student(student_code, full_name, email, phone, department, year_of_study, config_class=None):
        """Create a new student with uniqueness and input validation."""
        valid, msg = StudentService.validate_student_data(student_code, full_name, email, phone, department, year_of_study)
        if not valid:
            return False, msg

        clean_code = student_code.strip().upper()
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, conn):
            cursor.execute("SELECT id FROM students WHERE student_code = %s", (clean_code,))
            if cursor.fetchone():
                return False, f"Student code '{clean_code}' is already registered."

            cursor.execute("""
                INSERT INTO students (student_code, full_name, email, phone, department, year_of_study, is_active)
                VALUES (%s, %s, %s, %s, %s, %s, 1)
            """, (clean_code, full_name.strip(), email.strip().lower(), phone.strip(), department.strip(), int(year_of_study)))
            student_id = cursor.lastrowid
            conn.commit()
            return True, student_id

    @staticmethod
    def update_student(student_id, student_code, full_name, email, phone, department, year_of_study, is_active, config_class=None):
        """Update student record details."""
        valid, msg = StudentService.validate_student_data(student_code, full_name, email, phone, department, year_of_study)
        if not valid:
            return False, msg

        clean_code = student_code.strip().upper()
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, conn):
            cursor.execute("SELECT id FROM students WHERE student_code = %s AND id != %s", (clean_code, student_id))
            if cursor.fetchone():
                return False, f"Student code '{clean_code}' is already used by another student."

            cursor.execute("""
                UPDATE students
                SET student_code = %s, full_name = %s, email = %s, phone = %s,
                    department = %s, year_of_study = %s, is_active = %s
                WHERE id = %s
            """, (clean_code, full_name.strip(), email.strip().lower(), phone.strip(),
                  department.strip(), int(year_of_study), 1 if is_active else 0, student_id))
            conn.commit()
            return True, "Student updated successfully."

    @staticmethod
    def toggle_active_status(student_id, config_class=None):
        """Toggle active/inactive status of a student."""
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, conn):
            cursor.execute("SELECT id, is_active FROM students WHERE id = %s", (student_id,))
            student = cursor.fetchone()
            if not student:
                return False, "Student not found."

            new_status = 0 if student["is_active"] else 1
            cursor.execute("UPDATE students SET is_active = %s WHERE id = %s", (new_status, student_id))
            conn.commit()
            status_text = "activated" if new_status == 1 else "deactivated"
            return True, f"Student successfully {status_text}."

    @staticmethod
    def delete_student(student_id, config_class=None):
        """
        Prevent deleting students who have loan history.
        Only allows deletion if no loans exist.
        """
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, conn):
            cursor.execute("SELECT COUNT(*) AS loan_count FROM loans WHERE student_id = %s", (student_id,))
            count = cursor.fetchone()["loan_count"]
            if count > 0:
                return False, "Cannot delete student with borrowing history. You may deactivate the student instead."

            cursor.execute("DELETE FROM students WHERE id = %s", (student_id,))
            conn.commit()
            return True, "Student deleted successfully."

    @staticmethod
    def update_own_profile(student_id, full_name, email, phone, department, year_of_study, profile_image=None, config_class=None):
        """Allow an authenticated student to update their own personal details and optional profile photo."""
        existing = StudentService.get_student_by_id(student_id, config_class=config_class)
        if not existing:
            return False, "Student record not found."

        valid, msg = StudentService.validate_student_data(
            existing.student_code, full_name, email, phone, department, year_of_study
        )
        if not valid:
            return False, msg

        clean_email = email.strip().lower()
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, conn):
            cursor.execute(
                "SELECT id FROM students WHERE LOWER(email) = %s AND id != %s LIMIT 1",
                (clean_email, student_id),
            )
            if cursor.fetchone():
                return False, "Another student account is already using this email address."

            if profile_image is not None:
                cursor.execute(
                    """
                    UPDATE students
                    SET full_name = %s, email = %s, phone = %s, department = %s,
                        year_of_study = %s, profile_image = %s
                    WHERE id = %s
                    """,
                    (
                        full_name.strip(),
                        clean_email,
                        phone.strip(),
                        department.strip(),
                        int(year_of_study),
                        profile_image,
                        student_id,
                    ),
                )
            else:
                cursor.execute(
                    """
                    UPDATE students
                    SET full_name = %s, email = %s, phone = %s, department = %s, year_of_study = %s
                    WHERE id = %s
                    """,
                    (
                        full_name.strip(),
                        clean_email,
                        phone.strip(),
                        department.strip(),
                        int(year_of_study),
                        student_id,
                    ),
                )
            conn.commit()
            return True, "Profile updated successfully."
