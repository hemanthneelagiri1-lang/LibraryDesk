import os
import logging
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

    # Ensure target database exists before connecting to it
    import mysql.connector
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
