"""Create the fixed 5x5 grid so the API is usable straight after `migrate`.

`seed_demo` also ensures these rows (get_or_create), so either path is safe.
"""
from django.db import migrations

COLUMNS = "ABCDE"
ROWS = range(1, 6)
TRANSFER_POINT_CODE = "A1"


def create_locations(apps, schema_editor):
    Location = apps.get_model("warehouse", "Location")
    for row in ROWS:
        for column in COLUMNS:
            code = f"{column}{row}"
            Location.objects.get_or_create(
                code=code,
                defaults={
                    "column": column,
                    "row": row,
                    "is_transfer_point": code == TRANSFER_POINT_CODE,
                },
            )


class Migration(migrations.Migration):
    dependencies = [("warehouse", "0001_initial")]

    operations = [migrations.RunPython(create_locations, migrations.RunPython.noop)]
