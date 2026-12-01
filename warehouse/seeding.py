"""Idempotent demo data: grid locations, the shuttle and 7 days of sample history."""

import random
from datetime import UTC, datetime, time, timedelta

from django.db import transaction
from django.utils import timezone

from accounts.models import User
from warehouse import services
from warehouse.models import COLUMNS, ROWS, TRANSFER_POINT_CODE, Location, Pallet, Shuttle

HISTORY_SEED = 2026
HISTORY_DAYS = 7
EVENT_COUNT = 64
FINAL_STOCK_RANGE = (10, 14)

SAMPLE_PRODUCTS = (
    "Bottled Water 24x500ml",
    "Canned Tomatoes 12x400g",
    "Paper Towels 8-pack",
    "Basmati Rice 10kg",
    "Laundry Detergent 5L",
    "Olive Oil 6x1L",
    "Breakfast Cereal 12x500g",
    "Dog Food 15kg",
    "Copy Paper A4 5-ream",
    "Coffee Beans 6x1kg",
    "Plastic Crates (empty)",
    "LED Bulbs 50-pack",
)


def ensure_locations() -> int:
    """Create any missing grid cell; returns how many were created."""
    created = 0
    for row in ROWS:
        for column in COLUMNS:
            code = f"{column}{row}"
            _, was_created = Location.objects.get_or_create(
                code=code,
                defaults={
                    "column": column,
                    "row": row,
                    "is_transfer_point": code == TRANSFER_POINT_CODE,
                },
            )
            created += was_created
    return created


def ensure_shuttle() -> bool:
    """Create the single demo shuttle if missing; returns True when created."""
    _, created = Shuttle.objects.get_or_create(
        identifier="SHUTTLE-01",
        defaults={"status": Shuttle.Status.IDLE, "battery_percent": 87},
    )
    return created


class _HistorySimulation:
    """Replays random loads/unloads through the real services with backdated times."""

    def __init__(self, rng: random.Random, technician: User | None) -> None:
        self.rng = rng
        self.technician = technician
        self.storage_codes = list(
            Location.objects.filter(is_transfer_point=False)
            .order_by("row", "column")
            .values_list("code", flat=True)
        )
        self.occupied: set[str] = set()
        self.sequence = 0

    def wants_load(self, target: float) -> bool:
        count = len(self.occupied)
        if count < 3:
            return True
        if count >= 20:
            return False
        # Random walk that drifts towards `target` pallets in stock.
        return self.rng.random() < 0.5 + (target - count) * 0.1

    def load(self, at: datetime) -> None:
        free = [code for code in self.storage_codes if code not in self.occupied]
        code = self.rng.choice(free)
        self.sequence += 1
        services.load_pallet(
            pallet_number=f"PLT-{self.sequence:05d}",
            barcode=f"5900{self.sequence:08d}",
            product_name=self.rng.choice(SAMPLE_PRODUCTS),
            quantity=self.rng.randint(5, 480),
            location_code=code,
            user=self.technician,
            at=at,
        )
        self.occupied.add(code)

    def unload(self, at: datetime) -> None:
        code = self.rng.choice(sorted(self.occupied))
        services.unload_pallet(location_code=code, user=self.technician, at=at)
        self.occupied.remove(code)


def seed_sample_history(technician: User | None, now: datetime | None = None) -> int:
    """Create backdated sample history, only when no pallet exists yet.

    Returns the number of pallets left in stock (0 when skipped). Event times
    are fractions of the time span, so the sequence of operations, and hence
    the final stock level, is the same whenever the seed runs.
    """
    if Pallet.objects.exists():
        return 0

    now = now or timezone.now()
    today = now.astimezone(UTC).date()
    start = datetime.combine(today - timedelta(days=HISTORY_DAYS), time.min, tzinfo=UTC)
    span = (now - timedelta(hours=1)) - start

    rng = random.Random(HISTORY_SEED)
    sim = _HistorySimulation(rng, technician)
    fractions = sorted(rng.random() * 0.95 for _ in range(EVENT_COUNT))

    with transaction.atomic():
        for fraction in fractions:
            at = start + span * fraction
            # Stock builds up over the week (about 5 -> 13 pallets) so the chart shows a trend.
            if sim.wants_load(target=5 + 8 * fraction):
                sim.load(at)
            else:
                sim.unload(at)

        # Nudge the final stock into the target range in the last part of the span.
        low, high = FINAL_STOCK_RANGE
        at = start + span * 0.97
        while not low <= len(sim.occupied) <= high:
            at += timedelta(minutes=5)
            if len(sim.occupied) < low:
                sim.load(at)
            else:
                sim.unload(at)
    return len(sim.occupied)
