from datetime import date, datetime
from decimal import Decimal
from config import Config
from database.connection import get_db_cursor
from models.loan_model import Loan
from services.fine_service import FineService
from services.reservation_service import ReservationService

class LoanService:
    """Handles loan transactions, issuing, returning, and dashboard metrics with strict concurrency locking."""

    @staticmethod
    def issue_book(student_id, book_id, issued_by_id=None, issue_date_override=None, copy_id=None, config_class=None):
        """
        Rule 1, 2, 3, 4: Issue a book to a student with atomic transaction and row-level locking.
        1. Begin transaction.
        2. Lock student record.
        3. Lock book record.
        4. Validate student active status.
        5. Check student active loans < MAX_ACTIVE_BOOKS.
        6. Check duplicate active loan for same book.
        7. Check book available_copies > 0.
        8. Calculate due_date = issue_date + DEFAULT_LOAN_DAYS.
        9. Insert loan record.
        10. Decrement book available_copies.
        11. Commit transaction.
        """
        cfg = config_class or Config
        max_active = cfg.MAX_ACTIVE_BOOKS
        loan_days = cfg.DEFAULT_LOAN_DAYS

        today = issue_date_override if issue_date_override else date.today()
        due_date = FineService.calculate_due_date(today, loan_days)

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, conn):
            # 1. Lock student record
            cursor.execute("SELECT id, student_code, full_name, is_active FROM students WHERE id = %s FOR UPDATE", (student_id,))
            student = cursor.fetchone()
            if not student:
                conn.rollback()
                return False, "Student not found."

            if not student["is_active"]:
                conn.rollback()
                return False, f"Student {student['full_name']} ({student['student_code']}) is currently deactivated and cannot borrow books."

            # 2. Lock book record
            cursor.execute("SELECT id, title, total_copies, available_copies, is_active FROM books WHERE id = %s FOR UPDATE", (book_id,))
            book = cursor.fetchone()
            if not book:
                conn.rollback()
                return False, "Book not found."

            if not book["is_active"]:
                conn.rollback()
                return False, f"Book '{book['title']}' is currently deactivated from circulation."

            # 3. Check active loan limit (Rule 1: Maximum 3 active books)
            cursor.execute("SELECT COUNT(*) AS active_count FROM loans WHERE student_id = %s AND status = 'ACTIVE' FOR UPDATE", (student_id,))
            active_count = cursor.fetchone()["active_count"]

            if active_count >= max_active:
                conn.rollback()
                return False, f"Borrowing limit exceeded: Student already holds {active_count} active books (Maximum permitted: {max_active})."

            # 4. Check duplicate active issue (Rule 2: Duplicate book prevention)
            cursor.execute("SELECT id FROM loans WHERE student_id = %s AND book_id = %s AND status = 'ACTIVE' FOR UPDATE", (student_id, book_id))
            if cursor.fetchone():
                conn.rollback()
                return False, f"Duplicate issue rejected: Student already has an active borrowing record for '{book['title']}'."

            # 4.5 Sweep expired pickup holds for this book, then check if student holds a READY_FOR_PICKUP reservation
            ReservationService.expire_overdue_reservations_in_tx(
                cursor, book_id=book_id, expiry_hours=cfg.RESERVATION_EXPIRY_HOURS
            )
            cursor.execute("SELECT available_copies FROM books WHERE id = %s FOR UPDATE", (book_id,))
            current_available = cursor.fetchone()["available_copies"]

            cursor.execute(
                """
                SELECT id FROM reservations
                WHERE student_id = %s AND book_id = %s AND status = 'READY_FOR_PICKUP'
                ORDER BY reserved_at ASC, id ASC
                LIMIT 1
                FOR UPDATE
                """,
                (student_id, book_id),
            )
            held_reservation = cursor.fetchone()

            # 5. Check book availability (Rule 3: Book availability, unless fulfilling held reservation)
            if not held_reservation and current_available <= 0:
                conn.rollback()
                return False, f"No copies available for '{book['title']}'. All {book['total_copies']} copies are currently checked out."

            # 5.5 Lock specific physical copy (from QR scan) or allocate first AVAILABLE physical copy
            selected_copy = None
            if copy_id is not None:
                cursor.execute(
                    "SELECT id, copy_code, book_id, status FROM book_copies WHERE id = %s FOR UPDATE",
                    (copy_id,),
                )
                selected_copy = cursor.fetchone()
                if not selected_copy or selected_copy["book_id"] != book_id:
                    conn.rollback()
                    return False, "Scanned book copy does not match the selected book."
                if selected_copy["status"] != "AVAILABLE":
                    conn.rollback()
                    return False, f"Copy {selected_copy['copy_code']} is currently '{selected_copy['status']}' and cannot be issued."
            else:
                cursor.execute(
                    """
                    SELECT id, copy_code FROM book_copies
                    WHERE book_id = %s AND status = 'AVAILABLE'
                    ORDER BY id ASC
                    LIMIT 1
                    FOR UPDATE
                    """,
                    (book_id,),
                )
                selected_copy = cursor.fetchone()

            selected_copy_id = selected_copy["id"] if selected_copy else None
            selected_copy_code = selected_copy["copy_code"] if selected_copy else None

            if selected_copy_id:
                cursor.execute(
                    "UPDATE book_copies SET status = 'ISSUED' WHERE id = %s",
                    (selected_copy_id,),
                )

            # 6. Insert new loan
            cursor.execute("""
                INSERT INTO loans (student_id, book_id, copy_id, issue_date, due_date, status, fine_amount, issued_by)
                VALUES (%s, %s, %s, %s, %s, 'ACTIVE', 0.00, %s)
            """, (student_id, book_id, selected_copy_id, today, due_date, issued_by_id))
            new_loan_id = cursor.lastrowid

            # 7. Fulfill held reservation OR decrement available copies
            if held_reservation:
                cursor.execute(
                    "UPDATE reservations SET status = 'FULFILLED', fulfilled_at = NOW() WHERE id = %s",
                    (held_reservation["id"],),
                )
            else:
                cursor.execute("""
                    UPDATE books
                    SET available_copies = available_copies - 1
                    WHERE id = %s
                """, (book_id,))

            conn.commit()
            try:
                from services.email_service import EmailService
                copy_msg = f" (Copy {selected_copy_code})" if selected_copy_code else ""
                EmailService.notify_student_event(
                    student_id=student_id,
                    category="ISSUE",
                    title="Book Issued Successfully",
                    message=f"'{book['title']}'{copy_msg} has been issued to you on {today}. Due date: {due_date}.",
                    link_url="/student/dashboard",
                    dedup_key=f"issue_{new_loan_id}",
                    config_class=config_class,
                )
            except Exception:
                pass
            return True, {
                "loan_id": new_loan_id,
                "student_id": student_id,
                "book_id": book_id,
                "copy_id": selected_copy_id,
                "copy_code": selected_copy_code,
                "due_date": due_date,
                "book_title": book["title"],
                "student_name": student["full_name"],
                "remaining_capacity": max_active - (active_count + 1)
            }

    @staticmethod
    def return_book(loan_id, returned_by_id=None, return_date_override=None, config_class=None):
        """
        Rule 5, 6: Return a book with transaction and lock.
        1. Lock loan record.
        2. Verify loan is active.
        3. Calculate final fine.
        4. Record return date, final fine amount, and status = 'RETURNED'.
        5. Increment book available_copies.
        6. Commit transaction.
        """
        actual_return_date = return_date_override if return_date_override else date.today()

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, conn):
            cursor.execute("""
                SELECT l.*, b.title AS book_title, s.full_name AS student_name
                FROM loans l
                JOIN books b ON l.book_id = b.id
                JOIN students s ON l.student_id = s.id
                WHERE l.id = %s FOR UPDATE
            """, (loan_id,))
            loan = cursor.fetchone()

            if not loan:
                conn.rollback()
                return False, "Loan record not found."

            if loan["status"] != "ACTIVE":
                conn.rollback()
                return False, f"This loan was already returned on {loan['return_date']}."

            if actual_return_date < loan["issue_date"]:
                conn.rollback()
                return False, f"Return date ({actual_return_date}) cannot be earlier than issue date ({loan['issue_date']})."

            # Calculate final fine
            final_fine = FineService.calculate_fine(actual_return_date, loan["due_date"])
            overdue_days = FineService.calculate_overdue_days(actual_return_date, loan["due_date"])

            # Lock book record
            cursor.execute("SELECT id, total_copies, available_copies FROM books WHERE id = %s FOR UPDATE", (loan["book_id"],))
            book = cursor.fetchone()
            if not book:
                conn.rollback()
                return False, "Associated book record not found."

            # Update loan to RETURNED
            cursor.execute("""
                UPDATE loans
                SET return_date = %s, fine_amount = %s, status = 'RETURNED', returned_by = %s
                WHERE id = %s
            """, (actual_return_date, final_fine, returned_by_id, loan_id))

            # Release tracked physical copy back to AVAILABLE
            if loan.get("copy_id"):
                cursor.execute(
                    "UPDATE book_copies SET status = 'AVAILABLE' WHERE id = %s",
                    (loan["copy_id"],),
                )
            else:
                cursor.execute(
                    """
                    SELECT id FROM book_copies
                    WHERE book_id = %s AND status = 'ISSUED'
                    ORDER BY id ASC
                    LIMIT 1
                    FOR UPDATE
                    """,
                    (loan["book_id"],),
                )
                fallback_copy = cursor.fetchone()
                if fallback_copy:
                    cursor.execute(
                        "UPDATE book_copies SET status = 'AVAILABLE' WHERE id = %s",
                        (fallback_copy["id"],),
                    )

            # Sweep any expired holds first, then allocate returned copy to next FIFO QUEUED reservation or restock
            ReservationService.expire_overdue_reservations_in_tx(
                cursor, book_id=loan["book_id"], expiry_hours=Config.RESERVATION_EXPIRY_HOURS
            )
            cursor.execute(
                """
                SELECT id, student_id FROM reservations
                WHERE book_id = %s AND status = 'QUEUED'
                ORDER BY reserved_at ASC, id ASC
                LIMIT 1
                FOR UPDATE
                """,
                (loan["book_id"],),
            )
            next_queued = cursor.fetchone()
            promoted_student_id = None
            promoted_res_id = None
            if next_queued:
                promoted_student_id = next_queued["student_id"]
                promoted_res_id = next_queued["id"]
                cursor.execute(
                    """
                    UPDATE reservations
                    SET status = 'READY_FOR_PICKUP',
                        allocated_at = NOW(),
                        expires_at = DATE_ADD(NOW(), INTERVAL %s HOUR)
                    WHERE id = %s
                    """,
                    (Config.RESERVATION_EXPIRY_HOURS, next_queued["id"]),
                )
            else:
                cursor.execute("""
                    UPDATE books
                    SET available_copies = LEAST(total_copies, available_copies + 1)
                    WHERE id = %s
                """, (loan["book_id"],))

            conn.commit()

            try:
                from services.email_service import EmailService
                fine_note = f" Assessed fine: ₹{final_fine}." if final_fine > Decimal("0.00") else " Returned on time (no fine)."
                EmailService.notify_student_event(
                    student_id=loan["student_id"],
                    category="RETURN",
                    title="Book Return Confirmed",
                    message=f"'{loan['book_title']}' was returned on {actual_return_date}.{fine_note}",
                    link_url="/student/dashboard",
                    dedup_key=f"return_{loan_id}",
                    config_class=config_class,
                )
                if promoted_student_id:
                    EmailService.notify_student_event(
                        student_id=promoted_student_id,
                        category="RESERVATION",
                        title="Reserved Book Ready for Pickup",
                        message=f"Good news! A copy of '{loan['book_title']}' is now ready for pickup within {Config.RESERVATION_EXPIRY_HOURS} hours.",
                        link_url="/student/reservations",
                        dedup_key=f"res_ready_{promoted_res_id}",
                        config_class=config_class,
                    )
            except Exception:
                pass

            return True, {
                "loan_id": loan_id,
                "student_id": loan["student_id"],
                "book_id": loan["book_id"],
                "copy_id": loan.get("copy_id"),
                "book_title": loan["book_title"],
                "student_name": loan["student_name"],
                "return_date": actual_return_date,
                "overdue_days": overdue_days,
                "fine_amount": final_fine,
                "promoted_student_id": promoted_student_id,
                "promoted_reservation_id": promoted_res_id,
            }

    @staticmethod
    def get_loan_by_id(loan_id, config_class=None):
        """Retrieve single loan with all joined fields."""
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute("""
                SELECT l.*,
                       s.student_code, s.full_name AS student_name, s.department AS student_dept, s.phone AS student_phone, s.email AS student_email,
                       b.title AS book_title, b.author AS book_author, b.isbn AS book_isbn, b.shelf_location,
                       u1.full_name AS issued_by_name,
                       u2.full_name AS returned_by_name
                FROM loans l
                JOIN students s ON l.student_id = s.id
                JOIN books b ON l.book_id = b.id
                LEFT JOIN users u1 ON l.issued_by = u1.id
                LEFT JOIN users u2 ON l.returned_by = u2.id
                WHERE l.id = %s
            """, (loan_id,))
            row = cursor.fetchone()
            if not row:
                return None

            # Calculate payments and balances
            cursor.execute("SELECT COALESCE(SUM(amount), 0.00) AS total_paid FROM fine_payments WHERE loan_id = %s", (loan_id,))
            paid_row = cursor.fetchone()
            total_paid = Decimal(str(paid_row["total_paid"])) if paid_row else Decimal("0.00")

            if row["status"] == "RETURNED":
                row["overdue_days"] = FineService.calculate_overdue_days(row["return_date"], row["due_date"])
                row["assessed_fine"] = Decimal(str(row["fine_amount"]))
            else:
                row["overdue_days"] = FineService.calculate_overdue_days(None, row["due_date"])
                row["assessed_fine"] = FineService.calculate_fine(None, row["due_date"])

            row["paid_amount"] = total_paid
            row["outstanding_balance"] = max(Decimal("0.00"), row["assessed_fine"] - total_paid)
            return row

    @staticmethod
    def get_loans(status=None, search=None, start_date=None, end_date=None, limit=20, offset=0, config_class=None):
        """Retrieve paginated loans with dynamic filters (single aggregated query, no N+1)."""
        query = """
            SELECT l.*,
                   s.student_code, s.full_name AS student_name, s.department AS student_dept,
                   b.title AS book_title, b.author AS book_author, b.isbn AS book_isbn,
                   u1.full_name AS issued_by_name,
                   u2.full_name AS returned_by_name,
                   COALESCE(fp.total_paid, 0.00) AS agg_paid
            FROM loans l
            JOIN students s ON l.student_id = s.id
            JOIN books b ON l.book_id = b.id
            LEFT JOIN users u1 ON l.issued_by = u1.id
            LEFT JOIN users u2 ON l.returned_by = u2.id
            LEFT JOIN (
                SELECT loan_id, COALESCE(SUM(amount), 0.00) AS total_paid
                FROM fine_payments
                GROUP BY loan_id
            ) fp ON fp.loan_id = l.id
            WHERE 1=1
        """
        count_query = """
            SELECT COUNT(*) AS total
            FROM loans l
            JOIN students s ON l.student_id = s.id
            JOIN books b ON l.book_id = b.id
            WHERE 1=1
        """
        params = []
        count_params = []

        if status == "ACTIVE":
            query += " AND l.status = 'ACTIVE' "
            count_query += " AND l.status = 'ACTIVE' "
        elif status == "OVERDUE":
            query += " AND l.status = 'ACTIVE' AND l.due_date < CURRENT_DATE() "
            count_query += " AND l.status = 'ACTIVE' AND l.due_date < CURRENT_DATE() "
        elif status == "RETURNED":
            query += " AND l.status = 'RETURNED' "
            count_query += " AND l.status = 'RETURNED' "

        if search and search.strip():
            clause = " AND (s.student_code LIKE %s OR s.full_name LIKE %s OR b.title LIKE %s OR b.author LIKE %s) "
            pat = f"%{search.strip()}%"
            query += clause
            count_query += clause
            params.extend([pat, pat, pat, pat])
            count_params.extend([pat, pat, pat, pat])

        if start_date:
            query += " AND l.issue_date >= %s "
            count_query += " AND l.issue_date >= %s "
            params.append(start_date)
            count_params.append(start_date)

        if end_date:
            query += " AND l.issue_date <= %s "
            count_query += " AND l.issue_date <= %s "
            params.append(end_date)
            count_params.append(end_date)

        query += " ORDER BY l.id DESC LIMIT %s OFFSET %s "
        params.extend([limit, offset])

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(count_query, count_params)
            total = cursor.fetchone()["total"]

            cursor.execute(query, params)
            rows = cursor.fetchall()

            for row in rows:
                if row["status"] == "RETURNED":
                    row["overdue_days"] = FineService.calculate_overdue_days(row["return_date"], row["due_date"])
                    row["current_fine"] = Decimal(str(row["fine_amount"]))
                else:
                    row["overdue_days"] = FineService.calculate_overdue_days(None, row["due_date"])
                    row["current_fine"] = FineService.calculate_fine(None, row["due_date"])

                paid_amt = Decimal(str(row.get("agg_paid", "0.00")))
                row["paid_amount"] = paid_amt
                row["outstanding_balance"] = max(Decimal("0.00"), row["current_fine"] - paid_amt)

            return rows, total

    @staticmethod
    def get_dashboard_metrics(config_class=None):
        """
        Rule 8.B: Display live database statistics:
        - Total book titles
        - Total physical copies
        - Available copies
        - Registered students
        - Active loans
        - Overdue loans
        - Fines assessed
        - Fines collected
        - Outstanding fine balances
        - Recent transactions
        - Overdue book summary
        - Recent payments
        All calculated live from database records.
        """
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            # Book counts
            cursor.execute("SELECT COUNT(*) AS total_titles, COALESCE(SUM(total_copies), 0) AS total_copies, COALESCE(SUM(available_copies), 0) AS available_copies FROM books WHERE is_active = 1")
            book_stats = cursor.fetchone()

            # Students count
            cursor.execute("SELECT COUNT(*) AS registered_students FROM students WHERE is_active = 1")
            registered_students = cursor.fetchone()["registered_students"]

            # Single-pass loan status & returned fines aggregation
            cursor.execute("""
                SELECT
                    SUM(CASE WHEN status = 'ACTIVE' THEN 1 ELSE 0 END) AS active_loans,
                    SUM(CASE WHEN status = 'ACTIVE' AND due_date < CURRENT_DATE() THEN 1 ELSE 0 END) AS overdue_loans,
                    SUM(CASE WHEN status = 'RETURNED' THEN 1 ELSE 0 END) AS returned_loans,
                    COALESCE(SUM(CASE WHEN status = 'RETURNED' THEN fine_amount ELSE 0 END), 0.00) AS returned_fines
                FROM loans
            """)
            loan_agg = cursor.fetchone() or {}
            active_loans = int(loan_agg.get("active_loans") or 0)
            overdue_loans = int(loan_agg.get("overdue_loans") or 0)
            returned_loans = int(loan_agg.get("returned_loans") or 0)
            returned_fines = Decimal(str(loan_agg.get("returned_fines") or "0.00"))

            # Assessed fines on currently active overdue loans
            cursor.execute("SELECT id, due_date FROM loans WHERE status = 'ACTIVE' AND due_date < CURRENT_DATE()")
            active_overdue_loans = cursor.fetchall()
            active_fines = sum((FineService.calculate_fine(None, item["due_date"]) for item in active_overdue_loans), Decimal("0.00"))

            total_fines_assessed = returned_fines + active_fines

            # Fines collected
            cursor.execute("SELECT COALESCE(SUM(amount), 0.00) AS collected FROM fine_payments")
            fines_collected = Decimal(str(cursor.fetchone()["collected"]))

            # Outstanding fine balances
            outstanding_balance = max(Decimal("0.00"), total_fines_assessed - fines_collected)

            # Recent transactions (latest 5 issues/returns)
            cursor.execute("""
                SELECT l.*, s.student_code, s.full_name AS student_name, b.title AS book_title
                FROM loans l
                JOIN students s ON l.student_id = s.id
                JOIN books b ON l.book_id = b.id
                ORDER BY l.id DESC
                LIMIT 5
            """)
            recent_transactions = cursor.fetchall()

            # Overdue book summary (latest 5 active overdue)
            cursor.execute("""
                SELECT l.*, s.student_code, s.full_name AS student_name, s.phone AS student_phone, b.title AS book_title
                FROM loans l
                JOIN students s ON l.student_id = s.id
                JOIN books b ON l.book_id = b.id
                WHERE l.status = 'ACTIVE' AND l.due_date < CURRENT_DATE()
                ORDER BY l.due_date ASC
                LIMIT 5
            """)
            overdue_summary = cursor.fetchall()
            for item in overdue_summary:
                item["overdue_days"] = FineService.calculate_overdue_days(None, item["due_date"])
                item["estimated_fine"] = FineService.calculate_fine(None, item["due_date"])

            # Recent payments
            cursor.execute("""
                SELECT p.*, s.full_name AS student_name, s.student_code, b.title AS book_title
                FROM fine_payments p
                JOIN loans l ON p.loan_id = l.id
                JOIN students s ON l.student_id = s.id
                JOIN books b ON l.book_id = b.id
                ORDER BY p.payment_date DESC
                LIMIT 5
            """)
            recent_payments = cursor.fetchall()

            # Pending reservations & breakdown (real DB counts for dashboard & charts)
            cursor.execute("""
                SELECT
                    SUM(CASE WHEN status = 'READY_FOR_PICKUP' THEN 1 ELSE 0 END) AS ready_reservations,
                    SUM(CASE WHEN status = 'QUEUED' THEN 1 ELSE 0 END) AS queued_reservations
                FROM reservations
                WHERE status IN ('READY_FOR_PICKUP', 'QUEUED')
            """)
            res_counts = cursor.fetchone() or {}
            ready_reservations = int(res_counts.get("ready_reservations") or 0)
            queued_reservations = int(res_counts.get("queued_reservations") or 0)
            pending_reservations = ready_reservations + queued_reservations

            cursor.execute("""
                SELECT department,
                       COUNT(*) AS title_count,
                       COALESCE(SUM(total_copies), 0) AS total_copies,
                       COALESCE(SUM(available_copies), 0) AS available_copies
                FROM books
                WHERE is_active = 1 AND department IS NOT NULL AND department != ''
                GROUP BY department
                ORDER BY department ASC
            """)
            dept_rows = cursor.fetchall()
            dept_chart_data = {
                "labels": [r["department"] for r in dept_rows],
                "titles": [int(r["title_count"]) for r in dept_rows],
                "available": [int(r["available_copies"]) for r in dept_rows],
                "borrowed": [max(0, int(r["total_copies"]) - int(r["available_copies"])) for r in dept_rows],
            }

            active_on_time = max(0, (active_loans or 0) - (overdue_loans or 0))
            circulation_chart_data = {
                "labels": ["Active (On Time)", "Overdue", "Returned", "Ready Pickup", "FIFO Queued"],
                "values": [active_on_time, overdue_loans or 0, returned_loans, ready_reservations, queued_reservations],
            }

            return {
                "total_titles": book_stats["total_titles"] or 0,
                "total_copies": book_stats["total_copies"] or 0,
                "available_copies": book_stats["available_copies"] or 0,
                "borrowed_copies": (book_stats["total_copies"] or 0) - (book_stats["available_copies"] or 0),
                "registered_students": registered_students or 0,
                "active_loans": active_loans or 0,
                "overdue_loans": overdue_loans or 0,
                "pending_reservations": pending_reservations,
                "ready_reservations": ready_reservations,
                "queued_reservations": queued_reservations,
                "fines_assessed": total_fines_assessed,
                "fines_collected": fines_collected,
                "outstanding_balance": outstanding_balance,
                "recent_transactions": recent_transactions,
                "overdue_summary": overdue_summary,
                "recent_payments": recent_payments,
                "dept_chart_data": dept_chart_data,
                "circulation_chart_data": circulation_chart_data,
            }

    @staticmethod
    def get_fine_summary(config_class=None):
        """Lightweight financial summary of assessed, collected, and outstanding fines."""
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute("SELECT COALESCE(SUM(fine_amount), 0.00) AS returned_fines FROM loans WHERE status = 'RETURNED'")
            returned_fines = Decimal(str(cursor.fetchone()["returned_fines"]))

            cursor.execute("SELECT due_date FROM loans WHERE status = 'ACTIVE' AND due_date < CURRENT_DATE()")
            active_fines = sum((FineService.calculate_fine(None, row["due_date"]) for row in cursor.fetchall()), Decimal("0.00"))
            total_fines_assessed = returned_fines + active_fines

            cursor.execute("SELECT COALESCE(SUM(amount), 0.00) AS collected FROM fine_payments")
            fines_collected = Decimal(str(cursor.fetchone()["collected"]))
            outstanding_balance = max(Decimal("0.00"), total_fines_assessed - fines_collected)

            return {
                "fines_assessed": total_fines_assessed,
                "fines_collected": fines_collected,
                "outstanding_balance": outstanding_balance,
            }
