"""Stock operations. All writes to Pallet/Movement go through these functions.

Each operation runs in one transaction and locks the target Location row with
SELECT ... FOR UPDATE, so two concurrent requests for the same cell are
serialised on PostgreSQL. SQLite ignores FOR UPDATE; there the IMMEDIATE
transaction mode (config/settings.py) serialises writers instead. The partial
unique constraints on Pallet are the final safety net: an IntegrityError from
them is reported as a 409 conflict.
"""

from datetime import datetime

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from accounts.models import User
from warehouse.exceptions import Conflict
from warehouse.models import Location, Movement, Pallet

TRANSFER_POINT_MESSAGE = "A1 is the transfer point and cannot store pallets."


def _lock_storage_location(code: str) -> Location:
    """Return the storage location row for `code`, locked for this transaction."""
    code = code.strip().upper()
    location = Location.objects.select_for_update().filter(code=code).first()
    if location is None:
        raise ValidationError({"location": [f"Unknown location '{code}'."]})
    if location.is_transfer_point:
        raise ValidationError({"location": [TRANSFER_POINT_MESSAGE]})
    return location


def load_pallet(
    *,
    pallet_number: str,
    barcode: str,
    product_name: str,
    quantity: int,
    location_code: str,
    user: User | None,
    at: datetime | None = None,
) -> Pallet:
    """Palletise at A1 and shuttle the new pallet to `location_code`.

    `at` lets the demo seed backdate operations; API calls use "now".
    """
    at = at or timezone.now()
    with transaction.atomic():
        location = _lock_storage_location(location_code)
        in_stock = Pallet.objects.filter(status=Pallet.Status.IN_STOCK)

        if in_stock.filter(location=location).exists():
            raise Conflict(f"Location {location.code} is already occupied.")
        clash = in_stock.filter(pallet_number=pallet_number).select_related("location").first()
        if clash is not None:
            raise Conflict(
                f"Pallet number {pallet_number} is already in stock at {clash.location}."
            )
        clash = in_stock.filter(barcode=barcode).select_related("location").first()
        if clash is not None:
            raise Conflict(f"Barcode {barcode} is already in stock at {clash.location}.")

        try:
            # Savepoint: a constraint violation from a concurrent request must
            # not poison the outer transaction before we turn it into a 409.
            with transaction.atomic():
                pallet = Pallet.objects.create(
                    pallet_number=pallet_number,
                    barcode=barcode,
                    product_name=product_name,
                    quantity=quantity,
                    location=location,
                    stored_location=location,
                    loaded_at=at,
                    loaded_by=user,
                )
        except IntegrityError as exc:
            raise Conflict(
                "Another operation changed this location or pallet at the same time. "
                "Refresh and try again."
            ) from exc

        Movement.objects.create(
            movement_type=Movement.Type.LOAD,
            pallet=pallet,
            location=location,
            performed_by=user,
            created_at=at,
        )
    return pallet


def unload_pallet(*, location_code: str, user: User | None, at: datetime | None = None) -> Pallet:
    """Shuttle the pallet at `location_code` back to A1; it leaves stock."""
    at = at or timezone.now()
    with transaction.atomic():
        location = _lock_storage_location(location_code)
        pallet = (
            Pallet.objects.select_for_update()
            .filter(location=location, status=Pallet.Status.IN_STOCK)
            .first()
        )
        if pallet is None:
            raise Conflict(f"Location {location.code} is empty.")

        pallet.status = Pallet.Status.UNLOADED
        pallet.location = None
        pallet.unloaded_at = at
        pallet.unloaded_by = user
        pallet.save(update_fields=["status", "location", "unloaded_at", "unloaded_by"])

        Movement.objects.create(
            movement_type=Movement.Type.UNLOAD,
            pallet=pallet,
            location=location,
            performed_by=user,
            created_at=at,
        )
    return pallet
