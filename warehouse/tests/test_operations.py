from typing import Any

from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from accounts.models import User
from accounts.tests.factories import client_for, make_user
from warehouse.models import Movement, Pallet

LOAD_URL = "/api/operations/load/"
UNLOAD_URL = "/api/operations/unload/"


def load_payload(**overrides: Any) -> dict[str, Any]:
    payload = {
        "pallet_number": "plt-100",
        "barcode": "4006381333931",
        "product_name": "  Canned Beans  ",
        "quantity": 40,
        "location": "b2",
    }
    payload.update(overrides)
    return payload


class OperationPermissionTests(APITestCase):
    def test_auditor_cannot_load_or_unload(self) -> None:
        client = client_for(make_user("auditor", User.Role.AUDITOR))

        load = client.post(LOAD_URL, load_payload())
        unload = client.post(UNLOAD_URL, {"location": "B2"})

        self.assertEqual(load.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(unload.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Pallet.objects.exists())

    def test_unauthenticated_is_401(self) -> None:
        response = APIClient().post(LOAD_URL, load_payload(), format="json")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_admin_can_load(self) -> None:
        client = client_for(make_user("boss", User.Role.ADMIN))

        self.assertEqual(client.post(LOAD_URL, load_payload()).status_code,
                         status.HTTP_201_CREATED)


class LoadTests(APITestCase):
    def setUp(self) -> None:
        self.tech = make_user("tech", User.Role.TECHNICIAN)
        self.client = client_for(self.tech)

    def test_load_creates_pallet_and_movement(self) -> None:
        response = self.client.post(LOAD_URL, load_payload())

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        data = response.data
        self.assertEqual(data["pallet_number"], "PLT-100")  # stored uppercase
        self.assertEqual(data["product_name"], "Canned Beans")  # trimmed
        self.assertEqual(data["status"], "IN_STOCK")
        self.assertEqual(data["location"], "B2")
        self.assertEqual(data["stored_location"], "B2")
        self.assertEqual(data["loaded_by"], "tech")
        self.assertIsNone(data["unloaded_at"])

        movement = Movement.objects.get()
        self.assertEqual(movement.movement_type, Movement.Type.LOAD)
        self.assertEqual(movement.pallet_id, data["id"])
        self.assertEqual(movement.location.code, "B2")
        self.assertEqual(movement.performed_by, self.tech)

    def test_load_to_transfer_point_is_rejected(self) -> None:
        response = self.client.post(LOAD_URL, load_payload(location="A1"))

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data["location"], ["A1 is the transfer point and cannot store pallets."]
        )

    def test_load_to_unknown_location_is_rejected(self) -> None:
        response = self.client.post(LOAD_URL, load_payload(location="Z9"))

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("location", response.data)

    def test_load_to_occupied_location_conflicts(self) -> None:
        self.client.post(LOAD_URL, load_payload())

        response = self.client.post(
            LOAD_URL, load_payload(pallet_number="PLT-200", barcode="9999000011")
        )

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(response.data["detail"], "Location B2 is already occupied.")
        self.assertEqual(Pallet.objects.count(), 1)

    def test_duplicate_in_stock_identifiers_conflict(self) -> None:
        self.client.post(LOAD_URL, load_payload())
        cases = {
            "pallet number (any case)": load_payload(location="C3", barcode="1111222233"),
            "barcode": load_payload(location="C3", pallet_number="PLT-999"),
        }
        for name, payload in cases.items():
            with self.subTest(name):
                response = self.client.post(LOAD_URL, payload)
                self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
                self.assertIn("already in stock", response.data["detail"])
        self.assertEqual(Movement.objects.count(), 1)

    def test_identifiers_can_be_reused_after_unload(self) -> None:
        first = self.client.post(LOAD_URL, load_payload()).data
        self.client.post(UNLOAD_URL, {"location": "B2"})

        response = self.client.post(LOAD_URL, load_payload(location="D4"))

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertNotEqual(response.data["id"], first["id"])  # a new pallet record
        self.assertEqual(Pallet.objects.filter(pallet_number="PLT-100").count(), 2)

    def test_field_validation(self) -> None:
        cases = {
            "quantity zero": ("quantity", load_payload(quantity=0)),
            "quantity too large": ("quantity", load_payload(quantity=100_001)),
            "quantity not integer": ("quantity", load_payload(quantity=2.5)),
            "pallet number bad chars": ("pallet_number", load_payload(pallet_number="PLT 1!")),
            "pallet number too long": ("pallet_number", load_payload(pallet_number="P" * 33)),
            "barcode too short": ("barcode", load_payload(barcode="123")),
            "barcode bad chars": ("barcode", load_payload(barcode="12_34")),
            "product blank": ("product_name", load_payload(product_name="   ")),
            "product too long": ("product_name", load_payload(product_name="x" * 101)),
            "location missing": ("location", {**load_payload(), "location": ""}),
        }
        for name, (field, payload) in cases.items():
            with self.subTest(name):
                response = self.client.post(LOAD_URL, payload)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn(field, response.data)
        self.assertFalse(Pallet.objects.exists())


class UnloadTests(APITestCase):
    def setUp(self) -> None:
        self.tech = make_user("tech", User.Role.TECHNICIAN)
        self.client = client_for(self.tech)

    def test_unload_empty_location_conflicts(self) -> None:
        response = self.client.post(UNLOAD_URL, {"location": "C3"})

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(response.data["detail"], "Location C3 is empty.")

    def test_unload_transfer_point_is_rejected(self) -> None:
        response = self.client.post(UNLOAD_URL, {"location": "a1"})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_unload_removes_pallet_from_stock(self) -> None:
        pallet_id = self.client.post(LOAD_URL, load_payload(location="E5")).data["id"]

        response = self.client.post(UNLOAD_URL, {"location": "e5"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["id"], pallet_id)
        self.assertEqual(response.data["status"], "UNLOADED")
        self.assertIsNone(response.data["location"])
        self.assertEqual(response.data["stored_location"], "E5")
        self.assertEqual(response.data["unloaded_by"], "tech")
        self.assertIsNotNone(response.data["unloaded_at"])

        unload = Movement.objects.get(movement_type=Movement.Type.UNLOAD)
        self.assertEqual((unload.pallet_id, unload.location.code), (pallet_id, "E5"))
        cell = next(c for c in self.client.get("/api/locations/").data if c["code"] == "E5")
        self.assertFalse(cell["occupied"])
