from django.test import TestCase
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User
from accounts.services import AdminRuleViolation, ensure_admin_access_kept
from accounts.tests.factories import TEST_PASSWORD, client_for, make_user

USERS_URL = "/api/users/"
ME_URL = "/api/auth/me/"
LOGIN_URL = "/api/auth/login/"
NEW_PASSWORD = "Fresh-Password-2026"


def user_url(user: User) -> str:
    return f"{USERS_URL}{user.pk}/"


class UserAdminPermissionTests(APITestCase):
    def test_non_admin_roles_are_forbidden(self) -> None:
        for role in (User.Role.AUDITOR, User.Role.TECHNICIAN):
            with self.subTest(role=role):
                client = client_for(make_user(f"user-{role.lower()}", role))
                self.assertEqual(client.get(USERS_URL).status_code, status.HTTP_403_FORBIDDEN)
                response = client.post(
                    USERS_URL, {"username": "x", "password": NEW_PASSWORD, "role": "ADMIN"}
                )
                self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
                self.assertIn("detail", response.data)

    def test_unauthenticated_is_401(self) -> None:
        self.assertEqual(self.client.get(USERS_URL).status_code, status.HTTP_401_UNAUTHORIZED)


class UserAdminTests(APITestCase):
    def setUp(self) -> None:
        self.admin = make_user("boss", User.Role.ADMIN)
        self.client = client_for(self.admin)

    def test_list_includes_inactive_users(self) -> None:
        make_user("retired", User.Role.AUDITOR, is_active=False)

        response = self.client.get(USERS_URL)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual({u["username"] for u in response.data}, {"boss", "retired"})

    def test_create_user(self) -> None:
        payload = {
            "username": "newtech",
            "password": NEW_PASSWORD,
            "role": "TECHNICIAN",
            "first_name": "New",
        }

        response = self.client.post(USERS_URL, payload)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["role"], "TECHNICIAN")
        self.assertNotIn("password", response.data)
        self.assertTrue(User.objects.get(username="newtech").check_password(NEW_PASSWORD))

    def test_create_user_validation(self) -> None:
        make_user("Taken", User.Role.AUDITOR)
        cases = {
            "duplicate username, other case": (
                {"username": "taken", "password": NEW_PASSWORD, "role": "AUDITOR"},
                "username",
            ),
            "short password": (
                {"username": "a1", "password": "Short-1", "role": "AUDITOR"},
                "password",
            ),
            "whitespace in password": (
                {"username": "a2", "password": "has space in it 123", "role": "AUDITOR"},
                "password",
            ),
            "common password": (
                {"username": "a3", "password": "password1234", "role": "AUDITOR"},
                "password",
            ),
            "invalid role": (
                {"username": "a4", "password": NEW_PASSWORD, "role": "MANAGER"},
                "role",
            ),
        }
        for name, (payload, field) in cases.items():
            with self.subTest(name):
                response = self.client.post(USERS_URL, payload)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn(field, response.data)

    def test_patch_changes_role_and_names(self) -> None:
        user = make_user("worker", User.Role.TECHNICIAN)

        response = self.client.patch(user_url(user), {"role": "AUDITOR", "last_name": "Smith"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertEqual((user.role, user.last_name), ("AUDITOR", "Smith"))

    def test_admin_cannot_deactivate_or_demote_self(self) -> None:
        attempts = [
            ("delete", None),
            ("patch", {"is_active": False}),
            ("patch", {"role": "AUDITOR"}),
        ]
        for method, payload in attempts:
            with self.subTest(method=method, payload=payload):
                response = getattr(self.client, method)(user_url(self.admin), payload)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn("own account", response.data["detail"])
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.assertEqual(self.admin.role, User.Role.ADMIN)

    def test_last_active_admin_is_protected(self) -> None:
        # Via the API the actor is always another active admin, so the
        # last-admin rule is exercised directly on the service function.
        actor = make_user("helper", User.Role.TECHNICIAN)
        for change in ({"new_role": "ADMIN", "new_is_active": False},
                       {"new_role": "AUDITOR", "new_is_active": True}):
            with self.subTest(change=change), self.assertRaises(AdminRuleViolation):
                ensure_admin_access_kept(actor, self.admin, **change)

    def test_admin_can_deactivate_another_admin(self) -> None:
        second = make_user("boss2", User.Role.ADMIN)

        response = self.client.delete(user_url(second))

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        second.refresh_from_db()
        self.assertFalse(second.is_active)

    def test_delete_deactivates_and_revokes_tokens(self) -> None:
        tech = make_user("tech", User.Role.TECHNICIAN)
        tech_client = client_for(tech)
        self.assertEqual(tech_client.get(ME_URL).status_code, status.HTTP_200_OK)

        response = self.client.delete(user_url(tech))

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertTrue(User.objects.filter(pk=tech.pk, is_active=False).exists())
        self.assertEqual(tech_client.get(ME_URL).status_code, status.HTTP_401_UNAUTHORIZED)
        login = self.client.post(LOGIN_URL, {"username": "tech", "password": TEST_PASSWORD})
        self.assertEqual(login.status_code, status.HTTP_400_BAD_REQUEST)

    def test_patch_inactive_revokes_tokens(self) -> None:
        tech = make_user("tech", User.Role.TECHNICIAN)
        tech_client = client_for(tech)

        response = self.client.patch(user_url(tech), {"is_active": False})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(tech_client.get(ME_URL).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_set_password_revokes_tokens_and_allows_new_login(self) -> None:
        tech = make_user("tech", User.Role.TECHNICIAN)
        tech_client = client_for(tech)

        response = self.client.post(f"{user_url(tech)}set-password/", {"password": NEW_PASSWORD})

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(tech_client.get(ME_URL).status_code, status.HTTP_401_UNAUTHORIZED)
        login = self.client.post(LOGIN_URL, {"username": "tech", "password": NEW_PASSWORD})
        self.assertEqual(login.status_code, status.HTTP_200_OK)

    def test_set_password_validates(self) -> None:
        tech = make_user("tech", User.Role.TECHNICIAN)

        response = self.client.post(f"{user_url(tech)}set-password/", {"password": "tiny"})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password", response.data)

    def test_unknown_user_is_404(self) -> None:
        response = self.client.patch(f"{USERS_URL}99999/", {"role": "AUDITOR"})

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class StaffFlagTests(APITestCase):
    """/admin/ checks is_staff/is_superuser, so they must follow `role`."""

    def setUp(self) -> None:
        self.client = client_for(make_user("boss", User.Role.ADMIN))

    def test_role_change_updates_staff_flags(self) -> None:
        other = make_user("other", User.Role.ADMIN)

        self.client.patch(user_url(other), {"role": "AUDITOR"})
        other.refresh_from_db()
        self.assertFalse(other.is_staff or other.is_superuser)

        self.client.patch(user_url(other), {"role": "ADMIN"})
        other.refresh_from_db()
        self.assertTrue(other.is_staff and other.is_superuser)

    def test_created_admin_gets_staff_flags(self) -> None:
        payload = {"username": "newboss", "password": NEW_PASSWORD, "role": "ADMIN"}

        self.assertEqual(self.client.post(USERS_URL, payload).status_code,
                         status.HTTP_201_CREATED)
        created = User.objects.get(username="newboss")
        self.assertTrue(created.is_staff and created.is_superuser)


class DjangoAdminIsReadOnlyTests(TestCase):
    def setUp(self) -> None:
        self.client.force_login(make_user("boss", User.Role.ADMIN))

    def test_pallets_can_be_viewed_but_not_added(self) -> None:
        self.assertEqual(self.client.get("/admin/warehouse/pallet/").status_code, 200)
        self.assertEqual(self.client.get("/admin/warehouse/pallet/add/").status_code, 403)
        self.assertEqual(self.client.get("/admin/accounts/user/add/").status_code, 403)
