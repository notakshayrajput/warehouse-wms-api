from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User
from accounts.tests.factories import client_for, make_user
from warehouse import services
from warehouse.models import Pallet
from warehouse.seeding import seed_sample_history

SUMMARY_URL = "/api/dashboard/summary/"
HISTORY_URL = "/api/dashboard/history/"


def load(code: str, number: str, product: str, at: datetime | None = None) -> None:
    services.load_pallet(
        pallet_number=number,
        barcode=f"BC-{number}",
        product_name=product,
        quantity=25,
        location_code=code,
        user=None,
        at=at,
    )


class DashboardPermissionTests(APITestCase):
    def test_technician_is_forbidden(self) -> None:
        client = client_for(make_user("tech", User.Role.TECHNICIAN))

        self.assertEqual(client.get(SUMMARY_URL).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(client.get(HISTORY_URL).status_code, status.HTTP_403_FORBIDDEN)

    def test_auditor_and_admin_are_allowed(self) -> None:
        for role in (User.Role.AUDITOR, User.Role.ADMIN):
            with self.subTest(role=role):
                client = client_for(make_user(f"u-{role}", role))
                self.assertEqual(client.get(SUMMARY_URL).status_code, status.HTTP_200_OK)
                self.assertEqual(client.get(HISTORY_URL).status_code, status.HTTP_200_OK)


class DashboardTests(APITestCase):
    def setUp(self) -> None:
        self.client = client_for(make_user("auditor", User.Role.AUDITOR))

    def test_summary(self) -> None:
        three_days_ago = timezone.now() - timedelta(days=3)
        load("B2", "P-1", "Rice", at=three_days_ago)
        load("B3", "P-2", "Rice")
        load("B4", "P-3", "Oil")
        services.unload_pallet(location_code="B4", user=None)

        data = self.client.get(SUMMARY_URL).data

        self.assertEqual(data["total_storage"], 24)
        self.assertEqual((data["occupied"], data["free"]), (2, 22))
        self.assertEqual(data["occupancy_percent"], 8.3)
        self.assertEqual(data["total_quantity"], 50)
        self.assertEqual(data["distinct_products"], 1)
        self.assertEqual((data["loads_today"], data["unloads_today"]), (2, 1))
        self.assertEqual(data["oldest_pallet"]["pallet_number"], "P-1")

    def test_history_counts_end_of_day_stock(self) -> None:
        today = timezone.now().astimezone(dt_timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        # Loaded 3 days ago, unloaded 1 day ago: in stock at the end of days -3 and -2.
        load("C3", "P-OLD", "Rice", at=today - timedelta(days=3) + timedelta(hours=9))
        services.unload_pallet(
            location_code="C3", user=None, at=today - timedelta(days=1) + timedelta(hours=9)
        )
        load("D4", "P-NOW", "Oil")

        response = self.client.get(HISTORY_URL)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        days = response.data["days"]
        self.assertEqual(len(days), 7)
        self.assertEqual(days[-1]["date"], today.date().isoformat())
        self.assertEqual([d["occupied"] for d in days], [0, 0, 0, 1, 1, 0, 1])
        self.assertEqual([d["loads"] for d in days], [0, 0, 0, 1, 0, 0, 1])
        self.assertEqual([d["unloads"] for d in days], [0, 0, 0, 0, 0, 1, 0])
        self.assertTrue(all(d["free"] == 24 - d["occupied"] for d in days))
        self.assertIn("end of that day", response.data["definition"])

    def test_history_today_matches_live_map_after_seed(self) -> None:
        seed_sample_history(technician=None)

        history = self.client.get(HISTORY_URL).data["days"]
        locations = self.client.get("/api/locations/").data

        live_occupied = sum(cell["occupied"] for cell in locations)
        self.assertEqual(history[-1]["occupied"], live_occupied)
        self.assertEqual(live_occupied, Pallet.objects.filter(status="IN_STOCK").count())
        self.assertTrue(any(day["loads"] for day in history[:-1]))  # backdated history exists

    def test_history_days_parameter(self) -> None:
        self.assertEqual(len(self.client.get(f"{HISTORY_URL}?days=31").data["days"]), 31)
        for bad in ("0", "32", "abc"):
            with self.subTest(days=bad):
                response = self.client.get(f"{HISTORY_URL}?days={bad}")
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
