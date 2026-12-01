"""Dashboard statistics: current summary and daily occupancy history."""
from datetime import date, datetime, time, timedelta
from datetime import timezone as dt_timezone
from typing import Any

from django.db.models import Q, Sum
from django.utils import timezone

from warehouse.models import STORAGE_CAPACITY, Movement, Pallet
from warehouse.serializers import PalletSerializer

HISTORY_DEFINITION = (
    "For each UTC calendar day, 'occupied' is the number of pallets in stock at the end "
    "of that day (23:59:59.999 UTC), or right now for today, derived from each pallet's "
    f"loaded_at/unloaded_at timestamps. 'free' = {STORAGE_CAPACITY} - occupied. 'loads' and "
    "'unloads' count the movements recorded during that UTC day. Today's value therefore "
    "always matches the live warehouse map."
)


def _day_start(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=dt_timezone.utc)


def occupied_at(moment: datetime) -> int:
    """Number of pallets that were in stock at `moment`."""
    return (
        Pallet.objects.filter(loaded_at__lte=moment)
        .filter(Q(unloaded_at__isnull=True) | Q(unloaded_at__gt=moment))
        .count()
    )


def build_summary(now: datetime | None = None) -> dict[str, Any]:
    now = now or timezone.now()
    today_start = _day_start(now.astimezone(dt_timezone.utc).date())
    in_stock = Pallet.objects.filter(status=Pallet.Status.IN_STOCK)
    occupied = in_stock.count()
    today_movements = Movement.objects.filter(created_at__gte=today_start)
    oldest = (
        in_stock.select_related("location", "stored_location", "loaded_by", "unloaded_by")
        .order_by("loaded_at", "id")
        .first()
    )
    return {
        "total_storage": STORAGE_CAPACITY,
        "occupied": occupied,
        "free": STORAGE_CAPACITY - occupied,
        "occupancy_percent": round(occupied * 100 / STORAGE_CAPACITY, 1),
        "total_quantity": in_stock.aggregate(total=Sum("quantity"))["total"] or 0,
        "distinct_products": in_stock.values("product_name").distinct().count(),
        "loads_today": today_movements.filter(movement_type=Movement.Type.LOAD).count(),
        "unloads_today": today_movements.filter(movement_type=Movement.Type.UNLOAD).count(),
        "oldest_pallet": PalletSerializer(oldest).data if oldest else None,
    }


def build_history(days: int, now: datetime | None = None) -> dict[str, Any]:
    """Daily rows for the last `days` UTC days, oldest first, ending with today."""
    now = now or timezone.now()
    today = now.astimezone(dt_timezone.utc).date()
    rows = []
    for offset in range(days - 1, -1, -1):
        day = today - timedelta(days=offset)
        start = _day_start(day)
        end = start + timedelta(days=1)
        snapshot = now if day == today else end - timedelta(microseconds=1)
        occupied = occupied_at(snapshot)
        movements = Movement.objects.filter(created_at__gte=start, created_at__lt=end)
        rows.append(
            {
                "date": day.isoformat(),
                "occupied": occupied,
                "free": STORAGE_CAPACITY - occupied,
                "loads": movements.filter(movement_type=Movement.Type.LOAD).count(),
                "unloads": movements.filter(movement_type=Movement.Type.UNLOAD).count(),
            }
        )
    return {"days": rows, "definition": HISTORY_DEFINITION}
