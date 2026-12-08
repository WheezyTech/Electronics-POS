from rest_framework.routers import DefaultRouter

from .views import LedgerEntryViewSet

router = DefaultRouter()
router.register("records", LedgerEntryViewSet, basename="ledger-record")

urlpatterns = router.urls
