
from rest_framework.permissions import BasePermission, SAFE_METHODS


class InventoryReadPermission(BasePermission):
    """
    Authenticated users can view inventory.
    Only administrators and store managers can manage stock.
    """

    def has_permission(self, request, view):
        user = request.user

        if not user or not user.is_authenticated:
            return False

        if request.method in SAFE_METHODS:
            return True

        return (
            user.is_superuser
            or user.role in ["ADMINISTRATOR", "STORE_MANAGER"]
        )


class StockScanPermission(BasePermission):
    message = "Administrator, Store Manager, or Supervisor access required."

    def has_permission(self, request, view):
        user = request.user
        return (
            user.is_authenticated
            and (
                user.is_superuser
                or user.role in {
                    "ADMINISTRATOR",
                    "STORE_MANAGER",
                    "SUPERVISOR",
                }
            )
        )
