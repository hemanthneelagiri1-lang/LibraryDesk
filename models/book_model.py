class Book:
    """Represents a catalogued library book title."""

    DEPT_COVER_MAP = {
        "CSE": "images/covers/cse.svg",
        "AI/DS": "images/covers/aids.svg",
        "ECE": "images/covers/ece.svg",
        "EEE": "images/covers/eee.svg",
        "MECH": "images/covers/mech.svg",
        "CIVIL": "images/covers/civil.svg",
        "CHEM": "images/covers/chem.svg",
        "IT": "images/covers/it.svg",
    }
    FALLBACK_COVER = "images/covers/fallback.svg"

    def __init__(
        self,
        id=None,
        isbn="",
        title="",
        author="",
        publisher="",
        category="",
        department="",
        publication_year=2024,
        total_copies=1,
        available_copies=1,
        shelf_location="",
        description="",
        cover_image=None,
        is_active=1,
        created_at=None,
        updated_at=None,
    ):
        self.id = id
        self.isbn = isbn
        self.title = title
        self.author = author
        self.publisher = publisher
        self.category = category
        self.department = department or ""
        self.publication_year = int(publication_year) if publication_year else 2024
        self.total_copies = int(total_copies) if total_copies is not None else 1
        self.available_copies = int(available_copies) if available_copies is not None else 1
        self.shelf_location = shelf_location
        self.description = description
        self.cover_image = cover_image
        self.is_active = is_active
        self.created_at = created_at
        self.updated_at = updated_at

    @property
    def resolved_cover(self):
        """Return the book's cover image path or a department/fallback cover path under static/."""
        if self.cover_image:
            return self.cover_image
        dept_key = (self.department or "").strip().upper()
        if dept_key in self.DEPT_COVER_MAP:
            return self.DEPT_COVER_MAP[dept_key]
        return self.FALLBACK_COVER

    @classmethod
    def from_dict(cls, data):
        if not data:
            return None
        return cls(
            id=data.get("id"),
            isbn=data.get("isbn") or "",
            title=data.get("title", ""),
            author=data.get("author", ""),
            publisher=data.get("publisher", ""),
            category=data.get("category", ""),
            department=data.get("department") or "",
            publication_year=data.get("publication_year", 2024),
            total_copies=data.get("total_copies", 1),
            available_copies=data.get("available_copies", 1),
            shelf_location=data.get("shelf_location", ""),
            description=data.get("description", ""),
            cover_image=data.get("cover_image"),
            is_active=data.get("is_active", 1),
            created_at=data.get("created_at"),
            updated_at=data.get("updated_at"),
        )

    def to_dict(self):
        return {
            "id": self.id,
            "isbn": self.isbn,
            "title": self.title,
            "author": self.author,
            "publisher": self.publisher,
            "category": self.category,
            "department": self.department,
            "publication_year": self.publication_year,
            "total_copies": self.total_copies,
            "available_copies": self.available_copies,
            "shelf_location": self.shelf_location,
            "description": self.description,
            "cover_image": self.cover_image,
            "is_active": self.is_active,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }
