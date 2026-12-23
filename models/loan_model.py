from decimal import Decimal

class Loan:
    """Represents a book borrowing transaction."""
    def __init__(self, id=None, student_id=None, book_id=None, issue_date=None,
                 due_date=None, return_date=None, fine_amount=Decimal("0.00"),
                 status="ACTIVE", issued_by=None, returned_by=None,
                 created_at=None, updated_at=None,
                 # Expanded joined fields for UI convenience
                 student_code=None, student_name=None, student_dept=None,
                 book_title=None, book_author=None, book_isbn=None,
                 issued_by_name=None, returned_by_name=None,
                 estimated_fine=Decimal("0.00"), overdue_days=0,
                 paid_amount=Decimal("0.00"), outstanding_balance=Decimal("0.00")):
        self.id = id
        self.student_id = student_id
        self.book_id = book_id
        self.issue_date = issue_date
        self.due_date = due_date
        self.return_date = return_date
        self.fine_amount = Decimal(str(fine_amount)) if fine_amount is not None else Decimal("0.00")
        self.status = status
        self.issued_by = issued_by
        self.returned_by = returned_by
        self.created_at = created_at
        self.updated_at = updated_at

        # Joined data
        self.student_code = student_code
        self.student_name = student_name
        self.student_dept = student_dept
        self.book_title = book_title
        self.book_author = book_author
        self.book_isbn = book_isbn
        self.issued_by_name = issued_by_name
        self.returned_by_name = returned_by_name
        self.estimated_fine = Decimal(str(estimated_fine)) if estimated_fine is not None else Decimal("0.00")
        self.overdue_days = int(overdue_days) if overdue_days else 0
        self.paid_amount = Decimal(str(paid_amount)) if paid_amount is not None else Decimal("0.00")
        self.outstanding_balance = Decimal(str(outstanding_balance)) if outstanding_balance is not None else Decimal("0.00")

    @classmethod
    def from_dict(cls, data):
        if not data:
            return None
        return cls(
            id=data.get("id"),
            student_id=data.get("student_id"),
            book_id=data.get("book_id"),
            issue_date=data.get("issue_date"),
            due_date=data.get("due_date"),
            return_date=data.get("return_date"),
            fine_amount=data.get("fine_amount", Decimal("0.00")),
            status=data.get("status", "ACTIVE"),
            issued_by=data.get("issued_by"),
            returned_by=data.get("returned_by"),
            created_at=data.get("created_at"),
            updated_at=data.get("updated_at"),
            student_code=data.get("student_code"),
            student_name=data.get("student_name"),
            student_dept=data.get("student_dept"),
            book_title=data.get("book_title"),
            book_author=data.get("book_author"),
            book_isbn=data.get("book_isbn"),
            issued_by_name=data.get("issued_by_name"),
            returned_by_name=data.get("returned_by_name"),
            estimated_fine=data.get("estimated_fine", Decimal("0.00")),
            overdue_days=data.get("overdue_days", 0),
            paid_amount=data.get("paid_amount", Decimal("0.00")),
            outstanding_balance=data.get("outstanding_balance", Decimal("0.00"))
        )


class FinePayment:
    """Represents a fine payment made towards a book loan."""
    def __init__(self, id=None, loan_id=None, amount=Decimal("0.00"),
                 payment_date=None, payment_method="Cash", receipt_number="",
                 received_by=None, notes="", created_at=None,
                 # Joined data
                 received_by_name=None, student_code=None, student_name=None,
                 book_title=None, fine_amount=None):
        self.id = id
        self.loan_id = loan_id
        self.amount = Decimal(str(amount)) if amount is not None else Decimal("0.00")
        self.payment_date = payment_date
        self.payment_method = payment_method
        self.receipt_number = receipt_number
        self.received_by = received_by
        self.notes = notes
        self.created_at = created_at

        # Joined data
        self.received_by_name = received_by_name
        self.student_code = student_code
        self.student_name = student_name
        self.book_title = book_title
        self.fine_amount = Decimal(str(fine_amount)) if fine_amount is not None else Decimal("0.00")

    @classmethod
    def from_dict(cls, data):
        if not data:
            return None
        return cls(
            id=data.get("id"),
            loan_id=data.get("loan_id"),
            amount=data.get("amount", Decimal("0.00")),
            payment_date=data.get("payment_date"),
            payment_method=data.get("payment_method", "Cash"),
            receipt_number=data.get("receipt_number", ""),
            received_by=data.get("received_by"),
            notes=data.get("notes", ""),
            created_at=data.get("created_at"),
            received_by_name=data.get("received_by_name"),
            student_code=data.get("student_code"),
            student_name=data.get("student_name"),
            book_title=data.get("book_title"),
            fine_amount=data.get("fine_amount")
        )
