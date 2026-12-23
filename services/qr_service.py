import io
import secrets
import qrcode
import qrcode.image.svg
from database.connection import get_db_cursor


class QRService:
    """Manages unique physical book copies, secure QR tokens, SVG QR rendering, and scanning."""

    VALID_STATUSES = ("AVAILABLE", "ISSUED", "LOST", "DAMAGED")

    @staticmethod
    def generate_qr_svg(payload: str, box_size: int = 6) -> str:
        """Generate an inline crisp SVG QR code for the given payload string."""
        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=box_size,
            border=2,
        )
        qr.add_data(payload)
        qr.make(fit=True)
        img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
        buf = io.BytesIO()
        img.save(buf)
        return buf.getvalue().decode("utf-8")

    @staticmethod
    def create_copies_in_tx(cursor, book_id: int, count: int, start_seq: int = 1, status: str = "AVAILABLE"):
        """Insert `count` unique physical copy rows for `book_id` inside an active transaction."""
        created_ids = []
        cursor.execute(
            "SELECT COUNT(*) AS cnt FROM book_copies WHERE book_id = %s",
            (book_id,),
        )
        existing_cnt = int(cursor.fetchone()["cnt"] or 0)
        seq = max(existing_cnt + 1, start_seq)

        for _ in range(count):
            # Ensure copy_code uniqueness even if copies were previously added/removed
            while True:
                c_code = f"LD-B{book_id:05d}-C{seq:03d}"
                cursor.execute("SELECT id FROM book_copies WHERE copy_code = %s", (c_code,))
                if not cursor.fetchone():
                    break
                seq += 1

            token = secrets.token_urlsafe(16)
            cursor.execute(
                """
                INSERT INTO book_copies (book_id, copy_code, qr_token, status)
                VALUES (%s, %s, %s, %s)
                """,
                (book_id, c_code, token, status),
            )
            created_ids.append(cursor.lastrowid)
            seq += 1
        return created_ids

    @staticmethod
    def sync_book_stock_from_copies(cursor, book_id: int):
        """Synchronize books.total_copies and books.available_copies from physical copies & held reservations."""
        cursor.execute(
            """
            SELECT
                SUM(CASE WHEN status IN ('AVAILABLE', 'ISSUED') THEN 1 ELSE 0 END) AS active_total,
                SUM(CASE WHEN status = 'AVAILABLE' THEN 1 ELSE 0 END) AS avail_physical
            FROM book_copies
            WHERE book_id = %s
            """,
            (book_id,),
        )
        row = cursor.fetchone() or {}
        active_total = int(row.get("active_total") or 0)
        avail_physical = int(row.get("avail_physical") or 0)

        cursor.execute(
            """
            SELECT COUNT(*) AS held_cnt
            FROM reservations
            WHERE book_id = %s AND status = 'READY_FOR_PICKUP'
            """,
            (book_id,),
        )
        held_cnt = int(cursor.fetchone()["held_cnt"] or 0)
        new_available = max(0, avail_physical - held_cnt)

        cursor.execute(
            """
            UPDATE books
            SET total_copies = %s, available_copies = %s
            WHERE id = %s
            """,
            (max(1, active_total) if active_total > 0 else 0, new_available, book_id),
        )

    @staticmethod
    def generate_missing_copies_for_book(book_id: int, extra_copies: int = 0, config_class=None):
        """
        Ensure physical copies exist for a book (idempotent backfill) and optionally add `extra_copies`.
        Returns (True, created_count) or (False, error_message).
        """
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, conn):
            cursor.execute(
                "SELECT id, title, total_copies FROM books WHERE id = %s FOR UPDATE",
                (book_id,),
            )
            book = cursor.fetchone()
            if not book:
                conn.rollback()
                return False, "Book not found."

            cursor.execute("SELECT COUNT(*) AS cnt FROM book_copies WHERE book_id = %s", (book_id,))
            existing_cnt = int(cursor.fetchone()["cnt"] or 0)

            missing = max(0, int(book["total_copies"] or 0) - existing_cnt)
            to_create = missing + max(0, int(extra_copies or 0))
            if to_create == 0:
                conn.commit()
                return True, 0

            QRService.create_copies_in_tx(cursor, book_id, to_create, status="AVAILABLE")
            if extra_copies > 0:
                QRService.sync_book_stock_from_copies(cursor, book_id)
            conn.commit()
            return True, to_create

    @staticmethod
    def bulk_generate_missing_copies(config_class=None):
        """Idempotently generate missing book_copies for all books in the catalogue."""
        created_total = 0
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, conn):
            cursor.execute("SELECT id, total_copies FROM books ORDER BY id ASC FOR UPDATE")
            books = cursor.fetchall()
            for b in books:
                b_id = b["id"]
                total_c = max(0, int(b["total_copies"] or 0))
                cursor.execute("SELECT COUNT(*) AS cnt FROM book_copies WHERE book_id = %s", (b_id,))
                existing = int(cursor.fetchone()["cnt"] or 0)
                if existing < total_c:
                    QRService.create_copies_in_tx(cursor, b_id, total_c - existing, status="AVAILABLE")
                    created_total += (total_c - existing)
            conn.commit()
        return created_total

    @staticmethod
    def update_copy_status(copy_id: int, new_status: str, condition_notes: str = "", config_class=None):
        """Update physical copy status (AVAILABLE, LOST, DAMAGED) and synchronize book counts."""
        clean_status = (new_status or "").strip().upper()
        if clean_status not in ("AVAILABLE", "LOST", "DAMAGED"):
            return False, "Status can only be set to AVAILABLE, LOST, or DAMAGED."

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, conn):
            cursor.execute("SELECT * FROM book_copies WHERE id = %s FOR UPDATE", (copy_id,))
            copy = cursor.fetchone()
            if not copy:
                conn.rollback()
                return False, "Physical book copy not found."

            if copy["status"] == "ISSUED":
                conn.rollback()
                return False, "Cannot change status of an actively issued copy. Process its return first."

            cursor.execute(
                "UPDATE book_copies SET status = %s, condition_notes = %s WHERE id = %s",
                (clean_status, (condition_notes or "").strip()[:255], copy_id),
            )
            QRService.sync_book_stock_from_copies(cursor, copy["book_id"])
            conn.commit()
            return True, f"Copy {copy['copy_code']} status updated to {clean_status}."

    @staticmethod
    def get_copies_for_book(book_id: int, config_class=None):
        """Fetch all physical copies for a book alongside any active loan info."""
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(
                """
                SELECT bc.*,
                       l.id AS active_loan_id,
                       s.student_code AS borrower_code,
                       s.full_name AS borrower_name,
                       l.due_date AS active_due_date
                FROM book_copies bc
                LEFT JOIN loans l ON l.copy_id = bc.id AND l.status = 'ACTIVE'
                LEFT JOIN students s ON l.student_id = s.id
                WHERE bc.book_id = %s
                ORDER BY bc.id ASC
                """,
                (book_id,),
            )
            return cursor.fetchall()

    @staticmethod
    def get_all_copies_paginated(book_id=None, department=None, status=None, search=None, limit=30, offset=0, config_class=None):
        """Paginated physical copy inventory for QR management & printable label sheets."""
        base_from = """
            FROM book_copies bc
            JOIN books b ON bc.book_id = b.id
            LEFT JOIN loans l ON l.copy_id = bc.id AND l.status = 'ACTIVE'
            LEFT JOIN students s ON l.student_id = s.id
            WHERE 1=1
        """
        params = []
        if book_id:
            base_from += " AND bc.book_id = %s"
            params.append(int(book_id))
        if department and department.strip():
            base_from += " AND b.department = %s"
            params.append(department.strip())
        if status and status.strip().upper() in QRService.VALID_STATUSES:
            base_from += " AND bc.status = %s"
            params.append(status.strip().upper())
        if search and search.strip():
            pat = f"%{search.strip()}%"
            base_from += " AND (bc.copy_code LIKE %s OR bc.qr_token LIKE %s OR b.title LIKE %s OR b.isbn LIKE %s)"
            params.extend([pat, pat, pat, pat])

        count_q = f"SELECT COUNT(*) AS total {base_from}"
        data_q = f"""
            SELECT bc.*, b.title, b.author, b.department, b.shelf_location, b.isbn,
                   b.available_copies, b.total_copies,
                   l.id AS active_loan_id, s.student_code AS borrower_code, s.full_name AS borrower_name
            {base_from}
            ORDER BY bc.book_id ASC, bc.id ASC
            LIMIT %s OFFSET %s
        """
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(count_q, tuple(params))
            total = cursor.fetchone()["total"]
            cursor.execute(data_q, tuple(params + [limit, offset]))
            return cursor.fetchall(), total

    @staticmethod
    def lookup_by_token_or_code(token_or_code: str, include_borrower: bool = False, config_class=None):
        """
        Lookup a physical book copy by QR token, scanned URL containing token, or copy_code.
        Strips borrower PII when include_borrower=False (e.g., student scan).
        """
        raw = (token_or_code or "").strip()
        if not raw:
            return None

        # Support scanning full URL like https://.../qr/view/<token>
        if "/qr/view/" in raw:
            raw = raw.rstrip("/").split("/qr/view/")[-1].split("?")[0].strip()

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(
                """
                SELECT bc.*,
                       b.title, b.author, b.publisher, b.category, b.department,
                       b.shelf_location, b.isbn, b.available_copies, b.total_copies, b.is_active AS book_active,
                       l.id AS active_loan_id, l.due_date AS active_due_date,
                       s.student_code AS borrower_code, s.full_name AS borrower_name
                FROM book_copies bc
                JOIN books b ON bc.book_id = b.id
                LEFT JOIN loans l ON l.copy_id = bc.id AND l.status = 'ACTIVE'
                LEFT JOIN students s ON l.student_id = s.id
                WHERE bc.qr_token = %s OR UPPER(bc.copy_code) = %s
                LIMIT 1
                """,
                (raw, raw.upper()),
            )
            row = cursor.fetchone()
            if not row:
                return None

            if not include_borrower:
                row.pop("active_loan_id", None)
                row.pop("active_due_date", None)
                row.pop("borrower_code", None)
                row.pop("borrower_name", None)
            return row
