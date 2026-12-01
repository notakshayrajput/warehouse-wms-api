from typing import Any

from django.core.validators import RegexValidator
from rest_framework import serializers

from warehouse.models import Location, Movement, Pallet, Shuttle

# ---- Output shapes -------------------------------------------------------


class PalletSerializer(serializers.ModelSerializer):
    location = serializers.SlugRelatedField(slug_field="code", read_only=True)
    stored_location = serializers.SlugRelatedField(slug_field="code", read_only=True)
    loaded_by = serializers.SlugRelatedField(slug_field="username", read_only=True)
    unloaded_by = serializers.SlugRelatedField(slug_field="username", read_only=True)

    class Meta:
        model = Pallet
        fields = [
            "id",
            "pallet_number",
            "barcode",
            "product_name",
            "quantity",
            "status",
            "location",
            "stored_location",
            "loaded_at",
            "loaded_by",
            "unloaded_at",
            "unloaded_by",
        ]
        read_only_fields = fields


class LocationSerializer(serializers.ModelSerializer):
    """Expects `current_pallets` prefetched (see LocationListView)."""

    occupied = serializers.SerializerMethodField()
    pallet = serializers.SerializerMethodField()

    class Meta:
        model = Location
        fields = ["code", "column", "row", "is_transfer_point", "occupied", "pallet"]
        read_only_fields = fields

    @staticmethod
    def _current_pallet(location: Location) -> Pallet | None:
        pallets = getattr(location, "current_pallets", None)
        if pallets is None:
            return location.pallets.filter(status=Pallet.Status.IN_STOCK).first()
        return pallets[0] if pallets else None

    def get_occupied(self, location: Location) -> bool:
        return self._current_pallet(location) is not None

    def get_pallet(self, location: Location) -> dict[str, Any] | None:
        pallet = self._current_pallet(location)
        return PalletSerializer(pallet).data if pallet else None


class MovementSerializer(serializers.ModelSerializer):
    pallet_id = serializers.IntegerField(read_only=True)
    pallet_number = serializers.CharField(source="pallet.pallet_number", read_only=True)
    barcode = serializers.CharField(source="pallet.barcode", read_only=True)
    product_name = serializers.CharField(source="pallet.product_name", read_only=True)
    quantity = serializers.IntegerField(source="pallet.quantity", read_only=True)
    location = serializers.SlugRelatedField(slug_field="code", read_only=True)
    performed_by = serializers.SlugRelatedField(slug_field="username", read_only=True)

    class Meta:
        model = Movement
        fields = [
            "id",
            "movement_type",
            "pallet_id",
            "pallet_number",
            "barcode",
            "product_name",
            "quantity",
            "location",
            "performed_by",
            "created_at",
        ]
        read_only_fields = fields


class ShuttleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shuttle
        fields = ["identifier", "status", "battery_percent", "updated_at"]
        read_only_fields = fields


# ---- Operation inputs ----------------------------------------------------
# CharField trims surrounding whitespace by default, so length/regex checks
# run on the trimmed value.


class LocationCodeField(serializers.CharField):
    """Case-insensitive location code ("b2" -> "B2"); existence is checked by the service."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(max_length=8, **kwargs)

    def to_internal_value(self, data: Any) -> str:
        return super().to_internal_value(data).upper()


class LoadRequestSerializer(serializers.Serializer):
    pallet_number = serializers.CharField(
        max_length=32,
        validators=[
            RegexValidator(
                r"^[A-Za-z0-9_-]+$",
                "Use only letters, digits, hyphens and underscores.",
            )
        ],
    )
    barcode = serializers.CharField(
        min_length=4,
        max_length=64,
        validators=[RegexValidator(r"^[A-Za-z0-9-]+$", "Use only letters, digits and hyphens.")],
    )
    product_name = serializers.CharField(max_length=100)
    quantity = serializers.IntegerField(min_value=1, max_value=100_000)
    location = LocationCodeField()

    def validate_pallet_number(self, value: str) -> str:
        return value.upper()


class UnloadRequestSerializer(serializers.Serializer):
    location = LocationCodeField()
