from config import Config
from database.connection import get_db_cursor
from models.reservation_model import Reservation


class ReservationService:
    """Manages advance book reservations, FIFO queues, expiry, and concurrency-safe allocation."""

    @staticmethod
    def expire_overdue_reservations_in_tx(cursor, book_id=None, expiry_hours=None):
        """
        Expire all READY_FOR_PICKUP reservations past their expires_at timestamp
        inside an active transaction, then promote the next FIFO QUEUED reservation
        or release the held copy back to books.available_copies.
        Returns count of expired reservations.
        """
        hours = expiry_hours if expiry_hours is not None else Config.RESERVATION_EXPIRY_HOURS
        if book_id is not None:
            cursor.execute(
                """
                SELECT id, book_id
                FROM reservations
                WHERE book_id = %s AND status = 'READY_FOR_PICKUP' AND expires_at <= NOW()
                ORDER BY expires_at ASC, id ASC
                FOR UPDATE
                """,
                (book_id,),
            )
        else:
            cursor.execute(
                """
                SELECT id, book_id
                FROM reservations
                WHERE status = 'READY_FOR_PICKUP' AND expires_at <= NOW()
                ORDER BY expires_at ASC, id ASC
                FOR UPDATE
                """
            )

        expired_rows = cursor.fetchall()
        if not expired_rows:
            return 0

        for row in expired_rows:
            res_id = row["id"]
            b_id = row["book_id"]

            cursor.execute(
                "UPDATE reservations SET status = 'EXPIRED' WHERE id = %s",
                (res_id,),
            )

            # Lock book row to ensure stock/queue consistency
            cursor.execute(
                "SELECT id, total_copies, available_copies FROM books WHERE id = %s FOR UPDATE",
                (b_id,),
            )
            book = cursor.fetchone()
            if not book:
                continue

            # Promote next FIFO QUEUED reservation if present
            cursor.execute(
                """
                SELECT id FROM reservations
                WHERE book_id = %s AND status = 'QUEUED'
                ORDER BY reserved_at ASC, id ASC
                LIMIT 1
                FOR UPDATE
                """,
                (b_id,),
            )
            next_queued = cursor.fetchone()
            if next_queued:
                cursor.execute(
                    """
                    UPDATE reservations
                    SET status = 'READY_FOR_PICKUP',
                        allocated_at = NOW(),
                        expires_at = DATE_ADD(NOW(), INTERVAL %s HOUR)
                    WHERE id = %s
                    """,
                    (hours, next_queued["id"]),
                )
            else:
                cursor.execute(
                    """
                    UPDATE books
                    SET available_copies = LEAST(total_copies, available_copies + 1)
                    WHERE id = %s
                    """,
                    (b_id,),
                )

        return len(expired_rows)

    @staticmethod
    def expire_overdue_reservations(book_id=None, config_class=None):
        """Public transactional wrapper to sweep and expire overdue pickup holds."""
        cfg = config_class or Config
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, conn):
            count = ReservationService.expire_overdue_reservations_in_tx(
                cursor, book_id=book_id, expiry_hours=cfg.RESERVATION_EXPIRY_HOURS
            )
            conn.commit()
            return count

    @staticmethod
    def reserve_book(student_id, book_id, config_class=None):
        """
        Create a concurrency-safe advance reservation or FIFO queue entry.
        - If available_copies > 0 and no QUEUED entries exist:
          Atomically decrement available_copies and set READY_FOR_PICKUP with expiry.
        - Otherwise:
          Insert as QUEUED (FIFO by reserved_at, id).
        Returns (True, dict) or (False, error_message).
        """
        cfg = config_class or Config
        max_active = cfg.MAX_ACTIVE_BOOKS
        hours = cfg.RESERVATION_EXPIRY_HOURS

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, conn):
            # 1. Lock student
            cursor.execute(
                "SELECT id, full_name, is_active FROM students WHERE id = %s FOR UPDATE",
                (student_id,),
            )
            student = cursor.fetchone()
            if not student:
                conn.rollback()
                return False, "Student account not found."
            if not student["is_active"]:
                conn.rollback()
                return False, "Your student account is inactive and cannot reserve books."

            # 2. Lock book
            cursor.execute(
                "SELECT id, title, total_copies, available_copies, is_active FROM books WHERE id = %s FOR UPDATE",
                (book_id,),
            )
            book = cursor.fetchone()
            if not book:
                conn.rollback()
                return False, "Book not found."
            if not book["is_active"]:
                conn.rollback()
                return False, f"Book '{book['title']}' is currently inactive."

            # 3. Sweep expired holds for this book first (may free a copy)
            ReservationService.expire_overdue_reservations_in_tx(
                cursor, book_id=book_id, expiry_hours=hours
            )
            cursor.execute(
                "SELECT available_copies FROM books WHERE id = %s FOR UPDATE",
                (book_id,),
            )
            available_copies = cursor.fetchone()["available_copies"]

            # 4. Reject if student already has an ACTIVE loan for this book
            cursor.execute(
                "SELECT id FROM loans WHERE student_id = %s AND book_id = %s AND status = 'ACTIVE' FOR UPDATE",
                (student_id, book_id),
            )
            if cursor.fetchone():
                conn.rollback()
                return False, f"You already have '{book['title']}' currently borrowed."

            # 5. Reject duplicate active reservation for the same book
            cursor.execute(
                """
                SELECT id, status FROM reservations
                WHERE student_id = %s AND book_id = %s AND status IN ('QUEUED', 'READY_FOR_PICKUP')
                FOR UPDATE
                """,
                (student_id, book_id),
            )
            if cursor.fetchone():
                conn.rollback()
                return False, f"You already have an active reservation for '{book['title']}'."

            # 6. Cap active reservations per student
            cursor.execute(
                """
                SELECT COUNT(*) AS cnt FROM reservations
                WHERE student_id = %s AND status IN ('QUEUED', 'READY_FOR_PICKUP')
                FOR UPDATE
                """,
                (student_id,),
            )
            active_res_count = cursor.fetchone()["cnt"]
            if active_res_count >= max_active:
                conn.rollback()
                return False, f"Maximum active reservation limit ({max_active}) reached."

            # 7. Check FIFO queue
            cursor.execute(
                "SELECT COUNT(*) AS q_cnt FROM reservations WHERE book_id = %s AND status = 'QUEUED' FOR UPDATE",
                (book_id,),
            )
            queued_count = cursor.fetchone()["q_cnt"]

            if available_copies > 0 and queued_count == 0:
                cursor.execute(
                    "UPDATE books SET available_copies = available_copies - 1 WHERE id = %s",
                    (book_id,),
                )
                cursor.execute(
                    """
                    INSERT INTO reservations (student_id, book_id, status, allocated_at, expires_at)
                    VALUES (%s, %s, 'READY_FOR_PICKUP', NOW(), DATE_ADD(NOW(), INTERVAL %s HOUR))
                    """,
                    (student_id, book_id, hours),
                )
                res_id = cursor.lastrowid
                conn.commit()
                try:
                    from services.email_service import EmailService
                    EmailService.notify_student_event(
                        student_id=student_id,
                        category="RESERVATION",
                        title="Book Reserved — Ready for Pickup",
                        message=f"'{book['title']}' is held for you! Please collect it within {hours} hours before your reservation expires.",
                        link_url="/student/reservations",
                        dedup_key=f"res_confirm_{res_id}",
                        config_class=config_class,
                    )
                except Exception:
                    pass
                return True, {
                    "reservation_id": res_id,
                    "status": "READY_FOR_PICKUP",
                    "book_title": book["title"],
                    "queue_position": 0,
                }
            else:
                cursor.execute(
                    """
                    INSERT INTO reservations (student_id, book_id, status)
                    VALUES (%s, %s, 'QUEUED')
                    """,
                    (student_id, book_id),
                )
                res_id = cursor.lastrowid
                queue_pos = queued_count + 1
                conn.commit()
                try:
                    from services.email_service import EmailService
                    EmailService.notify_student_event(
                        student_id=student_id,
                        category="RESERVATION",
                        title="Joined Reservation Waitlist",
                        message=f"You are #{queue_pos} in the FIFO waitlist for '{book['title']}'. We will notify you as soon as a copy is available.",
                        link_url="/student/reservations",
                        dedup_key=f"res_confirm_{res_id}",
                        config_class=config_class,
                    )
                except Exception:
                    pass
                return True, {
                    "reservation_id": res_id,
                    "status": "QUEUED",
                    "book_title": book["title"],
                    "queue_position": queue_pos,
                }

    @staticmethod
    def cancel_reservation(reservation_id, actor_student_id=None, is_staff=False, config_class=None):
        """
        Cancel a QUEUED or READY_FOR_PICKUP reservation.
        If READY_FOR_PICKUP, promotes the next FIFO QUEUED student or restores available_copies.
        """
        cfg = config_class or Config
        hours = cfg.RESERVATION_EXPIRY_HOURS

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, conn):
            cursor.execute(
                "SELECT * FROM reservations WHERE id = %s FOR UPDATE",
                (reservation_id,),
            )
            res = cursor.fetchone()
            if not res:
                conn.rollback()
                return False, "Reservation not found."

            if not is_staff and res["student_id"] != actor_student_id:
                conn.rollback()
                return False, "You do not have permission to cancel another student's reservation."

            if res["status"] not in ("QUEUED", "READY_FOR_PICKUP"):
                conn.rollback()
                return False, f"Cannot cancel reservation with status '{res['status']}'."

            prev_status = res["status"]
            book_id = res["book_id"]

            cursor.execute(
                "UPDATE reservations SET status = 'CANCELLED', cancelled_at = NOW() WHERE id = %s",
                (reservation_id,),
            )

            promoted_sid = None
            promoted_rid = None
            book_title = ""
            cursor.execute("SELECT title FROM books WHERE id = %s", (book_id,))
            b_row = cursor.fetchone()
            if b_row:
                book_title = b_row["title"]

            if prev_status == "READY_FOR_PICKUP":
                cursor.execute(
                    "SELECT id FROM books WHERE id = %s FOR UPDATE",
                    (book_id,),
                )
                cursor.fetchone()
                cursor.execute(
                    """
                    SELECT id, student_id FROM reservations
                    WHERE book_id = %s AND status = 'QUEUED'
                    ORDER BY reserved_at ASC, id ASC
                    LIMIT 1
                    FOR UPDATE
                    """,
                    (book_id,),
                )
                next_q = cursor.fetchone()
                if next_q:
                    promoted_sid = next_q["student_id"]
                    promoted_rid = next_q["id"]
                    cursor.execute(
                        """
                        UPDATE reservations
                        SET status = 'READY_FOR_PICKUP',
                            allocated_at = NOW(),
                            expires_at = DATE_ADD(NOW(), INTERVAL %s HOUR)
                        WHERE id = %s
                        """,
                        (hours, next_q["id"]),
                    )
                else:
                    cursor.execute(
                        """
                        UPDATE books
                        SET available_copies = LEAST(total_copies, available_copies + 1)
                        WHERE id = %s
                        """,
                        (book_id,),
                    )

            conn.commit()
            try:
                from services.email_service import EmailService
                EmailService.notify_student_event(
                    student_id=res["student_id"],
                    category="RESERVATION",
                    title="Reservation Cancelled",
                    message=f"Your reservation for '{book_title}' has been cancelled.",
                    link_url="/student/reservations",
                    dedup_key=f"res_cancel_{reservation_id}",
                    config_class=config_class,
                )
                if promoted_sid:
                    EmailService.notify_student_event(
                        student_id=promoted_sid,
                        category="RESERVATION",
                        title="Reserved Book Ready for Pickup",
                        message=f"A copy of '{book_title}' is now ready for pickup within {hours} hours.",
                        link_url="/student/reservations",
                        dedup_key=f"res_ready_{promoted_rid}",
                        config_class=config_class,
                    )
            except Exception:
                pass
            return True, "Reservation cancelled successfully."

    @staticmethod
    def get_student_reservations(student_id, config_class=None):
        """Return all reservations for a student with live FIFO queue positions."""
        ReservationService.expire_overdue_reservations(config_class=config_class)

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(
                """
                SELECT r.*,
                       b.title AS book_title, b.author AS book_author, b.isbn AS book_isbn,
                       b.shelf_location,
                       CASE
                         WHEN r.status = 'QUEUED' THEN (
                           SELECT COUNT(*)
                           FROM reservations q
                           WHERE q.book_id = r.book_id
                             AND q.status = 'QUEUED'
                             AND (q.reserved_at < r.reserved_at OR (q.reserved_at = r.reserved_at AND q.id <= r.id))
                         )
                         ELSE NULL
                       END AS queue_position
                FROM reservations r
                JOIN books b ON r.book_id = b.id
                WHERE r.student_id = %s
                ORDER BY FIELD(r.status, 'READY_FOR_PICKUP', 'QUEUED', 'FULFILLED', 'CANCELLED', 'EXPIRED'),
                         r.reserved_at DESC
                """,
                (student_id,),
            )
            return [Reservation.from_dict(r) for r in cursor.fetchall()]

    @staticmethod
    def get_all_reservations(status=None, search=None, limit=50, offset=0, config_class=None):
        """Return paginated reservations for staff management."""
        ReservationService.expire_overdue_reservations(config_class=config_class)

        query = """
            SELECT r.*,
                   s.student_code, s.full_name AS student_name, s.department AS student_dept,
                   b.title AS book_title, b.author AS book_author, b.isbn AS book_isbn, b.shelf_location
            FROM reservations r
            JOIN students s ON r.student_id = s.id
            JOIN books b ON r.book_id = b.id
            WHERE 1=1
        """
        count_query = """
            SELECT COUNT(*) AS total
            FROM reservations r
            JOIN students s ON r.student_id = s.id
            JOIN books b ON r.book_id = b.id
            WHERE 1=1
        """
        params = []
        c_params = []

        if status and status in ("QUEUED", "READY_FOR_PICKUP", "FULFILLED", "CANCELLED", "EXPIRED"):
            query += " AND r.status = %s"
            count_query += " AND r.status = %s"
            params.append(status)
            c_params.append(status)

        if search and search.strip():
            clause = " AND (s.student_code LIKE %s OR s.full_name LIKE %s OR b.title LIKE %s OR b.isbn LIKE %s)"
            pat = f"%{search.strip()}%"
            query += clause
            count_query += clause
            params.extend([pat, pat, pat, pat])
            c_params.extend([pat, pat, pat, pat])

        query += " ORDER BY FIELD(r.status, 'READY_FOR_PICKUP', 'QUEUED', 'FULFILLED', 'CANCELLED', 'EXPIRED'), r.reserved_at ASC LIMIT %s OFFSET %s"
        params.extend([limit, offset])

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(count_query, tuple(c_params))
            total = cursor.fetchone()["total"]
            cursor.execute(query, tuple(params))
            items = [Reservation.from_dict(r) for r in cursor.fetchall()]
            return items, total
