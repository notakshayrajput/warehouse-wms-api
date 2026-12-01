"""Two loads racing on SQLite must end as success + 409 (same cell) or two successes.

A barrier inside `Pallet.objects.create` lines both threads up after their pre-checks.
With IMMEDIATE transactions the second thread is still queued at BEGIN, so the
barrier times out and the first thread carries on; without them both threads hold
read locks and one INSERT fails with "database is locked" (a 500 in the API).
"""

import threading
import uuid
from unittest import mock

from django.db import connection
from django.test import TransactionTestCase

from warehouse import services
from warehouse.models import Pallet
from warehouse.seeding import ensure_locations


class ConcurrentLoadTests(TransactionTestCase):
    def setUp(self) -> None:
        ensure_locations()  # TransactionTestCase flushes the migration-seeded grid

    def _race(self, cells: tuple[str, str]) -> list[str]:
        barrier = threading.Barrier(len(cells))
        real_create = Pallet.objects.create
        outcomes: list[str] = []

        def create_after_barrier(**fields: object) -> Pallet:
            try:
                barrier.wait(timeout=1)
            except threading.BrokenBarrierError:
                pass  # the other thread is waiting for the write lock
            return real_create(**fields)

        def load(cell: str) -> None:
            number = uuid.uuid4().hex[:8].upper()
            try:
                services.load_pallet(
                    pallet_number=number,
                    barcode=f"BC{number}",
                    product_name="Race test",
                    quantity=1,
                    location_code=cell,
                    user=None,
                )
                outcomes.append("ok")
            except Exception as exc:  # noqa: BLE001 - the test records any failure type
                outcomes.append(type(exc).__name__)
            finally:
                connection.close()  # each thread has its own connection

        with mock.patch.object(Pallet.objects, "create", create_after_barrier):
            threads = [threading.Thread(target=load, args=(cell,)) for cell in cells]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        return sorted(outcomes)

    def test_same_cell_gives_one_success_and_one_conflict(self) -> None:
        self.assertEqual(self._race(("B2", "B2")), ["Conflict", "ok"])
        self.assertEqual(Pallet.objects.filter(location__code="B2").count(), 1)

    def test_different_cells_both_succeed(self) -> None:
        self.assertEqual(self._race(("B3", "C3")), ["ok", "ok"])
