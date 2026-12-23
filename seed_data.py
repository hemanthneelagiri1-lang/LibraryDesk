import sys
from datetime import date, timedelta
from decimal import Decimal
from services.auth_service import AuthService
from services.student_service import StudentService
from services.book_service import BookService
from services.loan_service import LoanService
from services.fine_service import FineService
from database.connection import get_db_cursor

def seed():
    print("=" * 65)
    print(" LibraryDesk — Seeding Sample Institutional Data")
    print("=" * 65)

    # 1. Create Librarian User if not exists
    admin = AuthService.get_user_by_username("admin")
    if not admin:
        ok, admin_id = AuthService.create_user("Dr. Sarah Jenkins", "admin", "admin123", role="administrator")
    else:
        admin_id = admin.id
    print(f"[OK] Default Admin User checked: admin (ID: {admin_id})")

    with get_db_cursor(commit=True) as (cursor, conn):

        # 2. Seed Sample Students
        students_data = [
            ("CSE2023001", "Aarav Sharma", "aarav.sharma@college.edu", "+91 9876543210", "Computer Science", 3),
            ("CSE2023045", "Diya Patel", "diya.patel@college.edu", "+91 9876543211", "Computer Science", 3),
            ("ECE2024012", "Rohan Verma", "rohan.verma@college.edu", "+91 9876543212", "Electronics & Comm.", 2),
            ("IT2022088", "Ananya Iyer", "ananya.iyer@college.edu", "+91 9876543213", "Information Tech.", 4),
            ("MECH2024030", "Vikram Singh", "vikram.singh@college.edu", "+91 9876543214", "Mechanical Eng.", 2),
            ("CIVIL2023019", "Meera Nair", "meera.nair@college.edu", "+91 9876543215", "Civil Engineering", 3),
        ]

        student_ids = []
        for s in students_data:
            cursor.execute("SELECT id FROM students WHERE student_code = %s", (s[0],))
            existing = cursor.fetchone()
            if existing:
                student_ids.append(existing["id"])
            else:
                ok, sid = StudentService.create_student(*s)
                if ok:
                    student_ids.append(sid)
        print(f"[OK] Seeded {len(student_ids)} Students.")

        # 3. Seed Sample Books
        books_data = [
            ("978-0131103627", "The C Programming Language", "Brian W. Kernighan & Dennis M. Ritchie", "Prentice Hall", "Programming", 1988, 5, "CS-A1-04", "The authoritative guide to ANSI standard C language."),
            ("978-0262033848", "Introduction to Algorithms (CLRS)", "Thomas H. Cormen et al.", "MIT Press", "Algorithms", 2009, 4, "CS-B2-10", "Comprehensive textbook on contemporary computer algorithms."),
            ("978-0132350884", "Clean Code: A Handbook of Agile Craftsmanship", "Robert C. Martin", "Prentice Hall", "Software Engineering", 2008, 3, "CS-C1-02", "Best practices for writing clean, readable and maintainable software."),
            ("978-0134494166", "Database System Concepts", "Abraham Silberschatz et al.", "McGraw-Hill", "Database", 2019, 4, "DB-A3-01", "Fundamental concepts of database management systems."),
            ("978-0133594140", "Computer Networks", "Andrew S. Tanenbaum", "Pearson", "Networking", 2011, 4, "NW-B1-05", "Authoritative classic on computer networking principles."),
            ("978-0134685991", "Effective Java", "Joshua Bloch", "Addison-Wesley", "Programming", 2018, 3, "CS-D2-08", "Best practices for the Java programming platform."),
        ]

        book_ids = []
        for b in books_data:
            cursor.execute("SELECT id FROM books WHERE isbn = %s", (b[0],))
            existing = cursor.fetchone()
            if existing:
                book_ids.append(existing["id"])
            else:
                ok, bid = BookService.create_book(
                    title=b[1], author=b[2], publisher=b[3], category=b[4],
                    publication_year=b[5], total_copies=b[6], shelf_location=b[7],
                    isbn=b[0], description=b[8]
                )
                if ok:
                    book_ids.append(bid)
        print(f"[OK] Seeded {len(book_ids)} Books with inventory.")

        # 4. Check if loans already exist
        cursor.execute("SELECT COUNT(*) AS loan_count FROM loans")
        if cursor.fetchone()["loan_count"] == 0 and len(student_ids) >= 4 and len(book_ids) >= 4:
            today = date.today()

            # Loan 1: Active on-time loan (issued 5 days ago, due in 9 days)
            issue1 = today - timedelta(days=5)
            due1 = issue1 + timedelta(days=14)
            cursor.execute("""
                INSERT INTO loans (student_id, book_id, issue_date, due_date, status, fine_amount, issued_by)
                VALUES (%s, %s, %s, %s, 'ACTIVE', 0.00, %s)
            """, (student_ids[0], book_ids[0], issue1, due1, admin_id))
            cursor.execute("UPDATE books SET available_copies = available_copies - 1 WHERE id = %s", (book_ids[0],))

            # Loan 2: Sample Overdue Loan (issued 20 days ago, due 6 days ago -> 6 overdue days)
            issue2 = today - timedelta(days=20)
            due2 = issue2 + timedelta(days=14)
            cursor.execute("""
                INSERT INTO loans (student_id, book_id, issue_date, due_date, status, fine_amount, issued_by)
                VALUES (%s, %s, %s, %s, 'ACTIVE', 0.00, %s)
            """, (student_ids[1], book_ids[1], issue2, due2, admin_id))
            cursor.execute("UPDATE books SET available_copies = available_copies - 1 WHERE id = %s", (book_ids[1],))

            # Loan 3: Sample Returned Loan with assessed fine (issued 25 days ago, due 11 days ago, returned 6 days ago -> 5 overdue days = ₹10 fine)
            issue3 = today - timedelta(days=25)
            due3 = issue3 + timedelta(days=14)
            return3 = due3 + timedelta(days=5)
            fine3 = Decimal("10.00")
            cursor.execute("""
                INSERT INTO loans (student_id, book_id, issue_date, due_date, return_date, fine_amount, status, issued_by, returned_by)
                VALUES (%s, %s, %s, %s, %s, %s, 'RETURNED', %s, %s)
            """, (student_ids[2], book_ids[2], issue3, due3, return3, fine3, admin_id, admin_id))
            loan3_id = cursor.lastrowid

            # Loan 4: Sample Fine Payment record towards Loan 3
            receipt_no = FineService.generate_receipt_number(loan3_id)
            cursor.execute("""
                INSERT INTO fine_payments (loan_id, amount, payment_method, receipt_number, received_by, notes)
                VALUES (%s, %s, 'Cash', %s, %s, 'Paid late return penalty in full')
            """, (loan3_id, fine3, receipt_no, admin_id))

            # Loan 5: Returned on time (no fine)
            issue5 = today - timedelta(days=10)
            due5 = issue5 + timedelta(days=14)
            return5 = today - timedelta(days=2)
            cursor.execute("""
                INSERT INTO loans (student_id, book_id, issue_date, due_date, return_date, fine_amount, status, issued_by, returned_by)
                VALUES (%s, %s, %s, %s, %s, 0.00, 'RETURNED', %s, %s)
            """, (student_ids[3], book_ids[3], issue5, due5, return5, admin_id, admin_id))

            print("[OK] Seeded sample loan transactions: Active, Overdue, Returned with fine, and Fine Payment.")

    print("\n[SUCCESS] Sample data initialized successfully.")
    print("Default librarian credentials:")
    print("  Username : admin")
    print("  Password : admin123")
    print("=" * 65)

if __name__ == "__main__":
    seed()
