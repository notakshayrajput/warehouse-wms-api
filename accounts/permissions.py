"""Role-based DRF permissions.

Access is decided by the single `User.role` field rather than Django's per-model
permission tables: the brief defines three fixed roles, and one field is easy to
reason about, test and show in the UI. Unauthenticated requests still get 401,
because DRF raises NotAuthenticated before a permission's role check matters.
"""

from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from accounts.models import User

Role = User.Role


class _RolePermission(BasePermission):
    """Allows authenticated users whose role is in `allowed_roles`.

    Each subclass sets its own `message`, so a 403 tells the UI which roles may act.
    """

    allowed_roles: tuple[str, ...] = ()
    message = "You do not have permission to perform this action."

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        return bool(user and user.is_authenticated and user.role in self.allowed_roles)


class IsAdmin(_RolePermission):
    allowed_roles = (Role.ADMIN,)
    message = "Only admins can manage users."


class IsTechnicianOrAdmin(_RolePermission):
    allowed_roles = (Role.TECHNICIAN, Role.ADMIN)
    message = "Only technicians and admins can load or unload pallets."


class IsAuditorOrAdmin(_RolePermission):
    allowed_roles = (Role.AUDITOR, Role.ADMIN)
    message = "Only auditors and admins can view the dashboard."
