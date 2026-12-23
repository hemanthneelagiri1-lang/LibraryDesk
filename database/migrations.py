import os
import logging
import secrets
from database.connection import get_db_connection
from config import Config

logger = logging.getLogger(__name__)


def _column_exists(cursor, db_name, table_name, column_name):
    cursor.execute(
        """
        SELECT COUNT(*) AS cnt
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND COLUMN_NAME = %s
        """,
        (db_name, table_name, column_name),
    )
    row = cursor.fetchone()
    cnt = row["cnt"] if isinstance(row, dict) else row[0]
    return cnt > 0


def _index_exists(cursor, db_name, table_name, index_name):
    cursor.execute(
        """
        SELECT COUNT(*) AS cnt
        FROM INFORMATION_SCHEMA.STATISTICS
        WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND INDEX_NAME = %s
        """,
        (db_name, table_name, index_name),
    )
    row = cursor.fetchone()
    cnt = row["cnt"] if isinstance(row, dict) else row[0]
    return cnt > 0


def _table_exists(cursor, db_name, table_name):
    cursor.execute(
        """
        SELECT COUNT(*) AS cnt
        FROM INFORMATION_SCHEMA.TABLES
        WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s
        """,
        (db_name, table_name),
    )
    row = cursor.fetchone()
    cnt = row["cnt"] if isinstance(row, dict) else row[0]
    return cnt > 0


def ensure_base_schema(cursor):
    """Apply CREATE TABLE IF NOT EXISTS statements from schema.sql safely."""
    schema_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "schema.sql")
    with open(schema_path, "r", encoding="utf-8") as f:
        sql_text = f.read()

    # Split by semicolon and execute only CREATE TABLE statements
    statements = [s.strip() for s in sql_text.split(";") if s.strip()]
    for stmt in statements:
        upper = stmt.upper()
        # Strip leading comments to inspect the actual SQL command
        lines = [ln for ln in stmt.splitlines() if not ln.strip().startswith("--")]
        cleaned = "\n".join(lines).strip()
        if not cleaned:
            continue
        cleaned_upper = cleaned.upper()
        if cleaned_upper.startswith("CREATE TABLE"):
            cursor.execute(cleaned)


