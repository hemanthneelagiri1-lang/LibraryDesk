import pytest
from datetime import date, timedelta
from decimal import Decimal
from services.fine_service import FineService

class TestFineCalculation:
    """Automated unit tests for library fine calculation rules and financial precision."""

    def test_return_before_due_date(self):
        """Returned before the due date -> Fine is ₹0.00."""
        due_date = date(2026, 10, 20)
        return_date = date(2026, 10, 15)
        overdue_days = FineService.calculate_overdue_days(return_date, due_date)
        fine = FineService.calculate_fine(return_date, due_date)

        assert overdue_days == 0
        assert fine == Decimal("0.00")
        assert isinstance(fine, Decimal)

    def test_return_on_due_date(self):
        """Returned exactly on the due date -> Fine is ₹0.00."""
        due_date = date(2026, 10, 20)
        return_date = date(2026, 10, 20)
        overdue_days = FineService.calculate_overdue_days(return_date, due_date)
        fine = FineService.calculate_fine(return_date, due_date)

        assert overdue_days == 0
        assert fine == Decimal("0.00")

    def test_return_one_day_overdue(self):
        """Returned 1 day late -> Fine is ₹2.00."""
        due_date = date(2026, 10, 20)
        return_date = date(2026, 10, 21)
        overdue_days = FineService.calculate_overdue_days(return_date, due_date)
        fine = FineService.calculate_fine(return_date, due_date)

        assert overdue_days == 1
        assert fine == Decimal("2.00")

    def test_return_five_days_overdue(self):
        """Returned 5 days late -> Fine is ₹10.00."""
        due_date = date(2026, 10, 20)
        return_date = date(2026, 10, 25)
        overdue_days = FineService.calculate_overdue_days(return_date, due_date)
        fine = FineService.calculate_fine(return_date, due_date)

        assert overdue_days == 5
        assert fine == Decimal("10.00")

    def test_return_ten_days_overdue(self):
        """Returned 10 days late -> Fine is ₹20.00."""
        due_date = date(2026, 10, 20)
        return_date = date(2026, 10, 30)
        overdue_days = FineService.calculate_overdue_days(return_date, due_date)
        fine = FineService.calculate_fine(return_date, due_date)

        assert overdue_days == 10
        assert fine == Decimal("20.00")

    def test_currency_precision(self):
        """Ensures fine calculation strictly preserves Decimal precision without floating point inaccuracies."""
        due_date = date(2026, 10, 1)
        return_date = date(2026, 10, 4)  # 3 days late
        fine = FineService.calculate_fine(return_date, due_date, fine_rate=Decimal("2.33"))

        assert isinstance(fine, Decimal)
        assert fine == Decimal("6.99")

    def test_configurable_fine_rate(self):
        """Fine calculation respects custom/configured rates."""
        due_date = date(2026, 10, 1)
        return_date = date(2026, 10, 8)  # 7 days late
        fine = FineService.calculate_fine(return_date, due_date, fine_rate=Decimal("5.00"))

        assert fine == Decimal("35.00")

    def test_due_date_generation(self):
        """Due date should default to issue date + 14 days."""
        issue_date = date(2026, 10, 1)
        due_date = FineService.calculate_due_date(issue_date, borrowing_days=14)
        assert due_date == date(2026, 10, 15)

        # Configurable borrowing days
        custom_due = FineService.calculate_due_date(issue_date, borrowing_days=21)
        assert custom_due == date(2026, 10, 22)
