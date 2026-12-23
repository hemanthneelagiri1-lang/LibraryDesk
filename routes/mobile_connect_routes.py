import logging
from urllib.parse import urlparse
from flask import Blueprint, flash, jsonify, redirect, render_template, request, session, url_for
from config import Config
from services.activity_log_service import ActivityLogService
from services.mobile_connect_service import MobileConnectService
from services.qr_service import QRService
from utils.network import normalize_base_url
from utils.rate_limit import check_rate_limit
from utils.security import is_authenticated, login_required

mobile_connect_bp = Blueprint("mobile_connect", __name__)
logger = logging.getLogger(__name__)


def _client_ip() -> str:
    fwd = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    return (fwd or request.remote_addr or "unknown")[:64]


def _current_account():
    """Return (account_type, account_id) for the active session, or (None, None)."""
    role = session.get("role")
    if role == "student" and session.get("student_id"):
        return "student", int(session.get("student_id"))
    if role in ("administrator", "librarian") and session.get("user_id"):
        return "staff", int(session.get("user_id"))
    return None, None


def _active_port() -> int:
    parsed = urlparse((request.url_root or "").strip())
    return int(parsed.port or Config.PORT or 5000)


@mobile_connect_bp.route("/connect-phone", methods=["GET"])
def index():
    """
    Desktop "Connect My Phone" screen.
    - Automatically picks HTTPS public URL in Internet mode or usable LAN IPv4 URL on local Wi-Fi.
    - Never embeds 127.0.0.1, localhost, or 0.0.0.0 inside a phone QR code.
    """
    manual_lan_url = session.get("manual_lan_url") or ""
    conn_info = MobileConnectService.resolve_connection_context(
        request.url_root,
        lan_override=manual_lan_url or None,
    )
    server_port = _active_port()
    acct_type, acct_id = _current_account()

    if not acct_type:
        base = conn_info.get("base_url")
        public_home_url = f"{base}{url_for('home.index')}" if base else None
        quick_qr_svg = QRService.generate_qr_svg(public_home_url, box_size=6) if public_home_url else None
        return render_template(
            "mobile_connect/guest.html",
            public_home_url=public_home_url,
            quick_qr_svg=quick_qr_svg,
            conn_info=conn_info,
            server_port=server_port,
        )

    try:
        devices = MobileConnectService.list_connected_devices(acct_type, acct_id)
    except Exception as exc:
        logger.error(f"Database failure listing connected devices: {exc}")
        flash("Unable to connect to the LibraryDesk database right now. Verify MySQL is running.", "danger")
        return render_template(
            "mobile_connect/index.html",
            pairing=None,
            pairing_url=None,
            qr_svg=None,
            devices=[],
            conn_info=conn_info,
            manual_lan_url=manual_lan_url,
            server_port=server_port,
            db_error=True,
        ), 503

    if not conn_info.get("base_url"):
        return render_template(
            "mobile_connect/index.html",
            pairing=None,
            pairing_url=None,
            qr_svg=None,
            devices=devices,
            conn_info=conn_info,
            manual_lan_url=manual_lan_url,
            server_port=server_port,
            db_error=False,
        )

    rate_key = f"pair_create:{acct_type}:{acct_id}:{_client_ip()}"
    allowed, retry_after = check_rate_limit(rate_key, max_requests=15, window_seconds=300)
    if not allowed:
        flash(f"Too many pairing QR requests. Please wait {retry_after} seconds before generating a new code.", "warning")
        return render_template(
            "mobile_connect/index.html",
            pairing=None,
            pairing_url=None,
            qr_svg=None,
            devices=devices,
            conn_info=conn_info,
            manual_lan_url=manual_lan_url,
            server_port=server_port,
            db_error=False,
        ), 429

    try:
        ok, pairing = MobileConnectService.create_pairing_session(acct_type, acct_id, ip_addr=_client_ip())
    except Exception as exc:
        logger.error(f"Database failure creating pairing session: {exc}")
        flash("Database error while generating the QR pairing session. Please try again.", "danger")
        return render_template(
            "mobile_connect/index.html",
            pairing=None,
            pairing_url=None,
            qr_svg=None,
            devices=devices,
            conn_info=conn_info,
            manual_lan_url=manual_lan_url,
            server_port=server_port,
            db_error=True,
        ), 503

    if not ok:
        flash(pairing, "danger")
        return render_template(
            "mobile_connect/index.html",
            pairing=None,
            pairing_url=None,
            qr_svg=None,
            devices=devices,
            conn_info=conn_info,
            manual_lan_url=manual_lan_url,
            server_port=server_port,
            db_error=False,
        )

    pairing_url = MobileConnectService.build_pairing_url(
        pairing["raw_token"],
        request.url_root,
        lan_override=manual_lan_url or None,
    )
    qr_svg = QRService.generate_qr_svg(pairing_url, box_size=6) if pairing_url else None

    ActivityLogService.log_action(
        "MOBILE_PAIR_GENERATE",
        "Generated short-lived QR code for mobile device connection",
        "device_pairing",
        pairing["pairing_id"],
        {"account_type": acct_type, "expires_in": pairing["expires_in"], "mode": conn_info.get("mode")},
    )

    return render_template(
        "mobile_connect/index.html",
        pairing=pairing,
        pairing_url=pairing_url,
        qr_svg=qr_svg,
        devices=devices,
        conn_info=conn_info,
        manual_lan_url=manual_lan_url,
        server_port=server_port,
        db_error=False,
    )