def run_migrations(config_class=None):
    """
    Idempotent, non-destructive database migration runner.
    Preserves all existing records and never drops tables or databases.
    """
    cfg = config_class or Config
    db_name = cfg.DB_NAME

    # Ensure target database exists before connecting (graceful fallback on managed DB grants)
    import mysql.connector
    try:
        root_conn = mysql.connector.connect(
            host=cfg.DB_HOST,
            port=cfg.DB_PORT,
            user=cfg.DB_USER,
            password=cfg.DB_PASSWORD,
            charset="utf8mb4",
            autocommit=True,
        )
        try:
            r_cur = root_conn.cursor()
            r_cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
            r_cur.close()
        finally:
            root_conn.close()
    except mysql.connector.Error as exc:
        logger.warning(f"Skipping CREATE DATABASE check (relying on existing '{db_name}'): {exc}")

    conn = get_db_connection(cfg)
    cursor = conn.cursor(dictionary=True)
    applied = []
    try:
        ensure_base_schema(cursor)
        conn.commit()

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                id INT AUTO_INCREMENT PRIMARY KEY,
                version VARCHAR(80) NOT NULL UNIQUE,
                description VARCHAR(255) NOT NULL,
                applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            """
        )
        conn.commit()

        def is_applied(version):
            cursor.execute("SELECT 1 FROM schema_migrations WHERE version = %s", (version,))
            return cursor.fetchone() is not None

        def record_applied(version, description):
            cursor.execute(
                "INSERT IGNORE INTO schema_migrations (version, description) VALUES (%s, %s)",
                (version, description),
            )
            conn.commit()
            applied.append(version)

        # Migration 001: Student authentication columns
        v1 = "001_student_auth_columns"
        if not is_applied(v1):
            if not _column_exists(cursor, db_name, "students", "password_hash"):
                cursor.execute("ALTER TABLE students ADD COLUMN password_hash VARCHAR(255) NULL AFTER year_of_study")
            if not _index_exists(cursor, db_name, "students", "idx_students_email"):
                cursor.execute("ALTER TABLE students ADD INDEX idx_students_email (email)")
            conn.commit()
            record_applied(v1, "Add password_hash column and email index to students table")

        # Migration 002: Student profile image column
        v2 = "002_student_profile_image"
        if not is_applied(v2):
            if not _column_exists(cursor, db_name, "students", "profile_image"):
                cursor.execute("ALTER TABLE students ADD COLUMN profile_image VARCHAR(255) NULL AFTER password_hash")
            conn.commit()
            record_applied(v2, "Add profile_image column to students table")

        # Migration 003: Book reservations & FIFO queue table
        v3 = "003_book_reservations"
        if not is_applied(v3):
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS reservations (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    student_id INT NOT NULL,
                    book_id INT NOT NULL,
                    status ENUM('QUEUED', 'READY_FOR_PICKUP', 'FULFILLED', 'CANCELLED', 'EXPIRED') NOT NULL DEFAULT 'QUEUED',
                    reserved_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    allocated_at TIMESTAMP NULL,
                    expires_at DATETIME NULL,
                    fulfilled_at TIMESTAMP NULL,
                    cancelled_at TIMESTAMP NULL,
                    CONSTRAINT fk_res_student FOREIGN KEY (student_id) REFERENCES students(id) ON UPDATE CASCADE ON DELETE CASCADE,
                    CONSTRAINT fk_res_book FOREIGN KEY (book_id) REFERENCES books(id) ON UPDATE CASCADE ON DELETE CASCADE,
                    INDEX idx_res_book_queue (book_id, status, reserved_at, id),
                    INDEX idx_res_student_status (student_id, status),
                    INDEX idx_res_expiry (status, expires_at)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            conn.commit()
            record_applied(v3, "Create reservations table for advance reservations and FIFO queue")

        # Migration 004: Book department & cover_image columns
        v4 = "004_book_department_and_cover"
        if not is_applied(v4):
            if not _column_exists(cursor, db_name, "books", "department"):
                cursor.execute("ALTER TABLE books ADD COLUMN department VARCHAR(50) NULL AFTER category")
            if not _index_exists(cursor, db_name, "books", "idx_books_department"):
                cursor.execute("ALTER TABLE books ADD INDEX idx_books_department (department)")
            if not _column_exists(cursor, db_name, "books", "cover_image"):
                cursor.execute("ALTER TABLE books ADD COLUMN cover_image VARCHAR(255) NULL AFTER description")
            conn.commit()
            record_applied(v4, "Add department and cover_image columns to books table")

        # Migration 005: Performance indexes for circulation and department queries
        v5 = "005_performance_indexes"
        if not is_applied(v5):
            if not _index_exists(cursor, db_name, "loans", "idx_loans_status_due"):
                cursor.execute("ALTER TABLE loans ADD INDEX idx_loans_status_due (status, due_date)")
            if not _index_exists(cursor, db_name, "books", "idx_books_dept_active"):
                cursor.execute("ALTER TABLE books ADD INDEX idx_books_dept_active (department, is_active)")
            conn.commit()
            record_applied(v5, "Add composite indexes for loan status/due_date and book department/is_active")

        # Migration 006: Physical book_copies table, loans.copy_id, and safe copy backfill
        v6 = "006_book_copies_qr"
        if not is_applied(v6):
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS book_copies (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    book_id INT NOT NULL,
                    copy_code VARCHAR(50) NOT NULL UNIQUE,
                    qr_token VARCHAR(64) NOT NULL UNIQUE,
                    status ENUM('AVAILABLE', 'ISSUED', 'LOST', 'DAMAGED') NOT NULL DEFAULT 'AVAILABLE',
                    condition_notes VARCHAR(255) NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    CONSTRAINT fk_copies_book FOREIGN KEY (book_id) REFERENCES books(id) ON UPDATE CASCADE ON DELETE CASCADE,
                    INDEX idx_copies_book_status (book_id, status),
                    INDEX idx_copies_token (qr_token)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            if not _column_exists(cursor, db_name, "loans", "copy_id"):
                cursor.execute("ALTER TABLE loans ADD COLUMN copy_id INT NULL AFTER book_id")
                cursor.execute(
                    "ALTER TABLE loans ADD CONSTRAINT fk_loans_copy FOREIGN KEY (copy_id) REFERENCES book_copies(id) ON UPDATE CASCADE ON DELETE SET NULL"
                )
                cursor.execute("ALTER TABLE loans ADD INDEX idx_loans_copy (copy_id)")

            # Safely backfill missing physical copies for existing books without duplicating
            cursor.execute("SELECT id, total_copies, available_copies FROM books ORDER BY id ASC")
            all_books = cursor.fetchall()
            for b in all_books:
                b_id = b["id"]
                total_c = max(0, int(b["total_copies"] or 0))
                cursor.execute("SELECT id, status FROM book_copies WHERE book_id = %s ORDER BY id ASC", (b_id,))
                existing_copies = cursor.fetchall()
                existing_count = len(existing_copies)

                cursor.execute(
                    "SELECT id FROM loans WHERE book_id = %s AND status = 'ACTIVE' AND copy_id IS NULL ORDER BY id ASC",
                    (b_id,),
                )
                unlinked_active_loans = cursor.fetchall()

                cursor.execute(
                    "SELECT COUNT(*) AS cnt FROM loans WHERE book_id = %s AND status = 'ACTIVE'",
                    (b_id,),
                )
                total_active_loans = int(cursor.fetchone()["cnt"] or 0)
                already_issued = sum(1 for c in existing_copies if c["status"] == "ISSUED")
                needed_issued = max(0, total_active_loans - already_issued)

                new_issued_ids = []
                for idx in range(existing_count + 1, total_c + 1):
                    c_code = f"LD-B{b_id:05d}-C{idx:03d}"
                    token = secrets.token_urlsafe(16)
                    c_status = "ISSUED" if len(new_issued_ids) < needed_issued else "AVAILABLE"
                    cursor.execute(
                        """
                        INSERT INTO book_copies (book_id, copy_code, qr_token, status)
                        VALUES (%s, %s, %s, %s)
                        """,
                        (b_id, c_code, token, c_status),
                    )
                    if c_status == "ISSUED":
                        new_issued_ids.append(cursor.lastrowid)

                # Link unlinked active loans to issued copies
                for loan_row, copy_id in zip(unlinked_active_loans, new_issued_ids):
                    cursor.execute("UPDATE loans SET copy_id = %s WHERE id = %s", (copy_id, loan_row["id"]))

            conn.commit()
            record_applied(v6, "Create book_copies table, loans.copy_id, and backfill physical copies safely")

        # Migration 007: Student Notification Centre table
        v7 = "007_student_notifications"
        if not is_applied(v7):
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS notifications (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    student_id INT NOT NULL,
                    category VARCHAR(40) NOT NULL,
                    title VARCHAR(180) NOT NULL,
                    message TEXT NOT NULL,
                    link_url VARCHAR(255) NULL,
                    is_read TINYINT(1) NOT NULL DEFAULT 0,
                    dedup_key VARCHAR(120) NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    CONSTRAINT fk_notif_student FOREIGN KEY (student_id) REFERENCES students(id) ON UPDATE CASCADE ON DELETE CASCADE,
                    INDEX idx_notif_student_read (student_id, is_read, created_at),
                    UNIQUE INDEX uq_notif_student_dedup (student_id, dedup_key)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            conn.commit()
            record_applied(v7, "Create student notifications table")

        # Migration 008: Email Notification Preferences & Delivery Logs
        v8 = "008_email_notifications_and_prefs"
        if not is_applied(v8):
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS notification_preferences (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    category VARCHAR(40) NOT NULL UNIQUE,
                    label VARCHAR(120) NOT NULL,
                    description VARCHAR(255) NOT NULL,
                    is_enabled TINYINT(1) NOT NULL DEFAULT 1,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            default_prefs = [
                ("ISSUE", "Book Issued", "Confirmation when a book is issued to a student"),
                ("DUE_SOON", "Upcoming Due Date", "Reminder 2 days before a borrowed book is due"),
                ("OVERDUE", "Overdue Book Alert", "Alert when a borrowed book passes its due date"),
                ("FINE", "Fine Assessment & Payment", "Notices for accrued fines and payment receipts"),
                ("RESERVATION", "Reservation Updates", "Confirmation, pickup availability, and expiry warnings"),
                ("RETURN", "Book Returned", "Confirmation when a borrowed book is returned"),
                ("ANNOUNCEMENT", "Library Announcements", "Important institutional notices from library staff"),
            ]
            for cat, lbl, desc in default_prefs:
                cursor.execute(
                    """
                    INSERT IGNORE INTO notification_preferences (category, label, description, is_enabled)
                    VALUES (%s, %s, %s, 1)
                    """,
                    (cat, lbl, desc),
                )

            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS email_logs (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    recipient_email VARCHAR(150) NOT NULL,
                    student_id INT NULL,
                    category VARCHAR(40) NOT NULL,
                    subject VARCHAR(255) NOT NULL,
                    status ENUM('SENT', 'SKIPPED', 'FAILED') NOT NULL,
                    error_message TEXT NULL,
                    dedup_key VARCHAR(120) NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    CONSTRAINT fk_email_student FOREIGN KEY (student_id) REFERENCES students(id) ON UPDATE CASCADE ON DELETE SET NULL,
                    INDEX idx_email_logs_cat_date (category, created_at),
                    UNIQUE INDEX uq_email_dedup (recipient_email, dedup_key)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            conn.commit()
            record_applied(v8, "Create notification_preferences and email_logs tables")

        # Migration 009: Digital Library PDF Resources
        v9 = "009_digital_resources"
        if not is_applied(v9):
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS digital_resources (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    title VARCHAR(255) NOT NULL,
                    description TEXT NULL,
                    department VARCHAR(50) NOT NULL,
                    subject VARCHAR(120) NOT NULL,
                    category VARCHAR(100) NOT NULL,
                    semester VARCHAR(30) NULL,
                    stored_filename VARCHAR(255) NOT NULL UNIQUE,
                    original_filename VARCHAR(255) NOT NULL,
                    file_size_bytes BIGINT NOT NULL DEFAULT 0,
                    is_active TINYINT(1) NOT NULL DEFAULT 1,
                    uploaded_by INT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    CONSTRAINT fk_digres_uploader FOREIGN KEY (uploaded_by) REFERENCES users(id) ON UPDATE CASCADE ON DELETE SET NULL,
                    INDEX idx_digres_dept_active (department, is_active),
                    INDEX idx_digres_cat (category)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            conn.commit()
            record_applied(v9, "Create digital_resources table for PDF learning materials")

        # Migration 010: Admin Activity Logs
        v10 = "010_admin_activity_logs"
        if not is_applied(v10):
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS admin_activity_logs (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    actor_user_id INT NULL,
                    actor_username VARCHAR(80) NOT NULL,
                    actor_role VARCHAR(50) NOT NULL,
                    action VARCHAR(80) NOT NULL,
                    target_type VARCHAR(60) NULL,
                    target_id VARCHAR(60) NULL,
                    summary VARCHAR(255) NOT NULL,
                    metadata_json TEXT NULL,
                    ip_address VARCHAR(64) NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    CONSTRAINT fk_actlog_user FOREIGN KEY (actor_user_id) REFERENCES users(id) ON UPDATE CASCADE ON DELETE SET NULL,
                    INDEX idx_actlog_action_date (action, created_at),
                    INDEX idx_actlog_actor_date (actor_user_id, created_at),
                    INDEX idx_actlog_created (created_at)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            conn.commit()
            record_applied(v10, "Create immutable admin_activity_logs table")

        # Migration 011: QR Mobile Device Pairing tables & justified performance indexes
        v11 = "011_qr_mobile_pairing_and_indexes"
        if not is_applied(v11):
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS device_pairing_sessions (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    account_type ENUM('staff', 'student') NOT NULL,
                    account_id INT NOT NULL,
                    token_hash CHAR(64) NOT NULL UNIQUE,
                    status ENUM('PENDING', 'CONFIRMED', 'CANCELLED', 'EXPIRED') NOT NULL DEFAULT 'PENDING',
                    device_label VARCHAR(120) NULL,
                    created_ip VARCHAR(64) NULL,
                    expires_at DATETIME NOT NULL,
                    confirmed_at DATETIME NULL,
                    cancelled_at DATETIME NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    INDEX idx_pair_account_status (account_type, account_id, status),
                    INDEX idx_pair_expires (expires_at)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS connected_devices (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    account_type ENUM('staff', 'student') NOT NULL,
                    account_id INT NOT NULL,
                    device_label VARCHAR(120) NOT NULL,
                    user_agent_summary VARCHAR(200) NULL,
                    paired_ip VARCHAR(64) NULL,
                    is_revoked TINYINT(1) NOT NULL DEFAULT 0,
                    paired_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    last_seen_at TIMESTAMP NULL,
                    revoked_at DATETIME NULL,
                    INDEX idx_devices_account_active (account_type, account_id, is_revoked, paired_at)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            if not _index_exists(cursor, db_name, "students", "idx_students_active_created"):
                cursor.execute("ALTER TABLE students ADD INDEX idx_students_active_created (is_active, created_at)")
            if not _index_exists(cursor, db_name, "loans", "idx_loans_student_status"):
                cursor.execute("ALTER TABLE loans ADD INDEX idx_loans_student_status (student_id, status)")
            if not _index_exists(cursor, db_name, "reservations", "idx_res_student_book_status"):
                cursor.execute("ALTER TABLE reservations ADD INDEX idx_res_student_book_status (student_id, book_id, status)")
            conn.commit()
            record_applied(v11, "Create device_pairing_sessions, connected_devices tables and query indexes")

        return applied
    except Exception as e:
        conn.rollback()
        logger.error(f"Migration failed: {e}")
        raise
    finally:
        cursor.close()
        conn.close()


if __name__ == "__main__":
    migrated = run_migrations()
    print("Applied migrations:", migrated if migrated else "Already up to date.")
