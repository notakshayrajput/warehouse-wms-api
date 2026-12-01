"""User administration rules shared by the PATCH, DELETE and set-password endpoints.

Design decisions:
- Users are never hard-deleted. Pallets and movements reference the user who
  performed them, so "delete" deactivates the account and keeps the audit trail.
- Any change that ends a user's access (deactivation, password reset) deletes
  their API tokens in the same transaction, so it takes effect immediately.
- The system must always keep at least one active admin, and an admin cannot
  demote or deactivate themselves; otherwise user administration could be lost.
"""

from typing import Any

from django.db import transaction
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import APIException

from accounts.models import User


class AdminRuleViolation(APIException):
    """400 with a plain `{"detail": "..."}` body (not tied to one input field)."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "invalid"


def ensure_admin_access_kept(
    actor: User, target: User, *, new_role: str, new_is_active: bool
) -> None:
    """Reject changes that would lock admins out of user administration."""
    loses_admin = (
        target.is_active
        and target.role == User.Role.ADMIN
        and (new_role != User.Role.ADMIN or not new_is_active)
    )
    if not loses_admin:
        return
    if target.pk == actor.pk:
        raise AdminRuleViolation("You cannot deactivate or demote your own account.")
    other_admins = User.objects.filter(role=User.Role.ADMIN, is_active=True).exclude(pk=target.pk)
    if not other_admins.exists():
        raise AdminRuleViolation("At least one active admin must remain; this is the last one.")


def revoke_tokens(user: User) -> None:
    """Sign the user out everywhere (TokenAuthentication keys are per user)."""
    Token.objects.filter(user=user).delete()


@transaction.atomic
def update_user(actor: User, target: User, changes: dict[str, Any]) -> User:
    """Apply validated `changes` (role, is_active, names) made by `actor` to `target`.

    Staff flags are re-derived from the (possibly new) role, and a deactivated
    user is signed out everywhere.
    """
    new_role = changes.get("role", target.role)
    new_is_active = changes.get("is_active", target.is_active)
    ensure_admin_access_kept(actor, target, new_role=new_role, new_is_active=new_is_active)

    for field, value in changes.items():
        setattr(target, field, value)
    target.sync_staff_flags()
    target.save()
    if not target.is_active:
        revoke_tokens(target)
    return target


def deactivate_user(actor: User, target: User) -> None:
    """Soft delete: same safeguards as a PATCH with `is_active=false`."""
    update_user(actor, target, {"is_active": False})


@transaction.atomic
def set_password(target: User, password: str) -> None:
    """Store an already-validated password and revoke the user's existing tokens."""
    target.set_password(password)
    target.save(update_fields=["password"])
    revoke_tokens(target)
