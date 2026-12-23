from database.connection import get_db_cursor
from models.book_model import Book


class RecommendationService:
    """Transparent database-backed book recommendation engine preserving strict student privacy."""

    @staticmethod
    def _attach_cover(rows):
        for r in rows:
            r["resolved_cover"] = Book.from_dict(r).resolved_cover
        return rows

    @staticmethod
    def get_recommendations_for_student(student_id: int, limit: int = 8, config_class=None):
        """
        Generate personalized, popular, and recent book recommendations for `student_id`.
        Uses ONLY `student_id`'s own history + aggregate book borrow counts (no cross-student PII).
        """
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            # 1. Student's own department & borrowing preferences
            cursor.execute("SELECT department FROM students WHERE id = %s LIMIT 1", (student_id,))
            stu = cursor.fetchone()
            stu_dept = stu["department"] if stu else ""

            # Exclude books already actively borrowed or reserved by this student
            cursor.execute(
                """
                SELECT book_id FROM loans WHERE student_id = %s AND status = 'ACTIVE'
                UNION
                SELECT book_id FROM reservations WHERE student_id = %s AND status IN ('QUEUED', 'READY_FOR_PICKUP')
                """,
                (student_id, student_id),
            )
            excluded_ids = {r["book_id"] for r in cursor.fetchall()}

            # Inspect student's own historical borrowed/reserved categories & departments
            cursor.execute(
                """
                SELECT b.department, b.category, COUNT(*) AS freq
                FROM (
                    SELECT book_id FROM loans WHERE student_id = %s
                    UNION ALL
                    SELECT book_id FROM reservations WHERE student_id = %s
                ) hist
                JOIN books b ON hist.book_id = b.id
                GROUP BY b.department, b.category
                ORDER BY freq DESC
                LIMIT 5
                """,
                (student_id, student_id),
            )
            pref_rows = cursor.fetchall()

            personalized = []
            seen_ids = set(excluded_ids)

            if pref_rows:
                top_cats = [r["category"] for r in pref_rows if r.get("category")]
                top_depts = [r["department"] for r in pref_rows if r.get("department")]

                clauses = []
                params = []
                if top_cats:
                    ph = ",".join(["%s"] * len(top_cats))
                    clauses.append(f"b.category IN ({ph})")
                    params.extend(top_cats)
                if top_depts:
                    ph = ",".join(["%s"] * len(top_depts))
                    clauses.append(f"b.department IN ({ph})")
                    params.extend(top_depts)

                if clauses:
                    cursor.execute(
                        f"""
                        SELECT b.*, COUNT(l.id) AS popularity
                        FROM books b
                        LEFT JOIN loans l ON l.book_id = b.id
                        WHERE b.is_active = 1 AND b.available_copies > 0
                          AND ({' OR '.join(clauses)})
                        GROUP BY b.id
                        ORDER BY popularity DESC, b.id DESC
                        LIMIT %s
                        """,
                        tuple(params + [limit * 2]),
                    )
                    for row in cursor.fetchall():
                        if row["id"] not in seen_ids:
                            row["reason"] = f"Based on your interest in {row.get('department') or row['category']} ({row['category']})"
                            personalized.append(row)
                            seen_ids.add(row["id"])
                            if len(personalized) >= limit:
                                break
            elif stu_dept:
                # Fallback to student's department if no borrowing history yet
                cursor.execute(
                    """
                    SELECT b.*, COUNT(l.id) AS popularity
                    FROM books b
                    LEFT JOIN loans l ON l.book_id = b.id
                    WHERE b.is_active = 1 AND b.available_copies > 0 AND b.department = %s
                    GROUP BY b.id
                    ORDER BY popularity DESC, b.id DESC
                    LIMIT %s
                    """,
                    (stu_dept, limit),
                )
                for row in cursor.fetchall():
                    if row["id"] not in seen_ids:
                        row["reason"] = f"Recommended for your {stu_dept} department"
                        personalized.append(row)
                        seen_ids.add(row["id"])

            # 2. Popular books across the library
            cursor.execute(
                """
                SELECT b.*, COUNT(l.id) AS borrow_count
                FROM books b
                JOIN loans l ON l.book_id = b.id
                WHERE b.is_active = 1
                GROUP BY b.id
                ORDER BY borrow_count DESC, b.available_copies DESC
                LIMIT %s
                """,
                (limit * 2,),
            )
            popular = []
            for row in cursor.fetchall():
                if row["id"] not in excluded_ids:
                    row["reason"] = f"Popular across LibraryDesk ({row['borrow_count']} borrow(s))"
                    popular.append(row)
                    if len(popular) >= limit:
                        break

            # 3. Recently added books
            cursor.execute(
                """
                SELECT b.*
                FROM books b
                WHERE b.is_active = 1
                ORDER BY b.id DESC
                LIMIT %s
                """,
                (limit * 2,),
            )
            recent = []
            for row in cursor.fetchall():
                if row["id"] not in excluded_ids:
                    dept_lbl = row.get("department") or row["category"]
                    row["reason"] = f"Recently added to {dept_lbl}"
                    recent.append(row)
                    if len(recent) >= limit:
                        break

            return {
                "has_history": bool(pref_rows),
                "personalized": RecommendationService._attach_cover(personalized),
                "popular": RecommendationService._attach_cover(popular),
                "recent": RecommendationService._attach_cover(recent),
            }

    @staticmethod
    def get_related_books(book_id: int, limit: int = 4, config_class=None):
        """Return related active books in the same department or category."""
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute("SELECT id, category, department FROM books WHERE id = %s", (book_id,))
            target = cursor.fetchone()
            if not target:
                return []

            cursor.execute(
                """
                SELECT b.*
                FROM books b
                WHERE b.id != %s AND b.is_active = 1
                  AND (b.category = %s OR (b.department IS NOT NULL AND b.department = %s))
                ORDER BY (b.category = %s) DESC, b.available_copies DESC, b.id DESC
                LIMIT %s
                """,
                (book_id, target["category"], target.get("department"), target["category"], limit),
            )
            rows = cursor.fetchall()
            for r in rows:
                r["reason"] = f"Related title in {r.get('department') or r['category']}"
            return RecommendationService._attach_cover(rows)