@mobile_connect_bp.route("/connect-phone/set-lan-url", methods=["POST"])
@login_required
def set_lan_url():
    """Allow local users to override or reset the LAN Wi-Fi base URL if auto-detection hits a virtual adapter."""
    conn_info = MobileConnectService.resolve_connection_context(request.url_root)
    if conn_info.get("is_production"):
        flash("Custom Wi-Fi LAN override is disabled in public Internet mode.", "warning")
        return redirect(url_for("mobile_connect.index"))

    raw = request.form.get("lan_url", "").strip()
    if not raw or request.form.get("reset_lan") == "1":
        session.pop("manual_lan_url", None)
        flash("Switched back to automatic Wi-Fi LAN IP detection.", "info")
        return redirect(url_for("mobile_connect.index"))

    norm, err = normalize_base_url(raw, default_scheme="http")
    if err or not norm:
        flash(f"Invalid LAN URL: {err}", "danger")
        return redirect(url_for("mobile_connect.index"))

    parsed = urlparse(norm)
    port = _active_port()
    if parsed.port is None and norm.startswith("http://") and port != 80:
        norm = f"{norm}:{port}"

    session["manual_lan_url"] = norm
    flash(f"Updated local Wi-Fi QR address to {norm}.", "success")
    return redirect(url_for("mobile_connect.index"))


@mobile_connect_bp.route("/connect-phone/generate", methods=["POST"])
@login_required
def regenerate():
    """Generate a fresh single-use pairing QR code (cancelling any prior active code)."""
    return redirect(url_for("mobile_connect.index"))


@mobile_connect_bp.route("/connect-phone/<int:pairing_id>/cancel", methods=["POST"])
@login_required
def cancel(pairing_id):
    acct_type, acct_id = _current_account()
    if not acct_type:
        return redirect(url_for("auth.login"))
    try:
        cancelled = MobileConnectService.cancel_pairing_session(pairing_id, acct_type, acct_id)
    except Exception as exc:
        logger.error(f"Database failure cancelling pairing session: {exc}")
        flash("Database connection error while cancelling QR code.", "danger")
        return redirect(url_for("mobile_connect.index"))

    if cancelled:
        ActivityLogService.log_action(
            "MOBILE_PAIR_CANCELLED",
            f"Cancelled QR mobile pairing session #{pairing_id}",
            "device_pairing",
            pairing_id,
        )
        flash("Active QR pairing code was cancelled.", "info")
    else:
        flash("Pairing session was already expired, used, or unavailable.", "warning")
    return redirect(url_for("mobile_connect.index"))


@mobile_connect_bp.route("/connect-phone/status/<int:pairing_id>", methods=["GET"])
@login_required
def status(pairing_id):
    acct_type, acct_id = _current_account()
    if not acct_type:
        return jsonify({"ok": False, "error": "Authentication required."}), 401
    try:
        state = MobileConnectService.get_pairing_status(pairing_id, acct_type, acct_id)
    except Exception as exc:
        logger.error(f"Database error polling pairing status: {exc}")
        return jsonify({"ok": False, "error": "Database connection unavailable."}), 503

    if not state:
        return jsonify({"ok": False, "error": "Pairing session not found."}), 404
    return jsonify({"ok": True, **state}), 200


