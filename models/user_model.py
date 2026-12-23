class User:
    """Represents an authenticated staff/librarian user."""
    def __init__(self, id=None, full_name="", username="", password_hash="",
                 role="librarian", is_active=1, created_at=None, updated_at=None):
        self.id = id
        self.full_name = full_name
        self.username = username
        self.password_hash = password_hash
        self.role = role
        self.is_active = is_active
        self.created_at = created_at
        self.updated_at = updated_at

    @classmethod
    def from_dict(cls, data):
        if not data:
            return None
        return cls(
            id=data.get("id"),
            full_name=data.get("full_name", ""),
            username=data.get("username", ""),
            password_hash=data.get("password_hash", ""),
            role=data.get("role", "librarian"),
            is_active=data.get("is_active", 1),
            created_at=data.get("created_at"),
            updated_at=data.get("updated_at")
        )

    def to_dict(self):
        return {
            "id": self.id,
            "full_name": self.full_name,
            "username": self.username,
            "role": self.role,
            "is_active": self.is_active,
            "created_at": self.created_at,
            "updated_at": self.updated_at
        }
