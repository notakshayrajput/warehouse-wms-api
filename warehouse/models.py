from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

COLUMNS = "ABCDE"
ROWS = range(1, 6)
TRANSFER_POINT_CODE = "A1"
STORAGE_CAPACITY = len(COLUMNS) * len(ROWS) - 1  # every cell except the transfer point


class Location(models.Model):
    """One cell of the 5x5 floor grid, e.g. "B2"."""

    code = models.CharField(max_length=2, unique=True)
    column = models.CharField(max_length=1)
    row = models.PositiveSmallIntegerField()
    is_transfer_point = models.BooleanField(default=False)

    class Meta:
        ordering = ["row", "column"]

    def __str__(self) -> str:
        return self.code


class Pallet(models.Model):
    """A pallet's stay in the warehouse. Every load creates a new record, so the
    same pallet number may come back later; only IN_STOCK pallets must be unique."""

    class Status(models.TextChoices):
        IN_STOCK = "IN_STOCK", "In stock"
        UNLOADED = "UNLOADED", "Unloaded"

    pallet_number = models.CharField(max_length=32)
    barcode = models.CharField(max_length=64)
    product_name = models.CharField(max_length=100)
    quantity = models.PositiveIntegerField()
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.IN_STOCK, db_index=True
    )
    # Current location while in stock; cleared on unload.
    location = models.ForeignKey(
        Location, null=True, blank=True, on_delete=models.PROTECT, related_name="pallets"
    )
    # Where the pallet was stored; kept after unload for history.
    stored_location = models.ForeignKey(
        Location, on_delete=models.PROTECT, related_name="stored_pallets"
    )
    loaded_at = models.DateTimeField(default=timezone.now)
    loaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    unloaded_at = models.DateTimeField(null=True, blank=True)
    unloaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        ordering = ["-loaded_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["location"],
                condition=Q(status="IN_STOCK"),
                name="one_in_stock_pallet_per_location",
            ),
            models.UniqueConstraint(
                fields=["pallet_number"],
                condition=Q(status="IN_STOCK"),
                name="unique_in_stock_pallet_number",
            ),
            models.UniqueConstraint(
                fields=["barcode"],
                condition=Q(status="IN_STOCK"),
                name="unique_in_stock_barcode",
            ),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="pallet_quantity_positive"),
        ]

    def __str__(self) -> str:
        return f"{self.pallet_number} ({self.status})"


class Movement(models.Model):
    """Audit trail entry written by every load and unload."""

    class Type(models.TextChoices):
        LOAD = "LOAD", "Load"
        UNLOAD = "UNLOAD", "Unload"

    movement_type = models.CharField(max_length=8, choices=Type.choices)
    pallet = models.ForeignKey(Pallet, on_delete=models.PROTECT, related_name="movements")
    # The storage location involved (destination of a load, source of an unload).
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="movements")
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"{self.movement_type} {self.pallet_id} @ {self.location_id}"


class Shuttle(models.Model):
    """Display-only shuttle state; the brief needs its status, not a simulation."""

    class Status(models.TextChoices):
        IDLE = "IDLE", "Idle"
        BUSY = "BUSY", "Busy"
        CHARGING = "CHARGING", "Charging"
        ERROR = "ERROR", "Error"
        OFFLINE = "OFFLINE", "Offline"

    identifier = models.CharField(max_length=32, unique=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.IDLE)
    battery_percent = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(100)]
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(battery_percent__gte=0) & Q(battery_percent__lte=100),
                name="shuttle_battery_0_100",
            ),
        ]

    def __str__(self) -> str:
        return self.identifier
