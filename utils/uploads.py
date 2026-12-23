import os
import uuid
from werkzeug.utils import secure_filename

ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
MAX_IMAGE_BYTES = 2 * 1024 * 1024  # 2 MB


def _is_valid_image_bytes(header: bytes) -> bool:
    """Validate image magic bytes for PNG, JPEG, or WEBP."""
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if header.startswith(b"\xff\xd8\xff"):
        return True
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return True
    return False


def save_uploaded_image(file_storage, subfolder: str, prefix: str):
    """
    Validate and save an uploaded image under static/uploads/<subfolder>/.
    Returns (True, relative_static_path) or (False, error_message).
    """
    if not file_storage or not file_storage.filename:
        return False, "No image file selected."

    filename = secure_filename(file_storage.filename)
    if "." not in filename:
        return False, "Invalid image filename."

    ext = filename.rsplit(".", 1)[1].lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        return False, "Unsupported image format. Allowed: PNG, JPG, JPEG, WEBP."

    stream = file_storage.stream
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(0)

    if size == 0:
        return False, "Uploaded image file is empty."
    if size > MAX_IMAGE_BYTES:
        return False, "Image file exceeds maximum allowed size of 2 MB."

    header = stream.read(16)
    stream.seek(0)
    if not _is_valid_image_bytes(header):
        return False, "Uploaded file content is not a valid PNG, JPEG, or WEBP image."

    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    target_dir = os.path.join(base_dir, "static", "uploads", subfolder)
    os.makedirs(target_dir, exist_ok=True)

    new_filename = f"{prefix}_{uuid.uuid4().hex[:12]}.{ext}"
    full_path = os.path.join(target_dir, new_filename)
    file_storage.save(full_path)

    return True, f"uploads/{subfolder}/{new_filename}"


def remove_uploaded_image(relative_static_path: str):
    """Safely remove a previously uploaded file under static/uploads/."""
    if not relative_static_path or not relative_static_path.startswith("uploads/"):
        return
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    uploads_root = os.path.abspath(os.path.join(base_dir, "static", "uploads"))
    target_path = os.path.abspath(os.path.join(base_dir, "static", relative_static_path))
    if target_path.startswith(uploads_root + os.sep) and os.path.isfile(target_path):
        try:
            os.remove(target_path)
        except OSError:
            pass

