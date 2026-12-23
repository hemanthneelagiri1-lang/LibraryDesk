import pytest
from datetime import date, timedelta
from decimal import Decimal
from services.student_service import StudentService
from services.book_service import BookService
from services.loan_service import LoanService
from services.fine_service import FineService
from database.connection import get_db_cursor

class TestLoanRulesAndPayments:
    """Automated integration tests for Core Business Rules (1-7) against the database."""

    @pytest.fixture(autouse=True)
    def setup_test_entities(self):
        """Prepare fresh unique test student and books for rule verification."""
        import uuid
        uid = uuid.uuid4().hex[:6]
        student_code = f"TEST{uid.upper()}"
        isbn1 = f"978-{uid[:4]}-1"
        isbn2 = f"978-{uid[:4]}-2"
        isbn3 = f"978-{uid[:4]}-3"
        isbn4 = f"978-{uid[:4]}-4"

        ok, sid = StudentService.create_student(
            student_code=student_code,
            full_name="Integration Test Student",
            email=f"{uid}@test.edu",
            phone="9999999999",
            department="CSE",
            year_of_study=3
        )
        assert ok
        self.student_id = sid

        # Book 1 (5 copies)
        ok, b1 = BookService.create_book("Test Title One", "Author A", "Pub", "Tech", 2024, 5, "S-1", isbn1)
        assert ok
        self.book1_id = b1

        # Book 2 (1 copy - will be exhausted)
        ok, b2 = BookService.create_book("Test Title Two", "Author B", "Pub", "Tech", 2024, 1, "S-2", isbn2)
        assert ok
        self.book2_id = b2

        # Book 3 (2 copies)
        ok, b3 = BookService.create_book("Test Title Three", "Author C", "Pub", "Tech", 2024, 2, "S-3", isbn3)
        assert ok
        self.book3_id = b3

        # Book 4 (2 copies)
        ok, b4 = BookService.create_book("Test Title Four", "Author D", "Pub", "Tech", 2024, 2, "S-4", isbn4)
        assert ok
        self.book4_id = b4

        yield

    def test_first_book_issue_and_stock_decrement(self):
        """Rule 3: First book can be issued and decrements available copies."""
        b1_before = BookService.get_book_by_id(self.book1_id)
        assert b1_before.available_copies == 5

        ok, result = LoanService.issue_book(self.student_id, self.book1_id)
        assert ok
        assert result["loan_id"] is not None
        assert result["remaining_capacity"] == 2

        b1_after = BookService.get_book_by_id(self.book1_id)
        assert b1_after.available_copies == 4

    def test_duplicate_active_issue_rejected(self):
        """Rule 2: Duplicate book prevention. Same active book cannot be issued again to same student."""
        ok1, _ = LoanService.issue_book(self.student_id, self.book1_id)
        assert ok1

        # Attempt to issue the same book title again while active
        ok2, err = LoanService.issue_book(self.student_id, self.book1_id)
        assert not ok2
        assert "duplicate" in err.lower()

    def test_three_active_books_limit_and_fourth_rejected(self):
        """Rule 1: Maximum three active books per student. Fourth issue must be rejected."""
        # Issue 1st book
        ok1, _ = LoanService.issue_book(self.student_id, self.book1_id)
        assert ok1

        # Issue 2nd book
        ok2, _ = LoanService.issue_book(self.student_id, self.book2_id)
        assert ok2

        # Issue 3rd book
        ok3, _ = LoanService.issue_book(self.student_id, self.book3_id)
        assert ok3

        # 4th book issue MUST be rejected
        ok4, err = LoanService.issue_book(self.student_id, self.book4_id)
        assert not ok4
        assert "limit exceeded" in err.lower() or "maximum" in err.lower()

    def test_unavailable_book_cannot_be_issued(self):
        """Rule 3: Books with 0 available copies cannot be issued."""
        # Book 2 has 1 copy. Issue it to student 1.
        ok1, _ = LoanService.issue_book(self.student_id, self.book2_id)
        assert ok1

        # Create student 2
        import uuid
        uid = uuid.uuid4().hex[:6]
        _, sid2 = StudentService.create_student(f"S2{uid}", "Student Two", f"s2_{uid}@test.edu", "8888888888", "ECE", 2)

        # Attempt to issue the exhausted Book 2 to Student 2
        ok2, err = LoanService.issue_book(sid2, self.book2_id)
        assert not ok2
        assert "no copies available" in err.lower()

    def test_return_book_updates_stock_and_allows_reissue(self):
        """Rules 1, 2, 3: Returning a book restores stock, allows re-issuing."""
        ok, res = LoanService.issue_book(self.student_id, self.book1_id)
        assert ok
        loan_id = res["loan_id"]

        b_after_issue = BookService.get_book_by_id(self.book1_id)
        assert b_after_issue.available_copies == 4

        # Return the book
        ok_ret, ret_res = LoanService.return_book(loan_id)
        assert ok_ret
        assert ret_res["fine_amount"] == Decimal("0.00")

        # Verify stock incremented back to 5
        b_after_return = BookService.get_book_by_id(self.book1_id)
        assert b_after_return.available_copies == 5

        # Repeated return must be rejected
        ok_dup, dup_err = LoanService.return_book(loan_id)
        assert not ok_dup
        assert "already returned" in dup_err.lower()

        # Re-issuing the same book after return is now allowed
        ok_reissue, _ = LoanService.issue_book(self.student_id, self.book1_id)
        assert ok_reissue

    def test_fine_payment_workflows(self):
        """Rule 7: Payment amounts, balance recalculation, and payment validations."""
        # Create a loan directly with ₹20.00 assessed fine
        past_issue = date.today() - timedelta(days=24)
        past_due = past_issue + timedelta(days=14)
        past_return = date.today()

        with get_db_cursor(commit=True) as (cursor, _):
            cursor.execute("""
                INSERT INTO loans (student_id, book_id, issue_date, due_date, return_date, fine_amount, status)
                VALUES (%s, %s, %s, %s, %s, 20.00, 'RETURNED')
            """, (self.student_id, self.book1_id, past_issue, past_due, past_return))
            loan_id = cursor.lastrowid

        # 1. Zero payment rejected
        ok, msg = FineService.record_payment(loan_id, 0, "Cash", None)
        assert not ok
        assert "greater than zero" in msg.lower()

        # 2. Negative payment rejected
        ok, msg = FineService.record_payment(loan_id, -10.00, "Cash", None)
        assert not ok
        assert "greater than zero" in msg.lower()

        # 3. Excessive payment rejected (paying ₹25 on ₹20 balance)
        ok, msg = FineService.record_payment(loan_id, 25.00, "Cash", None)
        assert not ok
        assert "exceeds outstanding balance" in msg.lower()

        # 4. Valid partial payment of ₹8.00
        ok, res = FineService.record_payment(loan_id, 8.00, "Cash", None)
        assert ok
        assert res["receipt_number"].startswith("REC-")
        assert res["outstanding_balance"] == Decimal("12.00")

        # 5. Remaining balance check
        details = FineService.get_loan_fine_details(loan_id)
        assert details["total_paid"] == Decimal("8.00")
        assert details["outstanding_balance"] == Decimal("12.00")

        # 6. Settle remaining balance of ₹12.00
        ok2, res2 = FineService.record_payment(loan_id, 12.00, "UPI / Online", None)
        assert ok2
        assert res2["outstanding_balance"] == Decimal("0.00")

        details_after = FineService.get_loan_fine_details(loan_id)
        assert details_after["outstanding_balance"] == Decimal("0.00")
