from rest_framework.routers import DefaultRouter

from django.urls import path

from .views import LedgerCatalogAPIView, LedgerEntryViewSet

router = DefaultRouter()
router.register("records", LedgerEntryViewSet, basename="ledger-record")

urlpatterns = [
    path("catalog/", LedgerCatalogAPIView.as_view(), name="ledger-catalog"),
] + router.urls
