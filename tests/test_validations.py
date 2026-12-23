import pytest
from services.student_service import StudentService
from services.book_service import BookService

class TestServerValidations:
    """Automated tests for input validation on students and catalogue books."""

    def test_student_missing_required_fields(self):
        """Empty student code or full name should be rejected."""
        ok, msg = StudentService.validate_student_data("", "John Doe", "john@college.edu", "9876543210", "CSE", 1)
        assert not ok
        assert "Student Code" in msg

        ok, msg = StudentService.validate_student_data("CSE001", "", "john@college.edu", "9876543210", "CSE", 1)
        assert not ok
        assert "Full Name" in msg

    def test_student_invalid_email(self):
        """Invalid email formats must be rejected."""
        ok, msg = StudentService.validate_student_data("CSE001", "John", "not-an-email", "9876543210", "CSE", 1)
        assert not ok
        assert "email" in msg.lower()

    def test_student_invalid_phone(self):
        """Invalid phone formats must be rejected."""
        ok, msg = StudentService.validate_student_data("CSE001", "John", "john@college.edu", "abc", "CSE", 1)
        assert not ok
        assert "phone" in msg.lower()

    def test_student_invalid_year_of_study(self):
        """Year of study must be between 1 and 6."""
        ok, msg = StudentService.validate_student_data("CSE001", "John", "john@college.edu", "9876543210", "CSE", 0)
        assert not ok
        assert "Year of study" in msg

        ok, msg = StudentService.validate_student_data("CSE001", "John", "john@college.edu", "9876543210", "CSE", 9)
        assert not ok

    def test_book_missing_required_fields(self):
        """Empty title, author, or publisher must be rejected."""
        ok, msg = BookService.validate_book_data("", "Author", "Pub", "Cat", 2024, 5, "A-1")
        assert not ok
        assert "Title" in msg

        ok, msg = BookService.validate_book_data("Title", "", "Pub", "Cat", 2024, 5, "A-1")
        assert not ok
        assert "Author" in msg

    def test_book_invalid_copy_counts(self):
        """Negative or zero total copy counts must be rejected."""
        ok, msg = BookService.validate_book_data("Title", "Author", "Pub", "Cat", 2024, 0, "A-1")
        assert not ok
        assert "Total copies" in msg

        ok, msg = BookService.validate_book_data("Title", "Author", "Pub", "Cat", 2024, -3, "A-1")
        assert not ok

    def test_book_invalid_publication_year(self):
        """Out of bound publication years must be rejected."""
        ok, msg = BookService.validate_book_data("Title", "Author", "Pub", "Cat", 800, 3, "A-1")
        assert not ok
        assert "Publication year" in msg
