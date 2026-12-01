from django.contrib import admin

from config.readonly_admin import ReadOnlyAdminMixin
from warehouse.models import Location, Movement, Pallet, Shuttle


@admin.register(Location)
class LocationAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ("code", "column", "row", "is_transfer_point")


@admin.register(Pallet)
class PalletAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = (
        "pallet_number",
        "barcode",
        "product_name",
        "quantity",
        "status",
        "location",
        "stored_location",
        "loaded_at",
        "unloaded_at",
    )
    list_filter = ("status",)
    search_fields = ("pallet_number", "barcode", "product_name")


@admin.register(Movement)
class MovementAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ("movement_type", "pallet", "location", "performed_by", "created_at")
    list_filter = ("movement_type",)


@admin.register(Shuttle)
class ShuttleAdmin(admin.ModelAdmin):
    """Editable: shuttle status has no business rules, and this lets an admin demo changes."""

    list_display = ("identifier", "status", "battery_percent", "updated_at")
