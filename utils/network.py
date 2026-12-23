import ipaddress
import socket
from urllib.parse import urlparse


_NON_ROUTABLE_LITERALS = {"", "localhost", "127.0.0.1", "0.0.0.0", "::1", "[::1]"}


def _clean_hostname(host: str) -> str:
    if not host:
        return ""
    h = host.strip().lower().strip("[]")
    if ":" in h and not _is_ipv6(h):
        h = h.split(":", 1)[0]
    return h


def _is_ipv6(value: str) -> bool:
    try:
        return ipaddress.ip_address(value).version == 6
    except ValueError:
        return False


def is_non_routable_host(host: str) -> bool:
    """Return True for localhost, loopback, unspecified (0.0.0.0), or link-local hosts."""
    h = _clean_hostname(host)
    if h in _NON_ROUTABLE_LITERALS:
        return True
    try:
        ip = ipaddress.ip_address(h)
        return ip.is_loopback or ip.is_unspecified or ip.is_link_local
    except ValueError:
        return False


def is_private_lan_ip(host: str) -> bool:
    """Return True if host is an RFC1918 private IPv4 LAN address suitable for Wi-Fi access."""
    h = _clean_hostname(host)
    try:
        ip = ipaddress.ip_address(h)
        return (
            ip.version == 4
            and ip.is_private
            and not ip.is_loopback
            and not ip.is_unspecified
            and not ip.is_link_local
        )
    except ValueError:
        return False


