from decimal import Decimal
from database.connection import get_db_cursor
from services.fine_service import FineService


class AnalyticsService:
    """Real-time SQL aggregation service for the Advanced Analytics Dashboard."""

    @staticmethod
    def get_analytics(start_date=None, end_date=None, department=None, config_class=None):
        """
        Compute institutional library analytics using single-pass SQL aggregations.
        Supports optional date-range (for loan/payment/reservation activity) and department filters.
        """
        dept_filter = department.strip() if department and department.strip() else None

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            # 1. Books & Physical Copies Inventory (from books + book_copies)
            book_where = "WHERE b.is_active = 1"
            book_params = []
            if dept_filter:
                book_where += " AND b.department = %s"
                book_params.append(dept_filter)

            cursor.execute(
                f"""
                SELECT COUNT(*) AS total_books,
                       COALESCE(SUM(b.total_copies), 0) AS total_copies,
                       COALESCE(SUM(b.available_copies), 0) AS available_books_col
                FROM books b
                {book_where}
                """,
                tuple(book_params),
            )
            b_stats = cursor.fetchone() or {}

            cursor.execute(
                f"""
                SELECT
                    COUNT(*) AS physical_total,
                    SUM(CASE WHEN bc.status = 'AVAILABLE' THEN 1 ELSE 0 END) AS available_copies,
                    SUM(CASE WHEN bc.status = 'ISSUED' THEN 1 ELSE 0 END) AS issued_copies,
                    SUM(CASE WHEN bc.status = 'LOST' THEN 1 ELSE 0 END) AS lost_copies,
                    SUM(CASE WHEN bc.status = 'DAMAGED' THEN 1 ELSE 0 END) AS damaged_copies
                FROM book_copies bc
                JOIN books b ON bc.book_id = b.id
                {book_where}
                """,
                tuple(book_params),
            )
            c_stats = cursor.fetchone() or {}

            # 2. Registered Students
            stu_where = "WHERE is_active = 1"
            stu_params = []
            if dept_filter:
                stu_where += " AND department = %s"
                stu_params.append(dept_filter)
            cursor.execute(f"SELECT COUNT(*) AS total_students FROM students {stu_where}", tuple(stu_params))
            total_students = int(cursor.fetchone()["total_students"] or 0)

            # 3. Loan Filters (date range + optional department)
            loan_where = "WHERE 1=1"
            loan_params = []
            if start_date:
                loan_where += " AND l.issue_date >= %s"
                loan_params.append(start_date)
            if end_date:
                loan_where += " AND l.issue_date <= %s"
                loan_params.append(end_date)
            if dept_filter:
                loan_where += " AND b.department = %s"
                loan_params.append(dept_filter)

            cursor.execute(
                f"""
                SELECT
                    COUNT(*) AS total_loans_in_range,
                    SUM(CASE WHEN l.status = 'ACTIVE' THEN 1 ELSE 0 END) AS active_loans,
                    SUM(CASE WHEN l.status = 'ACTIVE' AND l.due_date < CURRENT_DATE() THEN 1 ELSE 0 END) AS overdue_books,
                    SUM(CASE WHEN l.status = 'RETURNED' THEN 1 ELSE 0 END) AS returned_loans,
                    COALESCE(SUM(CASE WHEN l.status = 'RETURNED' THEN l.fine_amount ELSE 0 END), 0.00) AS returned_fines
                FROM loans l
                JOIN books b ON l.book_id = b.id
                {loan_where}
                """,
                tuple(loan_params),
            )
            l_stats = cursor.fetchone() or {}

            # Live active overdue fines
            cursor.execute(
                f"""
                SELECT l.due_date
                FROM loans l
                JOIN books b ON l.book_id = b.id
                {loan_where} AND l.status = 'ACTIVE' AND l.due_date < CURRENT_DATE()
                """,
                tuple(loan_params),
            )
            active_overdue_rows = cursor.fetchall()
            active_fines = sum(
                (FineService.calculate_fine(None, r["due_date"]) for r in active_overdue_rows),
                Decimal("0.00"),
            )
            fines_assessed = Decimal(str(l_stats.get("returned_fines") or "0.00")) + active_fines

            # Fine collections
            pay_where = "WHERE 1=1"
            pay_params = []
            if start_date:
                pay_where += " AND DATE(fp.payment_date) >= %s"
                pay_params.append(start_date)
            if end_date:
                pay_where += " AND DATE(fp.payment_date) <= %s"
                pay_params.append(end_date)
            if dept_filter:
                pay_where += " AND b.department = %s"
                pay_params.append(dept_filter)

            cursor.execute(
                f"""
                SELECT COALESCE(SUM(fp.amount), 0.00) AS fines_collected
                FROM fine_payments fp
                JOIN loans l ON fp.loan_id = l.id
                JOIN books b ON l.book_id = b.id
                {pay_where}
                """,
                tuple(pay_params),
            )
            fines_collected = Decimal(str(cursor.fetchone()["fines_collected"] or "0.00"))
            outstanding_fines = max(Decimal("0.00"), fines_assessed - fines_collected)

            # 4. Pending Reservations & Reservation Breakdown
            res_where = "WHERE 1=1"
            res_params = []
            if start_date:
                res_where += " AND DATE(r.reserved_at) >= %s"
                res_params.append(start_date)
            if end_date:
                res_where += " AND DATE(r.reserved_at) <= %s"
                res_params.append(end_date)
            if dept_filter:
                res_where += " AND b.department = %s"
                res_params.append(dept_filter)

            cursor.execute(
                f"""
                SELECT r.status, COUNT(*) AS cnt
                FROM reservations r
                JOIN books b ON r.book_id = b.id
                {res_where}
                GROUP BY r.status
                """,
                tuple(res_params),
            )
            res_by_status = {r["status"]: int(r["cnt"] or 0) for r in cursor.fetchall()}
            pending_reservations = res_by_status.get("READY_FOR_PICKUP", 0) + res_by_status.get("QUEUED", 0)

            # 5. Most Borrowed Books (Top 10)
            cursor.execute(
                f"""
                SELECT b.id, b.title, b.author, COALESCE(b.department, b.category) AS dept,
                       COUNT(l.id) AS borrow_count,
                       SUM(CASE WHEN l.status = 'ACTIVE' THEN 1 ELSE 0 END) AS active_count
                FROM loans l
                JOIN books b ON l.book_id = b.id
                {loan_where}
                GROUP BY b.id, b.title, b.author, dept
                ORDER BY borrow_count DESC, b.title ASC
                LIMIT 10
                """,
                tuple(loan_params),
            )
            most_borrowed = cursor.fetchall()

            # 6. Popular Departments (Borrowing & Inventory)
            cursor.execute(
                """
                SELECT COALESCE(NULLIF(b.department, ''), 'General') AS dept,
                       COUNT(DISTINCT b.id) AS title_count,
                       COALESCE(SUM(b.available_copies), 0) AS available_copies,
                       COUNT(l.id) AS total_borrows
                FROM books b
                LEFT JOIN loans l ON l.book_id = b.id
                WHERE b.is_active = 1
                GROUP BY dept
                ORDER BY total_borrows DESC, title_count DESC
                """
            )
            popular_departments = cursor.fetchall()

            # 7. Monthly Issue & Return Trends (up to 12 months)
            cursor.execute(
                f"""
                SELECT DATE_FORMAT(l.issue_date, '%Y-%m') AS ym,
                       COUNT(*) AS issues,
                       SUM(CASE WHEN l.status = 'RETURNED' THEN 1 ELSE 0 END) AS returns
                FROM loans l
                JOIN books b ON l.book_id = b.id
                {loan_where}
                GROUP BY ym
                ORDER BY ym ASC
                LIMIT 12
                """,
                tuple(loan_params),
            )
            monthly_rows = cursor.fetchall()

            # 8. Student Borrowing Activity (Top 10 borrowers)
            cursor.execute(
                f"""
                SELECT s.id, s.student_code, s.full_name, s.department,
                       COUNT(l.id) AS total_loans,
                       SUM(CASE WHEN l.status = 'ACTIVE' THEN 1 ELSE 0 END) AS active_loans
                FROM loans l
                JOIN students s ON l.student_id = s.id
                JOIN books b ON l.book_id = b.id
                {loan_where}
                GROUP BY s.id, s.student_code, s.full_name, s.department
                ORDER BY total_loans DESC, s.full_name ASC
                LIMIT 10
                """,
                tuple(loan_params),
            )
            top_students = cursor.fetchall()

            return {
                "kpis": {
                    "total_books": int(b_stats.get("total_books") or 0),
                    "total_copies": int(c_stats.get("physical_total") or b_stats.get("total_copies") or 0),
                    "available_copies": int(c_stats.get("available_copies") or 0),
                    "issued_copies": int(c_stats.get("issued_copies") or 0),
                    "lost_copies": int(c_stats.get("lost_copies") or 0),
                    "damaged_copies": int(c_stats.get("damaged_copies") or 0),
                    "total_students": total_students,
                    "active_loans": int(l_stats.get("active_loans") or 0),
                    "overdue_books": int(l_stats.get("overdue_books") or 0),
                    "pending_reservations": pending_reservations,
                    "fines_assessed": fines_assessed,
                    "fines_collected": fines_collected,
                    "outstanding_fines": outstanding_fines,
                },
                "inventory_chart": {
                    "labels": ["Available", "Issued", "Lost", "Damaged"],
                    "values": [
                        int(c_stats.get("available_copies") or 0),
                        int(c_stats.get("issued_copies") or 0),
                        int(c_stats.get("lost_copies") or 0),
                        int(c_stats.get("damaged_copies") or 0),
                    ],
                },
                "monthly_trends": {
                    "labels": [r["ym"] for r in monthly_rows],
                    "issues": [int(r["issues"] or 0) for r in monthly_rows],
                    "returns": [int(r["returns"] or 0) for r in monthly_rows],
                },
                "reservation_chart": {
                    "labels": ["Ready Pickup", "FIFO Queued", "Fulfilled", "Cancelled", "Expired"],
                    "values": [
                        res_by_status.get("READY_FOR_PICKUP", 0),
                        res_by_status.get("QUEUED", 0),
                        res_by_status.get("FULFILLED", 0),
                        res_by_status.get("CANCELLED", 0),
                        res_by_status.get("EXPIRED", 0),
                    ],
                },
                "popular_departments": popular_departments,
                "most_borrowed": most_borrowed,
                "top_students": top_students,
            }
