class Reservation:
    """Represents a student's advance book reservation or FIFO queue entry."""

    def __init__(
        self,
        id=None,
        student_id=None,
        book_id=None,
        status="QUEUED",
        reserved_at=None,
        allocated_at=None,
        expires_at=None,
        fulfilled_at=None,
        cancelled_at=None,
        student_code=None,
        student_name=None,
        student_dept=None,
        book_title=None,
        book_author=None,
        book_isbn=None,
        shelf_location=None,
        queue_position=None,
    ):
        self.id = id
        self.student_id = student_id
        self.book_id = book_id
        self.status = status
        self.reserved_at = reserved_at
        self.allocated_at = allocated_at
        self.expires_at = expires_at
        self.fulfilled_at = fulfilled_at
        self.cancelled_at = cancelled_at
        self.student_code = student_code
        self.student_name = student_name
        self.student_dept = student_dept
        self.book_title = book_title
        self.book_author = book_author
        self.book_isbn = book_isbn
        self.shelf_location = shelf_location
        self.queue_position = queue_position

    @classmethod
    def from_dict(cls, data):
        if not data:
            return None
        return cls(
            id=data.get("id"),
            student_id=data.get("student_id"),
            book_id=data.get("book_id"),
            status=data.get("status", "QUEUED"),
            reserved_at=data.get("reserved_at"),
            allocated_at=data.get("allocated_at"),
            expires_at=data.get("expires_at"),
            fulfilled_at=data.get("fulfilled_at"),
            cancelled_at=data.get("cancelled_at"),
            student_code=data.get("student_code"),
            student_name=data.get("student_name"),
            student_dept=data.get("student_dept"),
            book_title=data.get("book_title"),
            book_author=data.get("book_author"),
            book_isbn=data.get("book_isbn"),
            shelf_location=data.get("shelf_location"),
            queue_position=data.get("queue_position"),
        )

