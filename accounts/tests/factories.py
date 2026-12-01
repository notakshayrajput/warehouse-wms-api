"""Small helpers shared by the API test suites."""

from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from accounts.models import User

TEST_PASSWORD = "Correct-Horse-Battery-42"


def make_user(username: str, role: str, *, is_active: bool = True) -> User:
    user = User(username=username, role=role, is_active=is_active)
    user.set_password(TEST_PASSWORD)
    user.sync_staff_flags()
    user.save()
    return user


def client_for(user: User) -> APIClient:
    """An APIClient authenticated with a real token (exercises TokenAuthentication)."""
    token, _ = Token.objects.get_or_create(user=user)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
    return client
