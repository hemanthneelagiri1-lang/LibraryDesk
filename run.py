import errno
import sys
from app import create_app
from config import Config
from utils.network import detect_lan_ipv4, normalize_base_url

app = create_app(Config)


def _print_startup_banner(host: str, port: int):
    lan_ip = detect_lan_ipv4()
    manual_lan, _ = normalize_base_url(Config.LAN_BASE_URL, default_scheme="http") if Config.LAN_BASE_URL else (None, None)

    print("=" * 68)
    print(" LibraryDesk — College Library Management System (Local Server)")
    print(f" Server binding : {host}:{port} | Debug: {Config.DEBUG}")
    print(f" Open locally   : http://127.0.0.1:{port}/")
    if manual_lan:
        print(f" Wi-Fi (Phone)  : {manual_lan}/ (LAN_BASE_URL)")
    elif lan_ip:
        print(f" Wi-Fi (Phone)  : http://{lan_ip}:{port}/")
    else:
        print(" Wi-Fi (Phone)  : [No active LAN IPv4 detected — check Wi-Fi or LAN_BASE_URL]")
    print("-" * 68)
    print(" Phone cannot connect over Wi-Fi? Allow port in Windows Firewall (Admin PS):")
    print(f'   New-NetFirewallRule -DisplayName "LibraryDesk Port {port}" -Direction Inbound -Protocol TCP -LocalPort {port} -Action Allow')
    print("=" * 68)


if __name__ == "__main__":
    _print_startup_banner(Config.HOST, Config.PORT)
    try:
        app.run(
            host=Config.HOST,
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
