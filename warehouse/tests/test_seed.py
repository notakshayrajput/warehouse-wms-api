import os
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import TestCase

from accounts.models import User
from warehouse.models import Location, Movement, Pallet, Shuttle

DEMO_ENV = {
    "EVAL_ADMIN_USERNAME": "demo_admin",
    "EVAL_ADMIN_PASSWORD": "Admin-Test-Pass-001",
    "EVAL_AUDITOR_USERNAME": "demo_auditor",
    "EVAL_AUDITOR_PASSWORD": "Audit-Test-Pass-002",
    "EVAL_TECHNICIAN_USERNAME": "demo_technician",
    "EVAL_TECHNICIAN_PASSWORD": "Tech-Test-Pass-0003",
}


def run_seed() -> str:
    out, err = StringIO(), StringIO()
    call_command("seed_demo", stdout=out, stderr=err)
    return out.getvalue() + err.getvalue()


def counts() -> dict[str, int]:
    return {
        "users": User.objects.count(),
        "locations": Location.objects.count(),
        "shuttles": Shuttle.objects.count(),
        "pallets": Pallet.objects.count(),
        "movements": Movement.objects.count(),
    }


class SeedDemoTests(TestCase):
    @mock.patch.dict(os.environ, DEMO_ENV)
    def test_seed_is_idempotent_and_reads_users_from_env(self) -> None:
        run_seed()
        first = counts()
        run_seed()

        self.assertEqual(counts(), first)
        self.assertEqual(first["users"], 3)
        self.assertEqual(first["locations"], 25)
        self.assertEqual(first["shuttles"], 1)

        for role, prefix in (
            ("ADMIN", "ADMIN"),
            ("AUDITOR", "AUDITOR"),
            ("TECHNICIAN", "TECHNICIAN"),
        ):
            user = User.objects.get(username=DEMO_ENV[f"EVAL_{prefix}_USERNAME"])
            self.assertEqual(user.role, role)
            self.assertTrue(user.check_password(DEMO_ENV[f"EVAL_{prefix}_PASSWORD"]))
        admin = User.objects.get(username="demo_admin")
        self.assertTrue(admin.is_staff and admin.is_superuser)

    @mock.patch.dict(os.environ, DEMO_ENV)
    def test_sample_history_is_realistic(self) -> None:
        run_seed()

        in_stock = Pallet.objects.filter(status=Pallet.Status.IN_STOCK)
        self.assertTrue(10 <= in_stock.count() <= 14)
        self.assertFalse(Pallet.objects.filter(stored_location__code="A1").exists())
        self.assertEqual(
            Movement.objects.filter(movement_type="LOAD").count(), Pallet.objects.count()
        )
        technician = User.objects.get(username="demo_technician")
        self.assertFalse(Movement.objects.exclude(performed_by=technician).exists())

    @mock.patch.dict(os.environ, DEMO_ENV)
    def test_seed_repairs_demo_user_without_touching_other_data(self) -> None:
        run_seed()
        User.objects.filter(username="demo_auditor").update(is_active=False, role="TECHNICIAN")
        pallets_before = Pallet.objects.count()

        run_seed()

        auditor = User.objects.get(username="demo_auditor")
        self.assertTrue(auditor.is_active)
        self.assertEqual(auditor.role, "AUDITOR")
        self.assertEqual(Pallet.objects.count(), pallets_before)

    def test_missing_env_skips_users_with_warning(self) -> None:
        clean_env = {k: v for k, v in os.environ.items() if not k.startswith("EVAL_")}
        with mock.patch.dict(os.environ, clean_env, clear=True):
            output = run_seed()

        self.assertIn("Skipping ADMIN demo user", output)
        self.assertFalse(User.objects.exists())
        self.assertEqual(Location.objects.count(), 25)
