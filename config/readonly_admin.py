"""Django admin is for inspection only.

Every write goes through the API's services, which enforce the A1 rule, the
last-admin safeguards and the Movement audit trail. The admin bypasses all of
that, so it may view rows but never add, change or delete them.
"""

from typing import Any

from django.http import HttpRequest


class ReadOnlyAdminMixin:
    def has_add_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False
