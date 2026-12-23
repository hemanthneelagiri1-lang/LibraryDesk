import json
import logging
from flask import has_request_context, request, session
from database.connection import get_db_cursor

logger = logging.getLogger(__name__)

_SENSITIVE_KEY_TOKENS = ("password", "token", "secret", "csrf", "hash", "key")


def _sanitize_metadata(metadata):
    if not metadata:
        return None
    if not isinstance(metadata, dict):
        return json.dumps({"info": str(metadata)[:200]})
    clean = {}
    for k, v in metadata.items():
        k_lower = str(k).lower()
        if any(s in k_lower for s in _SENSITIVE_KEY_TOKENS):
            clean[k] = "[REDACTED]"
        else:
            clean[k] = v
    return json.dumps(clean, default=str)[:2000]


class ActivityLogService:
    """Immutable audit log service for administrative and staff operations."""

    @staticmethod
    def log_action(
        action: str,
        summary: str,
        target_type: str = None,
        target_id=None,
        metadata=None,
        actor_user_id=None,
        actor_username=None,
        actor_role=None,
        ip_address=None,
        config_class=None,
    ):
        """Record an immutable administrative action without ever storing passwords or secrets."""
        try:
            if has_request_context():
                actor_user_id = actor_user_id if actor_user_id is not None else session.get("user_id")
                actor_username = actor_username or session.get("username") or "system"
                actor_role = actor_role or session.get("role") or "system"
                ip_address = ip_address or (request.headers.get("X-Forwarded-For", "").split(",")[0].strip() or request.remote_addr)
            else:
                actor_username = actor_username or "system"
                actor_role = actor_role or "system"

            meta_json = _sanitize_metadata(metadata)
            with get_db_cursor(commit=True, dictionary=True, config_class=config_class) as (cursor, _):
                cursor.execute(
                    """
                    INSERT INTO admin_activity_logs
                        (actor_user_id, actor_username, actor_role, action, target_type, target_id, summary, metadata_json, ip_address)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        actor_user_id,
                        str(actor_username)[:80],
                        str(actor_role)[:50],
                        str(action)[:80],
                        str(target_type)[:60] if target_type else None,
                        str(target_id)[:60] if target_id is not None else None,
                        str(summary)[:255],
                        meta_json,
                        str(ip_address)[:64] if ip_address else None,
                    ),
                )
        except Exception as exc:
            logger.warning(f"ActivityLogService failed softly: {exc}")

    @staticmethod
    def get_logs_paginated(action=None, actor_username=None, start_date=None, end_date=None, search=None, limit=30, offset=0, config_class=None):
        where = "WHERE 1=1"
        params = []
        if action and action.strip():
            where += " AND action = %s"
            params.append(action.strip())
        if actor_username and actor_username.strip():
            where += " AND actor_username = %s"
            params.append(actor_username.strip())
        if start_date:
            where += " AND DATE(created_at) >= %s"
            params.append(start_date)
        if end_date:
            where += " AND DATE(created_at) <= %s"
            params.append(end_date)
        if search and search.strip():
            pat = f"%{search.strip()}%"
            where += " AND (summary LIKE %s OR actor_username LIKE %s OR action LIKE %s OR target_type LIKE %s)"
            params.extend([pat, pat, pat, pat])

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(f"SELECT COUNT(*) AS total FROM admin_activity_logs {where}", tuple(params))
            total = int(cursor.fetchone()["total"] or 0)
            cursor.execute(
                f"""
                SELECT * FROM admin_activity_logs
                {where}
                ORDER BY created_at DESC, id DESC
                LIMIT %s OFFSET %s
                """,
                tuple(params + [limit, offset]),
            )
            return cursor.fetchall(), total

    @staticmethod
    def get_filter_options(config_class=None):
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute("SELECT DISTINCT action FROM admin_activity_logs ORDER BY action ASC")
            actions = [r["action"] for r in cursor.fetchall()]
            cursor.execute("SELECT DISTINCT actor_username FROM admin_activity_logs ORDER BY actor_username ASC")
            actors = [r["actor_username"] for r in cursor.fetchall()]
            return actions, actors
