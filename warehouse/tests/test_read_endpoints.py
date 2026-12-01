from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User
from accounts.tests.factories import client_for, make_user
from warehouse import services
from warehouse.seeding import ensure_shuttle


def load(code: str, number: str, product: str = "Rice 10kg") -> None:
    services.load_pallet(
        pallet_number=number,
        barcode=f"BC-{number}",
        product_name=product,
        quantity=10,
        location_code=code,
        user=None,
    )


class ReadEndpointTests(APITestCase):
    """Every authenticated role may read the map, pallets, movements and shuttle."""

    def setUp(self) -> None:
        self.client = client_for(make_user("auditor", User.Role.AUDITOR))

    def test_locations_are_the_full_grid_in_row_then_column_order(self) -> None:
        load("C2", "P-1")

        response = self.client.get("/api/locations/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        codes = [cell["code"] for cell in response.data]
        self.assertEqual(codes[:6], ["A1", "B1", "C1", "D1", "E1", "A2"])
        self.assertEqual(len(codes), 25)
        a1 = response.data[0]
        self.assertTrue(a1["is_transfer_point"])
        self.assertFalse(a1["occupied"])
        c2 = next(cell for cell in response.data if cell["code"] == "C2")
        self.assertTrue(c2["occupied"])
        self.assertEqual(c2["pallet"]["pallet_number"], "P-1")

    def test_pallet_list_filters(self) -> None:
        load("B2", "P-1", "Rice 10kg")
        load("B3", "P-2", "Olive Oil")
        services.unload_pallet(location_code="B3", user=None)

        def numbers(query: str) -> list[str]:
            response = self.client.get(f"/api/pallets/{query}")
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            return [p["pallet_number"] for p in response.data]

        self.assertEqual(numbers(""), ["P-1"])
        self.assertEqual(numbers("?status=UNLOADED"), ["P-2"])
        self.assertEqual(numbers("?status=ALL"), ["P-2", "P-1"])  # newest first
        self.assertEqual(numbers("?status=ALL&search=olive"), ["P-2"])
        self.assertEqual(self.client.get("/api/pallets/?status=LOST").status_code,
                         status.HTTP_400_BAD_REQUEST)

    def test_pallet_detail_and_404(self) -> None:
        load("B2", "P-1")
        pallet_id = self.client.get("/api/pallets/").data[0]["id"]

        self.assertEqual(self.client.get(f"/api/pallets/{pallet_id}/").data["location"], "B2")
        self.assertEqual(self.client.get("/api/pallets/9999/").status_code,
                         status.HTTP_404_NOT_FOUND)

    def test_movements_newest_first_with_limit(self) -> None:
        load("B2", "P-1")
        services.unload_pallet(location_code="B2", user=None)

        response = self.client.get("/api/movements/?limit=1")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["movement_type"], "UNLOAD")
        self.assertEqual(response.data[0]["location"], "B2")
        self.assertEqual(response.data[0]["pallet_number"], "P-1")
        self.assertEqual(self.client.get("/api/movements/?limit=500").status_code,
                         status.HTTP_400_BAD_REQUEST)

    def test_shuttle(self) -> None:
        ensure_shuttle()

        response = self.client.get("/api/shuttle/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["identifier"], "SHUTTLE-01")
        self.assertEqual(response.data["status"], "IDLE")
        self.assertEqual(response.data["battery_percent"], 87)