def _is_usable_ipv4(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(_clean_hostname(ip_str))
        return (
            ip.version == 4
            and not ip.is_loopback
            and not ip.is_unspecified
            and not ip.is_link_local
            and not ip.is_multicast
        )
    except ValueError:
        return False


def detect_lan_ipv4() -> str | None:
    """
    Detect this machine's active LAN IPv4 address for local Wi-Fi phone access.
    Uses OS routing lookup first (no packets transmitted) so Windows Wi-Fi/Ethernet
    is preferred over Hyper-V/WSL virtual switches, then falls back to interface enumeration.
    Never returns 127.0.0.1, 0.0.0.0, or 169.254.x.x.
    """
    # 1. OS outbound interface routing lookup (UDP connect does not send network traffic)
    for target in (("8.8.8.8", 80), ("1.1.1.1", 80), ("10.255.255.255", 1)):
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(0.2)
            sock.connect(target)
            candidate = sock.getsockname()[0]
            if is_private_lan_ip(candidate) or _is_usable_ipv4(candidate):
                return candidate
        except OSError:
            pass
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

    # 2. Host interface fallback prioritizing standard Wi-Fi/LAN subnets (192.168.*, 10.*)
    candidates = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip_str = info[4][0]
            if _is_usable_ipv4(ip_str) and ip_str not in candidates:
                candidates.append(ip_str)
    except OSError:
        pass

    for prefix in ("192.168.", "10."):
        for ip_str in candidates:
            if ip_str.startswith(prefix):
                return ip_str

    for ip_str in candidates:
        if is_private_lan_ip(ip_str):
            return ip_str

    return candidates[0] if candidates else None


def normalize_base_url(raw_url: str, default_scheme: str = "http"):
    """
    Validate and normalize an explicit local Wi-Fi base URL (LAN_BASE_URL).
    Rejects localhost, 127.0.0.1, 0.0.0.0, ::1, link-local hosts, and non-HTTP(S) schemes.
    Returns (normalized_base_url, error_message).
    """
    if not raw_url or not raw_url.strip():
        return None, "URL is empty."

    cleaned = raw_url.strip().rstrip("/")
    if "://" not in cleaned:
        cleaned = f"{default_scheme}://{cleaned}"

    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return None, "URL syntax is invalid."

    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        return None, "URL must start with http:// or https://."

    if not parsed.netloc or not parsed.hostname:
        return None, "URL must include a valid domain name or IP address."

    if is_non_routable_host(parsed.hostname):
        return (
            None,
            f"URL host '{parsed.hostname}' is only reachable on this computer and cannot be opened by a phone.",
        )

    base = f"{scheme}://{parsed.netloc}".rstrip("/")
    return base, None


def resolve_phone_base_url(request_url_root: str = "", config_class=None, lan_override: str = None) -> dict:
    """
    Resolve the local Wi-Fi URL used inside mobile QR codes on Windows:
    1. Prefers an explicit LAN override (`lan_override` or `LAN_BASE_URL`).
    2. Uses the incoming private LAN IPv4 address if already browsing via Wi-Fi LAN.
    3. Substitutes the computer's detected LAN IPv4 address + active port when browsing via 127.0.0.1 / localhost / 0.0.0.0.
    Never returns localhost, 127.0.0.1, ::1, or 0.0.0.0.
    """
    from config import Config

    cfg = config_class or Config
    configured_lan = (lan_override if lan_override is not None else getattr(cfg, "LAN_BASE_URL", "") or "").strip()
    port = int(getattr(cfg, "PORT", 5000))
    session_cookie_secure = bool(getattr(cfg, "SESSION_COOKIE_SECURE", False))

    parsed_req = urlparse((request_url_root or "").strip())
    req_scheme = (parsed_req.scheme or "http").lower()
    req_host = (parsed_req.hostname or "").strip()
    req_port = parsed_req.port
    active_port = req_port or port

    detected_ip = detect_lan_ipv4()

    # 1. Manual LAN URL override / LAN_BASE_URL fallback
    if configured_lan:
        norm_lan, err = normalize_base_url(configured_lan, default_scheme="http")
        if not err and norm_lan:
            parsed_lan = urlparse(norm_lan)
            if parsed_lan.port is None and norm_lan.startswith("http://") and active_port != 80:
                norm_lan = f"{norm_lan}:{active_port}"
            cookie_mismatch = (not norm_lan.startswith("https://")) and session_cookie_secure
            warning = (
                "SESSION_COOKIE_SECURE=1 is active on local HTTP. Set SESSION_COOKIE_SECURE=0 in .env so your phone browser can keep its login session."
                if cookie_mismatch
                else None
            )
            return {
                "base_url": norm_lan,
                "mode": "lan_manual",
                "detected_lan_ip": detected_ip,
                "warning": warning,
                "cookie_secure_mismatch": cookie_mismatch,
            }
        lan_err = err
    else:
        lan_err = None

    # 2. Request already arrived via a private LAN IPv4 address (e.g. http://192.168.0.137:5000)
    if req_host and is_private_lan_ip(req_host):
        base_url = f"{req_scheme}://{parsed_req.netloc}".rstrip("/")
        cookie_mismatch = (req_scheme != "https") and session_cookie_secure
        warning = lan_err
        if not warning and cookie_mismatch:
            warning = "SESSION_COOKIE_SECURE=1 is active on local HTTP. Set SESSION_COOKIE_SECURE=0 in .env for local Wi-Fi phone login."
        return {
            "base_url": base_url,
            "mode": "lan_request",
            "detected_lan_ip": detected_ip or req_host,
            "warning": warning,
            "cookie_secure_mismatch": cookie_mismatch,
        }

    # 3. Desktop browser opened 127.0.0.1 / localhost / 0.0.0.0 -> substitute auto-detected LAN IPv4 + active port
    if detected_ip:
        port_part = "" if active_port == 80 else f":{active_port}"
        base_url = f"http://{detected_ip}{port_part}"
        cookie_mismatch = bool(session_cookie_secure)
        warning = lan_err
        if not warning and cookie_mismatch:
            warning = "SESSION_COOKIE_SECURE=1 is active while serving over local HTTP. Set SESSION_COOKIE_SECURE=0 in .env so your phone stays logged in."
        return {
            "base_url": base_url,
            "mode": "lan_auto",
            "detected_lan_ip": detected_ip,
            "warning": warning,
            "cookie_secure_mismatch": cookie_mismatch,
        }

    # 4. Offline / no usable LAN interface found
    return {
        "base_url": None,
        "mode": "unavailable",
        "detected_lan_ip": None,
        "warning": (
            lan_err
            or "No active Wi-Fi or local network IPv4 address could be detected. Connect your computer and phone to the same Wi-Fi network, or set LAN_BASE_URL."
        ),
        "cookie_secure_mismatch": False,
    }
