from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient, APITestCase

from accounts.models import User
from accounts.tests.factories import TEST_PASSWORD, client_for, make_user

LOGIN_URL = "/api/auth/login/"
ME_URL = "/api/auth/me/"
USER_FIELDS = {
    "id",
    "username",
    "first_name",
    "last_name",
    "role",
    "is_active",
    "last_login",
    "date_joined",
}


class LoginTests(APITestCase):
    def setUp(self) -> None:
        self.user = make_user("tech1", User.Role.TECHNICIAN)

    def test_login_returns_token_and_user(self) -> None:
        response = self.client.post(LOGIN_URL, {"username": "tech1", "password": TEST_PASSWORD})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["token"], Token.objects.get(user=self.user).key)
        self.assertEqual(set(response.data["user"]), USER_FIELDS)
        self.assertEqual(response.data["user"]["role"], "TECHNICIAN")
        self.assertIsNotNone(response.data["user"]["last_login"])

    def test_wrong_password_is_rejected(self) -> None:
        response = self.client.post(LOGIN_URL, {"username": "tech1", "password": "wrong-pass-1"})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data, {"detail": "Invalid username or password."})

    def test_inactive_user_cannot_log_in(self) -> None:
        make_user("gone", User.Role.AUDITOR, is_active=False)

        response = self.client.post(LOGIN_URL, {"username": "gone", "password": TEST_PASSWORD})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["detail"], "Invalid username or password.")

    def test_missing_fields_are_field_errors(self) -> None:
        response = self.client.post(LOGIN_URL, {})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("username", response.data)
        self.assertIn("password", response.data)

    def test_stale_token_header_does_not_block_login(self) -> None:
        self.client.credentials(HTTP_AUTHORIZATION="Token not-a-real-token")

        response = self.client.post(LOGIN_URL, {"username": "tech1", "password": TEST_PASSWORD})

        self.assertEqual(response.status_code, status.HTTP_200_OK)


class SessionTests(APITestCase):
    def test_me_requires_authentication(self) -> None:
        self.assertEqual(APIClient().get(ME_URL).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_me_returns_current_user(self) -> None:
        user = make_user("auditor1", User.Role.AUDITOR)

        response = client_for(user).get(ME_URL)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["username"], "auditor1")
        self.assertEqual(response.data["role"], "AUDITOR")

    def test_logout_revokes_token(self) -> None:
        client = client_for(make_user("tech2", User.Role.TECHNICIAN))

        self.assertEqual(client.post("/api/auth/logout/").status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(client.get(ME_URL).status_code, status.HTTP_401_UNAUTHORIZED)


class HealthTests(APITestCase):
    def test_health_is_public(self) -> None:
        response = self.client.get("/health/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json(), {"status": "ok"})
