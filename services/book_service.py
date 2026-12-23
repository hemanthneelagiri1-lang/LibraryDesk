from database.connection import get_db_cursor
from models.book_model import Book
from services.qr_service import QRService

class BookService:
    """Manages catalogue books, stock consistency, and search filters."""

    @staticmethod
    def validate_book_data(title, author, publisher, category, publication_year, total_copies, shelf_location, isbn=""):
        """Validates all book parameters server-side."""
        if not title or not title.strip():
            return False, "Book Title is required."
        if not author or not author.strip():
            return False, "Author name is required."
        if not publisher or not publisher.strip():
            return False, "Publisher name is required."
        if not category or not category.strip():
            return False, "Category is required."
        if not shelf_location or not shelf_location.strip():
            return False, "Shelf Location is required."

        try:
            year = int(publication_year)
            if year < 1000 or year > 2100:
                return False, "Publication year must be a realistic 4-digit year."
        except (ValueError, TypeError):
            return False, "Publication year must be a valid number."

        try:
            copies = int(total_copies)
            if copies < 1:
                return False, "Total copies must be at least 1."
        except (ValueError, TypeError):
            return False, "Total copies must be a valid integer."

        return True, ""

    SORT_OPTIONS = {
        "title_asc": "title ASC",
        "title_desc": "title DESC",
        "year_desc": "publication_year DESC, title ASC",
        "avail_desc": "available_copies DESC, title ASC",
        "newest": "id DESC",
    }

    @staticmethod
    def get_books(search_query=None, category=None, department=None, availability=None, is_active=None, sort="title_asc", limit=15, offset=0, config_class=None):
        """Retrieve paginated and filtered book catalog."""
        query = "SELECT * FROM books WHERE 1=1"
        count_query = "SELECT COUNT(*) AS total FROM books WHERE 1=1"
        params = []
        count_params = []

        if search_query and search_query.strip():
            clause = " AND (title LIKE %s OR author LIKE %s OR isbn LIKE %s OR publisher LIKE %s)"
            pattern = f"%{search_query.strip()}%"
            query += clause
            count_query += clause
            params.extend([pattern, pattern, pattern, pattern])
            count_params.extend([pattern, pattern, pattern, pattern])

        if category and category.strip():
            query += " AND category = %s"
            count_query += " AND category = %s"
            params.append(category.strip())
            count_params.append(category.strip())

        if department and department.strip():
            query += " AND department = %s"
            count_query += " AND department = %s"
            params.append(department.strip())
            count_params.append(department.strip())

        if availability == "available":
            query += " AND available_copies > 0"
            count_query += " AND available_copies > 0"
        elif availability == "out_of_stock":
            query += " AND available_copies = 0"
            count_query += " AND available_copies = 0"

        if is_active is not None:
            query += " AND is_active = %s"
            count_query += " AND is_active = %s"
            params.append(1 if is_active else 0)
            count_params.append(1 if is_active else 0)

        order_clause = BookService.SORT_OPTIONS.get(sort, "title ASC")
        query += f" ORDER BY {order_clause} LIMIT %s OFFSET %s"
        params.extend([limit, offset])

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(count_query, count_params)
            total = cursor.fetchone()["total"]

            cursor.execute(query, params)
            rows = cursor.fetchall()
            for r in rows:
                r["resolved_cover"] = Book.from_dict(r).resolved_cover

            return rows, total

    @staticmethod
    def get_department_counts(is_active=True, config_class=None):
        """Return actual book title and copy counts grouped by engineering department."""
        departments = ["CSE", "AI/DS", "ECE", "EEE", "MECH", "CIVIL", "CHEM", "IT"]
        where = "WHERE department IS NOT NULL AND department != ''"
        params = []
        if is_active is not None:
            where += " AND is_active = %s"
            params.append(1 if is_active else 0)

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(
                f"""
                SELECT department,
                       COUNT(*) AS title_count,
                       COALESCE(SUM(total_copies), 0) AS total_copies,
                       COALESCE(SUM(available_copies), 0) AS available_copies
                FROM books
                {where}
                GROUP BY department
                """,
                tuple(params),
            )
            by_dept = {r["department"]: r for r in cursor.fetchall()}

        result = []
        for dept in departments:
            row = by_dept.get(dept, {})
            result.append({
                "department": dept,
                "title_count": int(row.get("title_count", 0)),
                "total_copies": int(row.get("total_copies", 0)),
                "available_copies": int(row.get("available_copies", 0)),
            })
        return result

    @staticmethod
    def get_all_categories(config_class=None):
        """Retrieve list of distinct categories."""
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute("SELECT DISTINCT category FROM books ORDER BY category ASC")
            return [row["category"] for row in cursor.fetchall() if row["category"]]

    @staticmethod
    def get_book_by_id(book_id, config_class=None):
        """Fetch book by primary key."""
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute("SELECT * FROM books WHERE id = %s", (book_id,))
            data = cursor.fetchone()
            return Book.from_dict(data)

    @staticmethod
    def get_book_detail(book_id, config_class=None):
        """Fetch book details alongside active loans and loan history."""
        book = BookService.get_book_by_id(book_id, config_class)
        if not book:
            return None

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            # Active loans for this book
            cursor.execute("""
                SELECT l.*, s.student_code, s.full_name AS student_name, s.department AS student_dept
                FROM loans l
                JOIN students s ON l.student_id = s.id
                WHERE l.book_id = %s AND l.status = 'ACTIVE'
                ORDER BY l.due_date ASC
            """, (book_id,))
            active_loans = cursor.fetchall()

            # Past history
            cursor.execute("""
                SELECT l.*, s.student_code, s.full_name AS student_name
                FROM loans l
                JOIN students s ON l.student_id = s.id
                WHERE l.book_id = %s
                ORDER BY l.created_at DESC
            """, (book_id,))
            history_loans = cursor.fetchall()

            return {
                "book": book,
                "active_loans": active_loans,
                "history_loans": history_loans,
                "currently_borrowed": len(active_loans)
            }

    @staticmethod
    def create_book(title, author, publisher, category, publication_year,
                    total_copies, shelf_location, isbn="", description="",
                    department="", cover_image=None, config_class=None):
        """Add a new book to the catalogue."""
        valid, msg = BookService.validate_book_data(title, author, publisher, category, publication_year, total_copies, shelf_location, isbn)
        if not valid:
            return False, msg

        clean_isbn = isbn.strip() if isbn and isbn.strip() else None
        clean_dept = department.strip() if department and department.strip() else None
        total_qty = int(total_copies)

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, conn):
            if clean_isbn:
                cursor.execute("SELECT id FROM books WHERE isbn = %s", (clean_isbn,))
                if cursor.fetchone():
                    return False, f"A book with ISBN '{clean_isbn}' already exists."

            cursor.execute("""
                INSERT INTO books (isbn, title, author, publisher, category, department, publication_year,
                                   total_copies, available_copies, shelf_location, description, cover_image, is_active)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 1)
            """, (clean_isbn, title.strip(), author.strip(), publisher.strip(), category.strip(),
                  clean_dept, int(publication_year), total_qty, total_qty, shelf_location.strip(),
                  description.strip() if description else "", cover_image))
            book_id = cursor.lastrowid
            QRService.create_copies_in_tx(cursor, book_id, total_qty, status="AVAILABLE")
            conn.commit()
            return True, book_id

    @staticmethod
    def update_book(book_id, title, author, publisher, category, publication_year,
                    total_copies, shelf_location, isbn="", description="", is_active=1,
                    department=None, cover_image=None, config_class=None):
        """
        Update book details.
        Ensures total copies cannot be reduced below the number of currently active borrowed copies.
        """
        valid, msg = BookService.validate_book_data(title, author, publisher, category, publication_year, total_copies, shelf_location, isbn)
        if not valid:
            return False, msg

        clean_isbn = isbn.strip() if isbn and isbn.strip() else None
        new_total = int(total_copies)

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, conn):
            cursor.execute("SELECT * FROM books WHERE id = %s FOR UPDATE", (book_id,))
            book = cursor.fetchone()
            if not book:
                conn.rollback()
                return False, "Book not found."

            if clean_isbn:
                cursor.execute("SELECT id FROM books WHERE isbn = %s AND id != %s", (clean_isbn, book_id))
                if cursor.fetchone():
                    conn.rollback()
                    return False, f"ISBN '{clean_isbn}' is already registered to another book."

            # Calculate currently borrowed copies
            cursor.execute("SELECT COUNT(*) AS active_count FROM loans WHERE book_id = %s AND status = 'ACTIVE'", (book_id,))
            currently_borrowed = cursor.fetchone()["active_count"]

            if new_total < currently_borrowed:
                conn.rollback()
                return False, f"Cannot reduce total copies to {new_total}. There are currently {currently_borrowed} copies actively borrowed by students."

            # Adjust available copies: available = new_total - currently_borrowed
            new_available = new_total - currently_borrowed
            new_dept = department.strip() if department is not None and department.strip() else book.get("department")
            new_cover = cover_image if cover_image is not None else book.get("cover_image")

            cursor.execute("""
                UPDATE books
                SET isbn = %s, title = %s, author = %s, publisher = %s, category = %s,
                    department = %s, publication_year = %s, total_copies = %s, available_copies = %s,
                    shelf_location = %s, description = %s, cover_image = %s, is_active = %s
                WHERE id = %s
            """, (clean_isbn, title.strip(), author.strip(), publisher.strip(), category.strip(),
                  new_dept, int(publication_year), new_total, new_available, shelf_location.strip(),
                  description.strip() if description else "", new_cover, 1 if is_active else 0, book_id))

            # Sync physical copy rows if total_copies increased or decreased
            cursor.execute(
                "SELECT COUNT(*) AS cnt FROM book_copies WHERE book_id = %s AND status IN ('AVAILABLE', 'ISSUED')",
                (book_id,),
            )
            existing_active_copies = int(cursor.fetchone()["cnt"] or 0)
            if new_total > existing_active_copies:
                QRService.create_copies_in_tx(cursor, book_id, new_total - existing_active_copies, status="AVAILABLE")
            elif new_total < existing_active_copies:
                excess = existing_active_copies - new_total
                cursor.execute(
                    """
                    SELECT id FROM book_copies
                    WHERE book_id = %s AND status = 'AVAILABLE'
                    ORDER BY id DESC
                    LIMIT %s
                    FOR UPDATE
                    """,
                    (book_id, excess),
                )
                to_del = [r["id"] for r in cursor.fetchall()]
                if to_del:
                    placeholders = ",".join(["%s"] * len(to_del))
                    cursor.execute(f"DELETE FROM book_copies WHERE id IN ({placeholders})", tuple(to_del))

            conn.commit()
            return True, "Book updated successfully."

    @staticmethod
    def toggle_active_status(book_id, config_class=None):
        """Toggle active/inactive status."""
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, conn):
            cursor.execute("SELECT id, is_active FROM books WHERE id = %s", (book_id,))
            book = cursor.fetchone()
            if not book:
                return False, "Book not found."

            new_status = 0 if book["is_active"] else 1
            cursor.execute("UPDATE books SET is_active = %s WHERE id = %s", (new_status, book_id))
            conn.commit()
            return True, f"Book {'activated' if new_status else 'deactivated'} successfully."

    @staticmethod
    def delete_book(book_id, config_class=None):
        """
        Prevent deleting books that have loan history.
        """
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, conn):
            cursor.execute("SELECT COUNT(*) AS loan_count FROM loans WHERE book_id = %s", (book_id,))
            count = cursor.fetchone()["loan_count"]
            if count > 0:
                return False, "Cannot delete book with historical loan transactions. You may deactivate the book instead."

            cursor.execute("DELETE FROM books WHERE id = %s", (book_id,))
            conn.commit()
            return True, "Book deleted successfully."
