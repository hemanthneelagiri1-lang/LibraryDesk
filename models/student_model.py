class Student:
    """Represents a registered college student."""
    def __init__(self, id=None, student_code="", full_name="", email="",
                 phone="", department="", year_of_study=1, is_active=1,
                 password_hash=None, profile_image=None,
                 created_at=None, updated_at=None):
        self.id = id
        self.student_code = student_code
        self.full_name = full_name
        self.email = email
        self.phone = phone
        self.department = department
        self.year_of_study = int(year_of_study) if year_of_study is not None else 1
        self.is_active = is_active
        self.password_hash = password_hash
        self.profile_image = profile_image
        self.created_at = created_at
        self.updated_at = updated_at

    @classmethod
    def from_dict(cls, data):
        if not data:
            return None
        return cls(
            id=data.get("id"),
            student_code=data.get("student_code", ""),
            full_name=data.get("full_name", ""),
            email=data.get("email", ""),
            phone=data.get("phone", ""),
            department=data.get("department", ""),
            year_of_study=data.get("year_of_study", 1),
            is_active=data.get("is_active", 1),
            password_hash=data.get("password_hash"),
            profile_image=data.get("profile_image"),
            created_at=data.get("created_at"),
            updated_at=data.get("updated_at")
        )

    def to_dict(self):
        return {
            "id": self.id,
            "student_code": self.student_code,
            "full_name": self.full_name,
            "email": self.email,
            "phone": self.phone,
            "department": self.department,
            "year_of_study": self.year_of_study,
            "is_active": self.is_active,
            "profile_image": self.profile_image,
            "created_at": self.created_at,
            "updated_at": self.updated_at
        }
