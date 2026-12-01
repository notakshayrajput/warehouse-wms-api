from django.urls import path

from warehouse import views

urlpatterns = [
    path("locations/", views.LocationListView.as_view(), name="location-list"),
    path("pallets/", views.PalletListView.as_view(), name="pallet-list"),
    path("pallets/<int:pk>/", views.PalletDetailView.as_view(), name="pallet-detail"),
    path("operations/load/", views.LoadView.as_view(), name="operation-load"),
    path("operations/unload/", views.UnloadView.as_view(), name="operation-unload"),
    path("movements/", views.MovementListView.as_view(), name="movement-list"),
    path("shuttle/", views.ShuttleView.as_view(), name="shuttle"),
    path("dashboard/summary/", views.DashboardSummaryView.as_view(), name="dashboard-summary"),
    path("dashboard/history/", views.DashboardHistoryView.as_view(), name="dashboard-history"),
]
