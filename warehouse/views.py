from django.db.models import Prefetch, Q, QuerySet
from rest_framework import generics, status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAuditorOrAdmin, IsTechnicianOrAdmin
from warehouse import dashboard, services
from warehouse.models import Location, Movement, Pallet, Shuttle
from warehouse.serializers import (
    LoadRequestSerializer,
    LocationSerializer,
    MovementSerializer,
    PalletSerializer,
    ShuttleSerializer,
    UnloadRequestSerializer,
)

MAX_LIST_SIZE = 200
PALLET_RELATIONS = ("location", "stored_location", "loaded_by", "unloaded_by")


def int_query_param(request: Request, name: str, default: int, minimum: int, maximum: int) -> int:
    """Read an optional bounded integer query parameter, or raise a 400 naming it."""
    raw = request.query_params.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ValidationError({name: ["Must be an integer."]}) from None
    if not minimum <= value <= maximum:
        raise ValidationError({name: [f"Must be between {minimum} and {maximum}."]})
    return value


class LocationListView(APIView):
    def get(self, request: Request) -> Response:
        in_stock = Pallet.objects.filter(status=Pallet.Status.IN_STOCK).select_related(
            *PALLET_RELATIONS
        )
        locations = Location.objects.order_by("row", "column").prefetch_related(
            Prefetch("pallets", queryset=in_stock, to_attr="current_pallets")
        )
        return Response(LocationSerializer(locations, many=True).data)


class PalletListView(generics.ListAPIView):
    serializer_class = PalletSerializer
    STATUS_FILTERS = {"IN_STOCK", "UNLOADED", "ALL"}

    def get_queryset(self) -> QuerySet[Pallet]:
        status_filter = (self.request.query_params.get("status") or "IN_STOCK").upper()
        if status_filter not in self.STATUS_FILTERS:
            raise ValidationError({"status": ["Use IN_STOCK, UNLOADED or ALL."]})

        queryset = Pallet.objects.select_related(*PALLET_RELATIONS).order_by("-loaded_at", "-id")
        if status_filter != "ALL":
            queryset = queryset.filter(status=status_filter)

        search = (self.request.query_params.get("search") or "").strip()
        if search:
            queryset = queryset.filter(
                Q(pallet_number__icontains=search)
                | Q(barcode__icontains=search)
                | Q(product_name__icontains=search)
            )
        return queryset[:MAX_LIST_SIZE]


class PalletDetailView(generics.RetrieveAPIView):
    serializer_class = PalletSerializer
    queryset = Pallet.objects.select_related(*PALLET_RELATIONS)


class LoadView(APIView):
    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request: Request) -> Response:
        serializer = LoadRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        pallet = services.load_pallet(
            pallet_number=data["pallet_number"],
            barcode=data["barcode"],
            product_name=data["product_name"],
            quantity=data["quantity"],
            location_code=data["location"],
            user=request.user,
        )
        return Response(PalletSerializer(pallet).data, status=status.HTTP_201_CREATED)


class UnloadView(APIView):
    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request: Request) -> Response:
        serializer = UnloadRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        pallet = services.unload_pallet(
            location_code=serializer.validated_data["location"], user=request.user
        )
        return Response(PalletSerializer(pallet).data)


class MovementListView(APIView):
    def get(self, request: Request) -> Response:
        limit = int_query_param(request, "limit", default=50, minimum=1, maximum=MAX_LIST_SIZE)
        movements = Movement.objects.select_related("pallet", "location", "performed_by").order_by(
            "-created_at", "-id"
        )[:limit]
        return Response(MovementSerializer(movements, many=True).data)


class ShuttleView(APIView):
    def get(self, request: Request) -> Response:
        shuttle = Shuttle.objects.order_by("id").first()
        if shuttle is None:
            raise NotFound("No shuttle is configured. Run `python manage.py seed_demo`.")
        return Response(ShuttleSerializer(shuttle).data)


class DashboardSummaryView(APIView):
    permission_classes = [IsAuditorOrAdmin]

    def get(self, request: Request) -> Response:
        return Response(dashboard.build_summary())


class DashboardHistoryView(APIView):
    permission_classes = [IsAuditorOrAdmin]

    def get(self, request: Request) -> Response:
        days = int_query_param(request, "days", default=7, minimum=1, maximum=31)
        return Response(dashboard.build_history(days))
