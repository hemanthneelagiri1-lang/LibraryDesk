import os
import uuid
from werkzeug.utils import secure_filename
from config import Config
from database.connection import get_db_cursor

MAX_PDF_BYTES = 15 * 1024 * 1024  # 15 MB


def get_digital_storage_dir(config_class=None) -> str:
    """Return protected storage directory outside static/ for authorized PDF delivery."""
    cfg = config_class or Config
    custom = getattr(cfg, "DIGITAL_UPLOAD_ROOT", "") or ""
    if custom.strip():
        target = os.path.abspath(custom.strip())
    else:
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        target = os.path.join(base_dir, "protected_uploads", "digital_library")
    os.makedirs(target, exist_ok=True)
    return target


def validate_and_save_pdf(file_storage, config_class=None):
    """
    Strictly validate and store an uploaded PDF outside static/.
    Checks extension (.pdf), size (<= 15 MB), and %PDF- magic bytes.
    Returns (True, stored_filename, original_filename, file_size_bytes) or (False, error_msg, None, 0).
    """
    if not file_storage or not file_storage.filename:
        return False, "Please select a PDF file to upload.", None, 0

    original = secure_filename(file_storage.filename)
    if "." not in original or original.rsplit(".", 1)[1].lower() != "pdf":
        return False, "Only .pdf files are permitted in the Digital Library.", None, 0

    stream = file_storage.stream
    stream.seek(0, os.SEEK_END)
    size_bytes = stream.tell()
    stream.seek(0)

    if size_bytes == 0:
        return False, "Uploaded PDF file is empty.", None, 0
    if size_bytes > MAX_PDF_BYTES:
        return False, "PDF file exceeds the maximum allowed size of 15 MB.", None, 0

    header = stream.read(8)
    stream.seek(0)
    if not header.startswith(b"%PDF-"):
        return False, "Invalid PDF file content: missing PDF header signature.", None, 0

    storage_dir = get_digital_storage_dir(config_class=config_class)
    stored_name = f"res_{uuid.uuid4().hex[:16]}.pdf"
    full_path = os.path.join(storage_dir, stored_name)
    file_storage.save(full_path)

    return True, stored_name, original, size_bytes


class DigitalLibraryService:
    """Manages approved PDF learning resources with strict authorization and safe storage."""

    @staticmethod
    def create_resource(title, description, department, subject, category, semester, file_storage, uploaded_by=None, config_class=None):
        if not title or not title.strip():
            return False, "Resource title is required."
        if not department or not department.strip():
            return False, "Department is required."
        if not subject or not subject.strip():
            return False, "Subject is required."
        if not category or not category.strip():
            return False, "Category is required."

        ok, stored_or_err, orig_name, size_bytes = validate_and_save_pdf(file_storage, config_class=config_class)
        if not ok:
            return False, stored_or_err

        try:
            with get_db_cursor(commit=True, dictionary=True, config_class=config_class) as (cursor, _):
                cursor.execute(
                    """
                    INSERT INTO digital_resources
                        (title, description, department, subject, category, semester,
                         stored_filename, original_filename, file_size_bytes, is_active, uploaded_by)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 1, %s)
                    """,
                    (
                        title.strip()[:255],
                        (description or "").strip(),
                        department.strip()[:50],
                        subject.strip()[:120],
                        category.strip()[:100],
                        (semester or "").strip()[:30] or None,
                        stored_or_err,
                        orig_name[:255],
                        size_bytes,
                        uploaded_by,
                    ),
                )
                return True, cursor.lastrowid
        except Exception as exc:
            # Clean up orphaned file on DB failure
            storage_dir = get_digital_storage_dir(config_class=config_class)
            orphan = os.path.join(storage_dir, stored_or_err)
            if os.path.isfile(orphan):
                try:
                    os.remove(orphan)
                except OSError:
                    pass
            return False, f"Failed to save digital resource: {exc}"

    @staticmethod
    def get_resources_paginated(search=None, department=None, category=None, semester=None, active_only=True, limit=15, offset=0, config_class=None):
        where = "WHERE 1=1"
        params = []
        if active_only:
            where += " AND dr.is_active = 1"
        if department and department.strip():
            where += " AND dr.department = %s"
            params.append(department.strip())
        if category and category.strip():
            where += " AND dr.category = %s"
            params.append(category.strip())
        if semester and semester.strip():
            where += " AND dr.semester = %s"
            params.append(semester.strip())
        if search and search.strip():
            pat = f"%{search.strip()}%"
            where += " AND (dr.title LIKE %s OR dr.subject LIKE %s OR dr.description LIKE %s)"
            params.extend([pat, pat, pat])

        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(f"SELECT COUNT(*) AS total FROM digital_resources dr {where}", tuple(params))
            total = int(cursor.fetchone()["total"] or 0)
            cursor.execute(
                f"""
                SELECT dr.*, u.full_name AS uploader_name
                FROM digital_resources dr
                LEFT JOIN users u ON dr.uploaded_by = u.id
                {where}
                ORDER BY dr.created_at DESC, dr.id DESC
                LIMIT %s OFFSET %s
                """,
                tuple(params + [limit, offset]),
            )
            rows = cursor.fetchall()
            for r in rows:
                r["file_size_label"] = DigitalLibraryService.format_size(r.get("file_size_bytes", 0))
            return rows, total

    @staticmethod
    def get_resource_by_id(resource_id: int, config_class=None):
        with get_db_cursor(commit=False, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute(
                """
                SELECT dr.*, u.full_name AS uploader_name
                FROM digital_resources dr
                LEFT JOIN users u ON dr.uploaded_by = u.id
                WHERE dr.id = %s
                LIMIT 1
                """,
                (resource_id,),
            )
            row = cursor.fetchone()
            if row:
                row["file_size_label"] = DigitalLibraryService.format_size(row.get("file_size_bytes", 0))
            return row

    @staticmethod
    def get_safe_file_path(resource_row, config_class=None):
        """Resolve stored PDF path safely with strict directory containment check."""
        storage_dir = os.path.abspath(get_digital_storage_dir(config_class=config_class))
        stored_name = os.path.basename(resource_row.get("stored_filename") or "")
        full_path = os.path.abspath(os.path.join(storage_dir, stored_name))
        if not full_path.startswith(storage_dir + os.sep) or not os.path.isfile(full_path):
            return None, None
        return storage_dir, stored_name

    @staticmethod
    def toggle_status(resource_id: int, config_class=None):
        with get_db_cursor(commit=True, dictionary=True, config_class=config_class) as (cursor, _):
            cursor.execute("SELECT id, title, is_active FROM digital_resources WHERE id = %s", (resource_id,))
            row = cursor.fetchone()
            if not row:
                return False, "Digital resource not found."
            new_state = 0 if row["is_active"] else 1
            cursor.execute("UPDATE digital_resources SET is_active = %s WHERE id = %s", (new_state, resource_id))
            label = "activated" if new_state == 1 else "deactivated"
            return True, f"Resource '{row['title']}' {label}."

    @staticmethod
    def format_size(size_bytes: int) -> str:
        val = float(size_bytes or 0)
        if val < 1024:
            return f"{int(val)} B"
        if val < 1024 * 1024:
            return f"{val / 1024:.1f} KB"
        return f"{val / (1024 * 1024):.2f} MB"