@mobile_connect_bp.route("/connect-phone/<string:token>", methods=["GET"])
def scan_confirm_view(token):
    """Mobile landing page when scanning a desktop 'Connect My Phone' QR code."""
    allowed, retry_after = check_rate_limit(f"pair_scan:{_client_ip()}", max_requests=25, window_seconds=300)
    if not allowed:
        return render_template(
            "mobile_connect/confirm.html",
            state="RATE_LIMITED",
            error_message=f"Too many verification attempts. Try again in {retry_after} seconds.",
            token=token,
        ), 429

    try:
        session_row = MobileConnectService.inspect_pairing_token(token)
    except Exception as exc:
        logger.error(f"Database error inspecting pairing token: {exc}")
        return render_template(
            "mobile_connect/confirm.html",
            state="DB_ERROR",
            error_message="Unable to verify pairing code right now because the database service is temporarily unavailable.",
            token=token,
        ), 503

    if not session_row:
        return render_template(
            "mobile_connect/confirm.html",
            state="INVALID",
            error_message="This QR connection code is invalid or unknown.",
            token=token,
        ), 404

    if session_row["status"] == "CONFIRMED":
        return render_template(
            "mobile_connect/confirm.html",
            state="ALREADY_USED",
            error_message="This QR connection code has already been confirmed.",
            token=token,
        ), 200

    if session_row["status"] == "CANCELLED":
        return render_template(
            "mobile_connect/confirm.html",
            state="CANCELLED",
            error_message="This QR connection code was cancelled from the desktop session.",
            token=token,
        ), 200

    if session_row["status"] == "EXPIRED" or int(session_row.get("remaining_seconds") or 0) <= 0:
        return render_template(
            "mobile_connect/confirm.html",
            state="EXPIRED",
            error_message="This QR connection code has expired. Generate a fresh QR code on your computer.",
            token=token,
        ), 200

    # If user has not authenticated on mobile yet, require normal login (never bypass RBAC/auth)
    if not is_authenticated():
        return render_template(
            "mobile_connect/confirm.html",
            state="LOGIN_REQUIRED",
            token=token,
            remaining_seconds=int(session_row.get("remaining_seconds") or 0),
        ), 200

    acct_type, acct_id = _current_account()
    if not acct_type or session_row["account_type"] != acct_type or int(session_row["account_id"]) != int(acct_id):
        ActivityLogService.log_action(
            "MOBILE_PAIR_REJECTED_MISMATCH",
            "Blocked cross-account mobile QR pairing attempt",
            "device_pairing",
            session_row["id"],
            {"attempted_type": acct_type or "unknown"},
        )
        return render_template(
            "mobile_connect/confirm.html",
            state="MISMATCH",
            error_message="Access Denied: This QR code belongs to a different LibraryDesk account. You cannot connect someone else's account.",
            token=token,
        ), 403

    return render_template(
        "mobile_connect/confirm.html",
        state="READY",
        token=token,
        remaining_seconds=int(session_row.get("remaining_seconds") or 0),
        account_name=session.get("full_name") or session.get("username"),
        suggested_label=MobileConnectService.summarize_user_agent(request.headers.get("User-Agent", "")),
    ), 200


@mobile_connect_bp.route("/connect-phone/<string:token>/confirm", methods=["POST"])
@login_required
def confirm_connection(token):
    allowed, retry_after = check_rate_limit(f"pair_confirm:{_client_ip()}", max_requests=15, window_seconds=300)
    if not allowed:
        return render_template(
            "mobile_connect/confirm.html",
            state="RATE_LIMITED",
            error_message=f"Too many confirmation attempts. Try again in {retry_after} seconds.",
            token=token,
        ), 429

    acct_type, acct_id = _current_account()
    if not acct_type:
        return redirect(url_for("auth.login", next=url_for("mobile_connect.scan_confirm_view", token=token)))

    device_label = request.form.get("device_label", "").strip()
    try:
        ok, result, http_code = MobileConnectService.confirm_pairing(
            raw_token=token,
            actor_type=acct_type,
            actor_id=acct_id,
            device_label=device_label,
            user_agent=request.headers.get("User-Agent", ""),
            ip_addr=_client_ip(),
        )
    except Exception as exc:
        logger.error(f"Database error confirming mobile pairing: {exc}")
        return render_template(
            "mobile_connect/confirm.html",
            state="DB_ERROR",
            error_message="Unable to complete pairing due to a temporary database connection failure.",
            token=token,
        ), 503

    if not ok:
        if http_code == 403:
            ActivityLogService.log_action(
                "MOBILE_PAIR_REJECTED_MISMATCH",
                "Blocked cross-account mobile QR confirmation POST",
                "device_pairing",
                None,
                {"attempted_type": acct_type},
            )
        return render_template(
            "mobile_connect/confirm.html",
            state="ERROR",
            error_message=result,
            token=token,
        ), http_code

    ActivityLogService.log_action(
        "MOBILE_DEVICE_PAIRED",
        f"Confirmed phone connection '{result['device_label']}'",
        "connected_device",
        result["device_id"],
        {"account_type": acct_type, "pairing_id": result["pairing_id"]},
    )

    return render_template(
        "mobile_connect/confirm.html",
        state="CONFIRMED",
        device_label=result["device_label"],
        ua_summary=result["ua_summary"],
        is_student=(acct_type == "student"),
    ), 200


@mobile_connect_bp.route("/connect-phone/devices/<int:device_id>/revoke", methods=["POST"])
@login_required
def revoke_device(device_id):
    acct_type, acct_id = _current_account()
    if not acct_type:
        return redirect(url_for("auth.login"))
    try:
        revoked = MobileConnectService.revoke_device(device_id, acct_type, acct_id)
    except Exception as exc:
        logger.error(f"Database error revoking connected device: {exc}")
        flash("Unable to revoke device due to a temporary database connection error.", "danger")
        return redirect(url_for("mobile_connect.index"))

    if revoked:
        ActivityLogService.log_action(
            "MOBILE_DEVICE_REVOKED",
            f"Revoked connected device #{device_id}",
            "connected_device",
            device_id,
        )
        flash("Connected mobile device access was revoked.", "success")
    else:
        flash("Device not found or already revoked.", "warning")
    return redirect(url_for("mobile_connect.index"))
