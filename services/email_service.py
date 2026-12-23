import logging
import smtplib
import threading
from datetime import date
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from html import escape
from config import Config
from database.connection import get_db_cursor
from services.notification_service import NotificationService

logger = logging.getLogger(__name__)


class EmailService:
    """Configurable, non-blocking SMTP email service with deduplication, preferences, and audit logs."""

    @staticmethod
    def get_preferences(config_class=None):
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute("SELECT * FROM notification_preferences ORDER BY id ASC")
            return cursor.fetchall()

    @staticmethod
    def update_preference(category: str, is_enabled: bool, config_class=None):
        with get_db_cursor(commit=True, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(
                "UPDATE notification_preferences SET is_enabled = %s WHERE category = %s",
                (1 if is_enabled else 0, category),
            )
            return cursor.rowcount > 0

    @staticmethod
    def is_category_enabled(category: str, config_class=None) -> bool:
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(
                "SELECT is_enabled FROM notification_preferences WHERE category = %s LIMIT 1",
                (category,),
            )
            row = cursor.fetchone()
            if not row:
                return True
            return bool(row["is_enabled"])

    @staticmethod
    def get_email_logs(limit: int = 30, offset: int = 0, status: str = None, category: str = None, config_class=None):
        where = "WHERE 1=1"
        params = []
        if status and status in ("SENT", "SKIPPED", "FAILED"):
            where += " AND e.status = %s"
            params.append(status)
        if category and category.strip():
            where += " AND e.category = %s"
            params.append(category.strip())

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(f"SELECT COUNT(*) AS total FROM email_logs e {where}", tuple(params))
            total = int(cursor.fetchone()["total"] or 0)
            cursor.execute(
                f"""
                SELECT e.*, s.student_code, s.full_name AS student_name
                FROM email_logs e
                LEFT JOIN students s ON e.student_id = s.id
                {where}
                ORDER BY e.created_at DESC, e.id DESC
                LIMIT %s OFFSET %s
                """,
                tuple(params + [limit, offset]),
            )
            return cursor.fetchall(), total

    @staticmethod
    def _render_html_email(title: str, body_text: str, category: str, action_url: str = None) -> str:
        safe_title = escape(title)
        safe_body = "<br>".join(escape(line) for line in body_text.splitlines())
        safe_cat = escape(category)
        cta = ""
        if action_url:
            cta = (
                f'<p style="margin-top:20px;">'
                f'<a href="{escape(action_url)}" style="display:inline-block;padding:10px 18px;'
                f'background:#92ACFF;color:#0E0929;text-decoration:none;border-radius:8px;font-weight:700;">'
                f'Open in LibraryDesk</a></p>'
            )
        return f"""<!DOCTYPE html>
<html>
<body style="margin:0;padding:24px;background:#F8FAFC;font-family:Inter,Arial,sans-serif;color:#0E0929;">
  <div style="max-width:560px;margin:0 auto;background:#FFFFFF;border-radius:16px;overflow:hidden;border:1px solid #E2E8F0;">
    <div style="background:#0E0929;padding:20px 24px;color:#FFFFFF;">
      <div style="font-size:12px;letter-spacing:0.08em;text-transform:uppercase;color:#92ACFF;">LibraryDesk Notification &bull; {safe_cat}</div>
      <h2 style="margin:6px 0 0;font-size:20px;color:#FFFFFF;">{safe_title}</h2>
    </div>
    <div style="padding:24px;font-size:14px;line-height:1.65;color:#475569;">
      <p style="margin:0;">{safe_body}</p>
      {cta}
    </div>
    <div style="padding:14px 24px;background:#EEF3FF;font-size:12px;color:#0E0929;">
      LibraryDesk — College Library Management System. Automated institutional alert.
    </div>
  </div>
</body>
</html>"""

    @staticmethod
    def _log_email(recipient_email, student_id, category, subject, status, error_message=None, dedup_key=None, config_class=None):
        try:
            with get_db_cursor(commit=True, dictionary=True, config_class=config_class) as (cursor, _):
                cursor.execute(
                    """
                    INSERT IGNORE INTO email_logs
                        (recipient_email, student_id, category, subject, status, error_message, dedup_key)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        recipient_email[:150],
                        student_id,
                        category[:40],
                        subject[:255],
                        status,
                        error_message,
                        dedup_key[:120] if dedup_key else None,
                    ),
                )
        except Exception as exc:
            logger.warning(f"Failed to record email_log: {exc}")

    @staticmethod
    def _deliver_sync(recipient_email, student_id, category, subject, title, body_text, action_url, dedup_key, config_class=None):
        cfg = config_class or Config

        # Deduplicate already-sent emails
        if dedup_key:
            try:
                with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
                    cursor.execute(
                        "SELECT id FROM email_logs WHERE recipient_email = %s AND dedup_key = %s AND status = 'SENT' LIMIT 1",
                        (recipient_email, dedup_key[:120]),
                    )
                    if cursor.fetchone():
                        return "DUPLICATE_SKIPPED"
            except Exception:
                pass

        if not EmailService.is_category_enabled(category, config_class=config_class):
            EmailService._log_email(
                recipient_email, student_id, category, subject, "SKIPPED",
                "Notification category disabled by administrator.", dedup_key, config_class=config_class,
            )
            return "SKIPPED"

        if not getattr(cfg, "MAIL_ENABLED", False) or not getattr(cfg, "SMTP_HOST", ""):
            EmailService._log_email(
                recipient_email, student_id, category, subject, "SKIPPED",
                "SMTP delivery is disabled (MAIL_ENABLED=0).", dedup_key, config_class=config_class,
            )
            return "SKIPPED"

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = f"{cfg.MAIL_FROM_NAME} <{cfg.MAIL_FROM_EMAIL}>"
        msg["To"] = recipient_email
        msg.attach(MIMEText(body_text, "plain", "utf-8"))
        msg.attach(MIMEText(EmailService._render_html_email(title, body_text, category, action_url), "html", "utf-8"))

        try:
            with smtplib.SMTP(cfg.SMTP_HOST, int(cfg.SMTP_PORT), timeout=10) as server:
                if getattr(cfg, "SMTP_USE_TLS", True):
                    server.starttls()
                if getattr(cfg, "SMTP_USERNAME", "") and getattr(cfg, "SMTP_PASSWORD", ""):
                    server.login(cfg.SMTP_USERNAME, cfg.SMTP_PASSWORD)
                server.sendmail(cfg.MAIL_FROM_EMAIL, [recipient_email], msg.as_string())

            EmailService._log_email(
                recipient_email, student_id, category, subject, "SENT",
                None, dedup_key, config_class=config_class,
            )
            return "SENT"
        except Exception as exc:
            logger.warning(f"Email delivery failed to {recipient_email} ({category}): {exc}")
            EmailService._log_email(
                recipient_email, student_id, category, subject, "FAILED",
                str(exc)[:500], dedup_key, config_class=config_class,
            )
            return "FAILED"

    @staticmethod
    def send_notification_email(
        recipient_email: str,
        category: str,
        subject: str,
        title: str,
        body_text: str,
        action_url: str = None,
        student_id: int = None,
        dedup_key: str = None,
        async_send: bool = True,
        config_class=None,
    ):
        """Send an email safely (asynchronously when enabled, synchronous in tests/sweeps)."""
        if not recipient_email:
            return "SKIPPED"
        cfg = config_class or Config
        if not getattr(cfg, "MAIL_ENABLED", False) or not getattr(cfg, "SMTP_HOST", ""):
            EmailService._log_email(
                recipient_email, student_id, category, subject, "SKIPPED",
                "SMTP delivery is disabled (MAIL_ENABLED=0).", dedup_key, config_class=config_class,
            )
            return "SKIPPED"
        if async_send and not getattr(cfg, "TESTING", False):
            t = threading.Thread(
                target=EmailService._deliver_sync,
                args=(recipient_email, student_id, category, subject, title, body_text, action_url, dedup_key, config_class),
                daemon=True,
            )
            t.start()
            return "QUEUED_ASYNC"
        return EmailService._deliver_sync(
            recipient_email, student_id, category, subject, title, body_text, action_url, dedup_key, config_class
        )

    @staticmethod
    def notify_student_event(
        student_id: int,
        category: str,
        title: str,
        message: str,
        link_url: str = "/student/dashboard",
        dedup_key: str = None,
        email_subject: str = None,
        async_send: bool = True,
        config_class=None,
    ):
        """Create persistent in-app notification and attempt non-blocking email delivery."""
        try:
            NotificationService.create_notification(
                student_id=student_id,
                category=category,
                title=title,
                message=message,
                link_url=link_url,
                dedup_key=dedup_key,
                config_class=config_class,
            )
            with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
                cursor.execute("SELECT email FROM students WHERE id = %s LIMIT 1", (student_id,))
                stu = cursor.fetchone()
            if stu and stu.get("email"):
                EmailService.send_notification_email(
                    recipient_email=stu["email"],
                    category=category,
                    subject=email_subject or f"LibraryDesk: {title}",
                    title=title,
                    body_text=message,
                    action_url=link_url,
                    student_id=student_id,
                    dedup_key=dedup_key,
                    async_send=async_send,
                    config_class=config_class,
                )
        except Exception as exc:
            logger.warning(f"notify_student_event failed softly for student {student_id}: {exc}")

    @staticmethod
    def run_due_and_overdue_sweep(config_class=None):
        """Send deduplicated daily reminders for due-soon loans, overdue loans, and expiring pickup holds."""
        today_str = date.today().isoformat()
        sent_count = 0
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            # Loans due within 2 days
            cursor.execute(
                """
                SELECT l.id, l.student_id, l.due_date, b.title AS book_title
                FROM loans l
                JOIN books b ON l.book_id = b.id
                WHERE l.status = 'ACTIVE'
                  AND l.due_date BETWEEN CURRENT_DATE() AND DATE_ADD(CURRENT_DATE(), INTERVAL 2 DAY)
                """
            )
            due_soon = cursor.fetchall()

            # Overdue active loans
            cursor.execute(
                """
                SELECT l.id, l.student_id, l.due_date,
                       DATEDIFF(CURRENT_DATE(), l.due_date) AS overdue_days,
                       b.title AS book_title
                FROM loans l
                JOIN books b ON l.book_id = b.id
                WHERE l.status = 'ACTIVE' AND l.due_date < CURRENT_DATE()
                """
            )
            overdue = cursor.fetchall()

            # Expiring READY_FOR_PICKUP reservations within 12 hours
            cursor.execute(
                """
                SELECT r.id, r.student_id, r.expires_at, b.title AS book_title
                FROM reservations r
                JOIN books b ON r.book_id = b.id
                WHERE r.status = 'READY_FOR_PICKUP'
                  AND r.expires_at <= DATE_ADD(NOW(), INTERVAL 12 HOUR)
                  AND r.expires_at > NOW()
                """
            )
            expiring = cursor.fetchall()

        for row in due_soon:
            EmailService.notify_student_event(
                student_id=row["student_id"],
                category="DUE_SOON",
                title="Upcoming Book Due Date",
                message=f"Reminder: '{row['book_title']}' is due on {row['due_date']}. Return on time to avoid ₹2.00/day overdue fines.",
                link_url="/student/dashboard",
                dedup_key=f"due_soon_{row['id']}_{today_str}",
                async_send=False,
                config_class=config_class,
            )
            sent_count += 1

        for row in overdue:
            fine_est = int(row["overdue_days"] or 1) * 2
            EmailService.notify_student_event(
                student_id=row["student_id"],
                category="OVERDUE",
                title="Overdue Book Alert",
                message=f"'{row['book_title']}' is {row['overdue_days']} day(s) overdue (due {row['due_date']}). Estimated accrued fine: ₹{fine_est:.2f}.",
                link_url="/student/dashboard",
                dedup_key=f"overdue_{row['id']}_{today_str}",
                async_send=False,
                config_class=config_class,
            )
            sent_count += 1

        for row in expiring:
            EmailService.notify_student_event(
                student_id=row["student_id"],
                category="RESERVATION",
                title="Reservation Pickup Deadline Approaching",
                message=f"Your reserved copy of '{row['book_title']}' expires at {row['expires_at']}. Please collect it from the library desk soon.",
                link_url="/student/reservations",
                dedup_key=f"res_exp_{row['id']}_{today_str}",
                async_send=False,
                config_class=config_class,
            )
            sent_count += 1

        return sent_count
