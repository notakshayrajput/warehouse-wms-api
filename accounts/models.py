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

    def sync_staff_flags(self) -> None:
        """Derive Django's is_staff/is_superuser from `role` (call before saving).

        /admin/ checks these flags, not `role`, so a demoted admin must lose them.
        """
        self.is_staff = self.is_superuser = self.is_admin_role

    def __str__(self) -> str:
        return f"{self.username} ({self.role})"
