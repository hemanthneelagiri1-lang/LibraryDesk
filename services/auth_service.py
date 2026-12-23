from werkzeug.security import generate_password_hash, check_password_hash
from database.connection import get_db_cursor
from models.user_model import User
from models.student_model import Student
from services.student_service import StudentService

class AuthService:
    """Manages user authentication and credential security."""

    @staticmethod
    def hash_password(password):
        """Generate a secure cryptographic hash of the password."""
        return generate_password_hash(password, method="scrypt")

    @staticmethod
    def verify_password(password, password_hash):
        """Verify plaintext password against stored hash."""
        return check_password_hash(password_hash, password)

    @staticmethod
    def authenticate(username, password, config_class=None):
        """
        Authenticate a user by username and password.
        Returns (True, user_object) or (False, error_message).
        """
        if not username or not password:
            return False, "Username and password are required."

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute("SELECT * FROM users WHERE username = %s LIMIT 1", (username.strip(),))
            user_data = cursor.fetchone()

            if not user_data:
                return False, "Invalid username or password."

            if not user_data.get("is_active"):
                return False, "Account is disabled. Please contact administrator."

            if not AuthService.verify_password(password, user_data.get("password_hash")):
                return False, "Invalid username or password."

            return True, User.from_dict(user_data)

    @staticmethod
    def create_user(full_name, username, password, role="librarian", config_class=None):
        """
        Create a new user with hashed password.
        Returns (True, user_id) or (False, error_message).
        """
        if not full_name or not full_name.strip():
            return False, "Full name is required."
        if not username or not username.strip():
            return False, "Username is required."
        if not password or len(password) < 6:
            return False, "Password must be at least 6 characters long."

        clean_username = username.strip().lower()
        password_hash = AuthService.hash_password(password)

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, conn):
            cursor.execute("SELECT id FROM users WHERE username = %s", (clean_username,))
            if cursor.fetchone():
                return False, f"Username '{clean_username}' already exists."

            cursor.execute("""
                INSERT INTO users (full_name, username, password_hash, role, is_active)
                VALUES (%s, %s, %s, %s, 1)
            """, (full_name.strip(), clean_username, password_hash, role))
            user_id = cursor.lastrowid
            conn.commit()
            return True, user_id

    @staticmethod
    def get_user_by_id(user_id, config_class=None):
        """Fetch user by ID."""
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute("SELECT * FROM users WHERE id = %s", (user_id,))
            user_data = cursor.fetchone()
            return User.from_dict(user_data)

    @staticmethod
    def get_user_by_username(username, config_class=None):
        """Fetch user by username."""
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute("SELECT * FROM users WHERE username = %s", (username.strip().lower(),))
            user_data = cursor.fetchone()
            return User.from_dict(user_data)

    @staticmethod
    def authenticate_student(identifier, password, config_class=None):
        """
        Authenticate a student by student_code or email and password.
        Returns (True, student_object) or (False, error_message).
        """
        if not identifier or not password:
            return False, "Student Code/Email and password are required."

        ident = identifier.strip()
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(
                """
                SELECT * FROM students
                WHERE UPPER(student_code) = %s OR LOWER(email) = %s
                LIMIT 1
                """,
                (ident.upper(), ident.lower()),
            )
            student_data = cursor.fetchone()

            if not student_data:
                return False, "Invalid Student Code/Email or password."

            if not student_data.get("is_active"):
                return False, "Student account is inactive. Please contact the library desk."

            pwd_hash = student_data.get("password_hash")
            if not pwd_hash:
                return False, "No portal password is set for this student account. Please contact the library desk."

            if not AuthService.verify_password(password, pwd_hash):
                return False, "Invalid Student Code/Email or password."

            return True, Student.from_dict(student_data)

    @staticmethod
    def register_student_account(student_code, full_name, email, phone, department, year_of_study, password, config_class=None):
        """
        Self-register a new student account with hashed password.
        Returns (True, student_id) or (False, error_message).
        """
        valid, err = StudentService.validate_student_data(
            student_code, full_name, email, phone, department, year_of_study
        )
        if not valid:
            return False, err

        if not password or len(password) < 6:
            return False, "Password must be at least 6 characters long."

        clean_code = student_code.strip().upper()
        clean_email = email.strip().lower()
        password_hash = AuthService.hash_password(password)

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, conn):
            cursor.execute(
                "SELECT id FROM students WHERE UPPER(student_code) = %s OR LOWER(email) = %s LIMIT 1",
                (clean_code, clean_email),
            )
            if cursor.fetchone():
                return False, "A student with this Student Code or Email is already registered."

            cursor.execute(
                """
                INSERT INTO students
                    (student_code, full_name, email, phone, department, year_of_study, password_hash, is_active)
                VALUES (%s, %s, %s, %s, %s, %s, %s, 1)
                """,
                (
                    clean_code,
                    full_name.strip(),
                    clean_email,
                    phone.strip(),
                    department.strip(),
                    int(year_of_study),
                    password_hash,
                ),
            )
            student_id = cursor.lastrowid
            conn.commit()
            return True, student_id

    @staticmethod
    def set_student_password(student_id, new_password, config_class=None):
        """Update password hash for an existing student."""
        if not new_password or len(new_password) < 6:
            return False, "Password must be at least 6 characters long."
        pwd_hash = AuthService.hash_password(new_password)
        with get_db_cursor(commit=True, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute("UPDATE students SET password_hash = %s WHERE id = %s", (pwd_hash, student_id))
            if cursor.rowcount == 0:
                return False, "Student record not found."
            return True, "Password updated successfully."
