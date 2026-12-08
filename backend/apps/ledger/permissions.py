from rest_framework.permissions import BasePermission


class LedgerAccessPermission(BasePermission):
    message = "Only the store manager or a business-sector cashier can access this ledger."

    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and getattr(request.user, "role", "")
            in {
                "STORE_MANAGER",
                "ELECTRONICS_CASHIER",
                "GAS_LPG_CASHIER",
            }
        )
