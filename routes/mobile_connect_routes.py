import logging
from flask import Blueprint, flash, jsonify, redirect, render_template, request, session, url_for
from services.activity_log_service import ActivityLogService
from services.mobile_connect_service import MobileConnectService
from services.qr_service import QRService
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


@mobile_connect_bp.route("/connect-phone", methods=["GET"])
def index():
    """
    Desktop "Connect My Phone" screen.
    - Authenticated users receive a single-use, short-lived, account-bound QR pairing session.
    - Unauthenticated visitors receive a safe public URL QR code to open LibraryDesk on mobile and sign in normally.
    """
    acct_type, acct_id = _current_account()
    if not acct_type:
        public_home_url = MobileConnectService.resolve_public_base(request.url_root) + url_for("home.index")
        quick_qr_svg = QRService.generate_qr_svg(public_home_url, box_size=6)
        return render_template(
            "mobile_connect/guest.html",
            public_home_url=public_home_url,
            quick_qr_svg=quick_qr_svg,
        )

    devices = MobileConnectService.list_connected_devices(acct_type, acct_id)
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
        ), 429

    ok, pairing = MobileConnectService.create_pairing_session(acct_type, acct_id, ip_addr=_client_ip())
    if not ok:
        flash(pairing, "danger")
        return render_template(
            "mobile_connect/index.html",
            pairing=None,
            pairing_url=None,
            qr_svg=None,
            devices=devices,
        )

    pairing_url = MobileConnectService.build_pairing_url(pairing["raw_token"], request.url_root)
    qr_svg = QRService.generate_qr_svg(pairing_url, box_size=6)

    ActivityLogService.log_action(
        "MOBILE_PAIR_GENERATE",
        "Generated short-lived QR code for mobile device connection",
        "device_pairing",
        pairing["pairing_id"],
        {"account_type": acct_type, "expires_in": pairing["expires_in"]},
    )

    return render_template(
        "mobile_connect/index.html",
        pairing=pairing,
        pairing_url=pairing_url,
        qr_svg=qr_svg,
        devices=devices,
    )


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
    cancelled = MobileConnectService.cancel_pairing_session(pairing_id, acct_type, acct_id)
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
    state = MobileConnectService.get_pairing_status(pairing_id, acct_type, acct_id)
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

    session_row = MobileConnectService.inspect_pairing_token(token)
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
    ok, result, http_code = MobileConnectService.confirm_pairing(
        raw_token=token,
        actor_type=acct_type,
        actor_id=acct_id,
        device_label=device_label,
        user_agent=request.headers.get("User-Agent", ""),
        ip_addr=_client_ip(),
    )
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
    revoked = MobileConnectService.revoke_device(device_id, acct_type, acct_id)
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
