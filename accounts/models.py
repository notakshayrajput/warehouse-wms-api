from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Application user; `role` drives every API permission check."""

    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Admin"
        AUDITOR = "AUDITOR", "Auditor"
        TECHNICIAN = "TECHNICIAN", "Technician"

    role = models.CharField(max_length=16, choices=Role.choices, default=Role.TECHNICIAN)

    @property
    def is_admin_role(self) -> bool:
        return self.role == self.Role.ADMIN

    def __str__(self) -> str:
        return f"{self.username} ({self.role})"
