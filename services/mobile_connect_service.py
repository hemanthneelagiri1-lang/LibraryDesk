import hashlib
import secrets
from config import Config
from database.connection import get_db_cursor
from utils.network import resolve_phone_base_url


class MobileConnectService:
    """
    Manages secure, single-use, short-lived QR phone connection tokens
    and revocable paired device records without embedding passwords or cookies.
    """

    @staticmethod
    def hash_token(raw_token: str) -> str:
        """Hash pairing token using SHA-256 before database lookup or storage."""
        return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    @staticmethod
    def resolve_connection_context(request_url_root: str = "", config_class=None, lan_override: str = None) -> dict:
        """Resolve mode, target phone-accessible base URL, and any network/security warnings."""
        return resolve_phone_base_url(
            request_url_root=request_url_root,
            config_class=config_class,
            lan_override=lan_override,
        )

    @staticmethod
    def resolve_public_base(request_url_root: str = "", config_class=None, lan_override: str = None):
        """Return a phone-accessible base URL (never localhost/127.0.0.1/0.0.0.0), or None if unavailable."""
        ctx = MobileConnectService.resolve_connection_context(
            request_url_root=request_url_root,
            config_class=config_class,
            lan_override=lan_override,
        )
        return ctx.get("base_url")

    @staticmethod
    def build_pairing_url(raw_token: str, request_url_root: str = "", config_class=None, lan_override: str = None):
        base = MobileConnectService.resolve_public_base(
            request_url_root=request_url_root,
            config_class=config_class,
            lan_override=lan_override,
        )
        if not base:
            return None
        return f"{base}/connect-phone/{raw_token}"

    @staticmethod
    def summarize_user_agent(ua: str) -> str:
        if not ua:
            return "Mobile Browser"
        clean = ua.strip()
        for label, needle in (
            ("iPhone Safari", "iPhone"),
            ("iPad Browser", "iPad"),
            ("Android Mobile", "Android"),
            ("Chrome Browser", "Chrome"),
            ("Safari Browser", "Safari"),
            ("Firefox Browser", "Firefox"),
            ("Edge Browser", "Edg"),
        ):
            if needle in clean:
                return label
        return clean[:120]

    @staticmethod
    def create_pairing_session(account_type: str, account_id: int, ip_addr: str = "", config_class=None):
        """
        Create a short-lived, single-use QR connection session bound to one account.
        Supersedes any previous PENDING pairing sessions for the same account.
        """
        if account_type not in ("staff", "student") or not account_id:
            return False, "Invalid account context for pairing."

        cfg = config_class or Config
        ttl_seconds = max(30, int(getattr(cfg, "PAIRING_TOKEN_SECONDS", 180)))
        raw_token = secrets.token_urlsafe(32)
        token_hash = MobileConnectService.hash_token(raw_token)
        clean_ip = (ip_addr or "")[:64] or None

        with get_db_cursor(commit=True, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(
                """
                UPDATE device_pairing_sessions
                SET status = 'CANCELLED', cancelled_at = NOW()
                WHERE account_type = %s AND account_id = %s AND status = 'PENDING'
                """,
                (account_type, int(account_id)),
            )
            cursor.execute(
                """
                INSERT INTO device_pairing_sessions
                    (account_type, account_id, token_hash, status, created_ip, expires_at)
                VALUES (%s, %s, %s, 'PENDING', %s, DATE_ADD(NOW(), INTERVAL %s SECOND))
                """,
                (account_type, int(account_id), token_hash, clean_ip, ttl_seconds),
            )
            pairing_id = cursor.lastrowid
            return True, {
                "pairing_id": pairing_id,
                "raw_token": raw_token,
                "expires_in": ttl_seconds,
            }

    @staticmethod
    def get_pairing_status(pairing_id: int, account_type: str, account_id: int, config_class=None):
        """Fetch live pairing session status & countdown seconds for the owning user only."""
        with get_db_cursor(commit=True, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(
                """
                UPDATE device_pairing_sessions
                SET status = 'EXPIRED'
                WHERE id = %s AND account_type = %s AND account_id = %s
                  AND status = 'PENDING' AND expires_at <= NOW()
                """,
                (pairing_id, account_type, int(account_id)),
            )
            cursor.execute(
                """
                SELECT id, status, device_label, confirmed_at, cancelled_at,
                       GREATEST(0, TIMESTAMPDIFF(SECOND, NOW(), expires_at)) AS remaining_seconds
                FROM device_pairing_sessions
                WHERE id = %s AND account_type = %s AND account_id = %s
                LIMIT 1
                """,
                (pairing_id, account_type, int(account_id)),
            )
            row = cursor.fetchone()
            if not row:
                return None
            if row["status"] == "PENDING" and int(row["remaining_seconds"] or 0) <= 0:
                row["status"] = "EXPIRED"
            return {
                "id": row["id"],
                "status": row["status"],
                "remaining_seconds": int(row["remaining_seconds"] or 0),
                "device_label": row.get("device_label") or "",
                "confirmed_at": row["confirmed_at"].isoformat() if row.get("confirmed_at") else None,
            }

    @staticmethod
    def cancel_pairing_session(pairing_id: int, account_type: str, account_id: int, config_class=None) -> bool:
        """Invalidate an active pairing QR code belonging to the owner."""
        with get_db_cursor(commit=True, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(
                """
                UPDATE device_pairing_sessions
                SET status = 'CANCELLED', cancelled_at = NOW()
                WHERE id = %s AND account_type = %s AND account_id = %s AND status = 'PENDING'
                """,
                (pairing_id, account_type, int(account_id)),
            )
            return cursor.rowcount > 0

    @staticmethod
    def inspect_pairing_token(raw_token: str, config_class=None):
        """
        Inspect token state on mobile scan without leaking raw token or secrets.
        Automatically marks expired PENDING tokens as EXPIRED.
        """
        if not raw_token or len(raw_token.strip()) < 16:
            return None
        token_hash = MobileConnectService.hash_token(raw_token.strip())
        with get_db_cursor(commit=True, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(
                """
                UPDATE device_pairing_sessions
                SET status = 'EXPIRED'
                WHERE token_hash = %s AND status = 'PENDING' AND expires_at <= NOW()
                """,
                (token_hash,),
            )
            cursor.execute(
                """
                SELECT id, account_type, account_id, status, device_label,
                       expires_at, confirmed_at,
                       GREATEST(0, TIMESTAMPDIFF(SECOND, NOW(), expires_at)) AS remaining_seconds
                FROM device_pairing_sessions
                WHERE token_hash = %s
                LIMIT 1
                """,
                (token_hash,),
            )
            return cursor.fetchone()

    @staticmethod
    def confirm_pairing(
        raw_token: str,
        actor_type: str,
        actor_id: int,
        device_label: str = "My Mobile Phone",
        user_agent: str = "",
        ip_addr: str = "",
        config_class=None,
    ):
        """
        Confirm and single-use consume a QR pairing token strictly for the owning account.
        Returns (True, payload, 200) or (False, error_message, http_status).
        """
        if not raw_token or len(raw_token.strip()) < 16:
            return False, "Invalid QR connection code.", 404
        if actor_type not in ("staff", "student") or not actor_id:
            return False, "Authentication is required to connect a phone.", 401

        clean_label = (device_label or "").strip()[:100] or "My Mobile Phone"
        ua_summary = MobileConnectService.summarize_user_agent(user_agent)
        clean_ip = (ip_addr or "")[:64] or None
        token_hash = MobileConnectService.hash_token(raw_token.strip())

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, conn):
            cursor.execute(
                """
                SELECT id, account_type, account_id, status, expires_at,
                       (expires_at <= NOW()) AS is_expired
                FROM device_pairing_sessions
                WHERE token_hash = %s
                LIMIT 1
                FOR UPDATE
                """,
                (token_hash,),
            )
            row = cursor.fetchone()
            if not row:
                conn.rollback()
                return False, "QR connection code was not found.", 404

            # Account-ownership guard runs before state mutation
            if row["account_type"] != actor_type or int(row["account_id"]) != int(actor_id):
                conn.rollback()
                return False, "This QR code belongs to a different LibraryDesk account. Cannot pair another person's account.", 403

            if row["status"] == "CONFIRMED":
                conn.rollback()
                return False, "This QR connection code has already been used.", 400
            if row["status"] == "CANCELLED":
                conn.rollback()
                return False, "This QR connection code was cancelled from the desktop session.", 400
            if row["status"] == "EXPIRED" or bool(row["is_expired"]):
                cursor.execute(
                    "UPDATE device_pairing_sessions SET status = 'EXPIRED' WHERE id = %s AND status = 'PENDING'",
                    (row["id"],),
                )
                conn.commit()
                return False, "This QR connection code has expired. Please generate a new QR code on your computer.", 400

            cursor.execute(
                """
                UPDATE device_pairing_sessions
                SET status = 'CONFIRMED', confirmed_at = NOW(), device_label = %s
                WHERE id = %s AND status = 'PENDING'
                """,
                (clean_label, row["id"]),
            )
            if cursor.rowcount == 0:
                conn.rollback()
                return False, "This QR connection code is no longer active.", 400

            cursor.execute(
                """
                INSERT INTO connected_devices
                    (account_type, account_id, device_label, user_agent_summary, paired_ip, is_revoked, last_seen_at)
                VALUES (%s, %s, %s, %s, %s, 0, NOW())
                """,
                (actor_type, int(actor_id), clean_label, ua_summary, clean_ip),
            )
            device_id = cursor.lastrowid
            conn.commit()
            return True, {
                "pairing_id": row["id"],
                "device_id": device_id,
                "device_label": clean_label,
                "ua_summary": ua_summary,
            }, 200

    @staticmethod
    def list_connected_devices(account_type: str, account_id: int, config_class=None):
        """Return active connected devices for the owning account."""
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(
                """
                SELECT id, device_label, user_agent_summary, paired_ip, is_revoked, paired_at, last_seen_at
                FROM connected_devices
                WHERE account_type = %s AND account_id = %s AND is_revoked = 0
                ORDER BY paired_at DESC, id DESC
                LIMIT 20
                """,
                (account_type, int(account_id)),
            )
            return cursor.fetchall()

    @staticmethod
    def revoke_device(device_id: int, account_type: str, account_id: int, config_class=None) -> bool:
        """Revoke a previously connected mobile device owned by the caller."""
        with get_db_cursor(commit=True, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(
                """
                UPDATE connected_devices
                SET is_revoked = 1, revoked_at = NOW()
                WHERE id = %s AND account_type = %s AND account_id = %s AND is_revoked = 0
                """,
                (device_id, account_type, int(account_id)),
            )
            return cursor.rowcount > 0
