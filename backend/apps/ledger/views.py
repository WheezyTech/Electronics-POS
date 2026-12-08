from decimal import Decimal

from django.db import transaction
from django.db.models import Prefetch, Sum
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import LedgerEntry, LedgerPayment
from .permissions import LedgerAccessPermission
from .serializers import (
    LedgerEntrySerializer,
    LedgerPaymentCreateSerializer,
    LedgerPaymentSerializer,
)


class LedgerEntryViewSet(viewsets.ModelViewSet):
    serializer_class = LedgerEntrySerializer
    permission_classes = [IsAuthenticated, LedgerAccessPermission]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        queryset = LedgerEntry.objects.select_related("created_by").prefetch_related(
            Prefetch(
                "payments",
                queryset=LedgerPayment.objects.select_related("recorded_by"),
            )
        )
        role = self.request.user.role
        if role == "ELECTRONICS_CASHIER":
            queryset = queryset.filter(sector=LedgerEntry.Sector.ELECTRONICS)
        elif role == "GAS_LPG_CASHIER":
            queryset = queryset.filter(sector=LedgerEntry.Sector.GAS_LPG)

        sector = self.request.query_params.get("sector")
        if sector in LedgerEntry.Sector.values:
            queryset = queryset.filter(sector=sector)
        record_type = self.request.query_params.get("record_type")
        if record_type in LedgerEntry.RecordType.values:
            queryset = queryset.filter(record_type=record_type)
        return queryset

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=True, methods=["post"], url_path="payments")
    def add_payment(self, request, pk=None):
        serializer = LedgerPaymentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            entry = LedgerEntry.objects.select_for_update().get(
                pk=self.get_object().pk
            )
            total_paid = entry.payments.aggregate(total=Sum("amount"))["total"]
            balance = entry.amount - (total_paid or Decimal("0.00"))
            amount = serializer.validated_data["amount"]
            if amount > balance:
                raise ValidationError(
                    {"amount": f"Payment cannot exceed the outstanding balance of {balance}."}
                )
            payment = serializer.save(entry=entry, recorded_by=request.user)

        return Response(
            LedgerPaymentSerializer(payment).data,
            status=status.HTTP_201_CREATED,
        )
