from typing import Any

from django.core.management.base import BaseCommand

from accounts.demo_users import ensure_demo_users
from accounts.models import User
from warehouse.seeding import ensure_locations, ensure_shuttle, seed_sample_history


class Command(BaseCommand):
    help = (
        "Idempotently create grid locations, the shuttle, EVAL_* demo users and "
        "(on an empty pallet table only) 7 days of sample history. Never deletes data."
    )

    def handle(self, *args: Any, **options: Any) -> None:
        created_locations = ensure_locations()
        self.stdout.write(f"Locations: {created_locations} created (25 expected in total).")

        shuttle_created = ensure_shuttle()
        self.stdout.write(
            f"Shuttle SHUTTLE-01: {'created' if shuttle_created else 'already present'}."
        )

        users, warnings = ensure_demo_users()
        for warning in warnings:
            self.stderr.write(self.style.WARNING(warning))
        for role, user in users.items():
            self.stdout.write(f"Demo user ready: {user.username} ({role}).")

        in_stock = seed_sample_history(technician=users.get(User.Role.TECHNICIAN))
        if in_stock:
            self.stdout.write(f"Sample history created; {in_stock} pallets in stock.")
        else:
            self.stdout.write("Pallets already exist; sample history left untouched.")
        self.stdout.write(self.style.SUCCESS("seed_demo finished."))
