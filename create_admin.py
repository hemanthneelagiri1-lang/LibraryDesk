import sys
import argparse
import getpass
from services.auth_service import AuthService
from database.connection import get_db_connection

def create_admin():
    parser = argparse.ArgumentParser(description="Create an initial librarian/administrator account for LibraryDesk.")
    parser.add_argument("--username", help="Administrator username")
    parser.add_argument("--name", help="Full name of the administrator")
    parser.add_argument("--password", help="Password (if not provided, you will be prompted securely)")
    args = parser.parse_args()

    print("=" * 60)
    print(" LibraryDesk — Initial Administrator Account Setup")
    print("=" * 60)

    # Test database connectivity first
    try:
        conn = get_db_connection()
        conn.close()
    except Exception as e:
        print(f"[ERROR] Could not connect to MySQL database: {e}")
        print("Please check your .env configuration and verify MySQL is running.")
        sys.exit(1)

    username = args.username
    if not username:
        username = input("Enter administrator username (e.g., admin): ").strip()

    name = args.name
    if not name:
        name = input("Enter administrator full name (e.g., Chief Librarian): ").strip()

    password = args.password
    if not password:
        password = getpass.getpass("Enter secure password (min 6 characters): ")
        password_confirm = getpass.getpass("Confirm password: ")
        if password != password_confirm:
            print("[ERROR] Passwords do not match. Aborting.")
            sys.exit(1)

    success, result = AuthService.create_user(
        full_name=name,
        username=username,
        password=password,
        role="administrator"
    )

    if success:
        print("\n[SUCCESS] Administrator account created successfully!")
        print(f"Username : {username.lower()}")
        print(f"Role     : administrator")
        print("\nYou can now start the server with 'python run.py' and log in.")
    else:
        print(f"\n[FAILED] {result}")
        sys.exit(1)

if __name__ == "__main__":
    create_admin()
