import errno
import sys
from app import create_app
from config import Config
from utils.network import detect_lan_ipv4, normalize_base_url

if (Config.FLASK_ENV or "").strip().lower() == "production" and not Config.DEBUG:
    print("!" * 68)
    print(" NOTICE: FLASK_ENV=production is set. Do not run Flask's dev server")
    print(" in production. Start with Gunicorn instead:")
    print(f"   gunicorn --bind 0.0.0.0:{Config.PORT} --workers 2 --threads 4 app:app")
    print("!" * 68)

app = create_app(Config)


def _print_startup_banner(port: int):
    lan_ip = detect_lan_ipv4()
    manual_lan, _ = normalize_base_url(Config.LAN_BASE_URL, default_scheme="http") if Config.LAN_BASE_URL else (None, None)
    public_url, _ = normalize_base_url(Config.PUBLIC_BASE_URL, default_scheme="https") if Config.PUBLIC_BASE_URL else (None, None)

    print("=" * 68)
    print(" LibraryDesk — College Library Management System")
    print(f" Listening on all interfaces (0.0.0.0:{port}) | Debug: {Config.DEBUG}")
    print(f" Local computer : http://127.0.0.1:{port}/")
    if manual_lan:
        print(f" Wi-Fi / LAN    : {manual_lan}/ (LAN_BASE_URL)")
    elif lan_ip:
        print(f" Wi-Fi / LAN    : http://{lan_ip}:{port}/")
    else:
        print(" Wi-Fi / LAN    : [No active LAN IPv4 detected — check Wi-Fi or LAN_BASE_URL]")
    if public_url:
        print(f" Public HTTPS   : {public_url}/")
    print("-" * 68)
    print(" Phone cannot connect over Wi-Fi? Check Windows Firewall (Admin PS):")
    print(f'   New-NetFirewallRule -DisplayName "LibraryDesk Port {port}" -Direction Inbound -Protocol TCP -LocalPort {port} -Action Allow')
    print("=" * 68)


if __name__ == "__main__":
    _print_startup_banner(Config.PORT)
    try:
        app.run(
            host="0.0.0.0",
            port=Config.PORT,
            debug=Config.DEBUG,
        )
    except OSError as exc:
        in_use = exc.errno in (errno.EADDRINUSE, 10048)
        print("\n[ERROR] Unable to start LibraryDesk server:", exc)
        if in_use:
            print(f"Port {Config.PORT} is already in use by another process or another LibraryDesk window.")
            print(f"Check active listener in PowerShell: netstat -ano | findstr :{Config.PORT}")
            print(f"Or change PORT in .env (for example PORT={Config.PORT + 1}) and restart.")
        sys.exit(1)
