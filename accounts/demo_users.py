"""Demo accounts whose credentials come only from EVAL_* environment variables."""
import os
from dataclasses import dataclass

from accounts.models import User


@dataclass(frozen=True)
class DemoAccount:
    role: str
    username_var: str
    password_var: str


DEMO_ACCOUNTS = (
    DemoAccount(User.Role.ADMIN, "EVAL_ADMIN_USERNAME", "EVAL_ADMIN_PASSWORD"),
    DemoAccount(User.Role.AUDITOR, "EVAL_AUDITOR_USERNAME", "EVAL_AUDITOR_PASSWORD"),
    DemoAccount(User.Role.TECHNICIAN, "EVAL_TECHNICIAN_USERNAME", "EVAL_TECHNICIAN_PASSWORD"),
)


def ensure_demo_users() -> tuple[dict[str, User], list[str]]:
    """Create or update each demo account that has both env vars set.

    Returns the users by role and a warning per skipped account. There is no
    default password: a missing variable means the account is skipped.
    """
    users: dict[str, User] = {}
    warnings: list[str] = []
    for account in DEMO_ACCOUNTS:
        username = os.environ.get(account.username_var, "").strip()
        password = os.environ.get(account.password_var, "")
        if not username or not password:
            warnings.append(
                f"Skipping {account.role} demo user: set {account.username_var} "
                f"and {account.password_var}."
            )
            continue
        is_admin = account.role == User.Role.ADMIN
        user, _ = User.objects.update_or_create(
            username=username,
            defaults={
                "role": account.role,
                "is_active": True,
                "is_staff": is_admin,
                "is_superuser": is_admin,
            },
        )
        user.set_password(password)
        user.save(update_fields=["password"])
        users[account.role] = user
    return users, warnings
