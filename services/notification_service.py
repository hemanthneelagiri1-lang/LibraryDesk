from database.connection import get_db_cursor


class NotificationService:
    """Manages persistent per-student in-app notifications and unread counts."""

    @staticmethod
    def create_notification(
        student_id: int,
        category: str,
        title: str,
        message: str,
        link_url: str = None,
        dedup_key: str = None,
        config_class=None,
    ):
        """Insert a student notification, ignoring duplicates when dedup_key is provided."""
        with get_db_cursor(commit=True, dictionary=True, config_class=config_class) as (cursor, _):
            if dedup_key:
                cursor.execute(
                    """
                    INSERT IGNORE INTO notifications
                        (student_id, category, title, message, link_url, is_read, dedup_key)
                    VALUES (%s, %s, %s, %s, %s, 0, %s)
                    """,
                    (student_id, category[:40], title[:180], message, link_url, dedup_key[:120]),
                )
            else:
                cursor.execute(
                    """
                    INSERT INTO notifications
                        (student_id, category, title, message, link_url, is_read)
                    VALUES (%s, %s, %s, %s, %s, 0)
                    """,
                    (student_id, category[:40], title[:180], message, link_url),
                )
            return cursor.lastrowid

    @staticmethod
    def broadcast_announcement(title: str, message: str, link_url: str = "/student/dashboard", dedup_prefix: str = None, config_class=None):
        """Create a persistent notification for every active student."""
        with get_db_cursor(commit=True, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute("SELECT id, email, full_name FROM students WHERE is_active = 1")
            students = cursor.fetchall()
            for stu in students:
                d_key = f"{dedup_prefix}_{stu['id']}" if dedup_prefix else None
                cursor.execute(
                    """
                    INSERT IGNORE INTO notifications
                        (student_id, category, title, message, link_url, is_read, dedup_key)
                    VALUES (%s, 'ANNOUNCEMENT', %s, %s, %s, 0, %s)
                    """,
                    (stu["id"], title[:180], message, link_url, d_key),
                )
            return students

    @staticmethod
    def get_unread_count(student_id: int, config_class=None) -> int:
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(
                "SELECT COUNT(*) AS cnt FROM notifications WHERE student_id = %s AND is_read = 0",
                (student_id,),
            )
            row = cursor.fetchone()
            return int(row["cnt"] or 0) if row else 0

    @staticmethod
    def get_bell_summary(student_id: int, limit: int = 5, config_class=None):
        """Return (unread_count, recent_notifications) using a single pooled database connection."""
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(
                "SELECT COUNT(*) AS cnt FROM notifications WHERE student_id = %s AND is_read = 0",
                (student_id,),
            )
            row = cursor.fetchone()
            unread = int(row["cnt"] or 0) if row else 0
            cursor.execute(
                """
                SELECT * FROM notifications
                WHERE student_id = %s
                ORDER BY is_read ASC, created_at DESC, id DESC
                LIMIT %s
                """,
                (student_id, limit),
            )
            recent = cursor.fetchall()
            return unread, recent

    @staticmethod
    def get_recent_preview(student_id: int, limit: int = 5, config_class=None):
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(
                """
                SELECT * FROM notifications
                WHERE student_id = %s
                ORDER BY is_read ASC, created_at DESC, id DESC
                LIMIT %s
                """,
                (student_id, limit),
            )
            return cursor.fetchall()

    @staticmethod
    def get_student_notifications(student_id: int, unread_only: bool = False, limit: int = 20, offset: int = 0, config_class=None):
        where = "WHERE student_id = %s"
        params = [student_id]
        if unread_only:
            where += " AND is_read = 0"

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(f"SELECT COUNT(*) AS total FROM notifications {where}", tuple(params))
            total = int(cursor.fetchone()["total"] or 0)
            cursor.execute(
                f"""
                SELECT * FROM notifications
                {where}
                ORDER BY created_at DESC, id DESC
                LIMIT %s OFFSET %s
                """,
                tuple(params + [limit, offset]),
            )
            return cursor.fetchall(), total

    @staticmethod
    def mark_as_read(notification_id: int, student_id: int, config_class=None) -> bool:
        """Mark a single notification as read only if owned by `student_id`."""
        with get_db_cursor(commit=True, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(
                "UPDATE notifications SET is_read = 1 WHERE id = %s AND student_id = %s",
                (notification_id, student_id),
            )
            return cursor.rowcount > 0

    @staticmethod
    def mark_all_as_read(student_id: int, config_class=None) -> int:
        with get_db_cursor(commit=True, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(
                "UPDATE notifications SET is_read = 1 WHERE student_id = %s AND is_read = 0",
                (student_id,),
            )
            return cursor.rowcount
