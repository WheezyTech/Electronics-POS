from decimal import Decimal

from rest_framework import serializers

from .models import LedgerEntry, LedgerPayment


class LedgerPaymentSerializer(serializers.ModelSerializer):
    recorded_by_name = serializers.CharField(
        source="recorded_by.username",
        read_only=True,
    )

    class Meta:
        model = LedgerPayment
        fields = [
            "id",
            "amount",
            "payment_method",
            "reference",
            "note",
            "recorded_by_name",
            "created_at",
        ]
        read_only_fields = fields


class LedgerEntrySerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(source="created_by.username", read_only=True)
    amount_paid = serializers.SerializerMethodField()
    balance = serializers.SerializerMethodField()
    payments = LedgerPaymentSerializer(many=True, read_only=True)

    class Meta:
        model = LedgerEntry
        fields = [
            "id",
            "sector",
            "record_type",
            "name",
            "phone",
            "reference",
            "description",
            "amount",
            "amount_paid",
            "balance",
            "due_date",
            "created_by_name",
            "created_at",
            "payments",
        ]
        read_only_fields = [
            "id",
            "amount_paid",
            "balance",
            "created_by_name",
            "created_at",
            "payments",
        ]

    def validate_sector(self, sector):
        user = self.context["request"].user
        if user.is_superuser:
            return sector
        role = getattr(user, "role", "")
        cashier_sector = {
            "ELECTRONICS_CASHIER": LedgerEntry.Sector.ELECTRONICS,
            "GAS_LPG_CASHIER": LedgerEntry.Sector.GAS_LPG,
        }.get(role)
        if cashier_sector and sector != cashier_sector:
            raise serializers.ValidationError(
                "You can only record entries for your assigned business."
            )
        return sector

    def get_amount_paid(self, entry):
        return sum(
            (payment.amount for payment in entry.payments.all()),
            Decimal("0.00"),
        )

    def get_balance(self, entry):
        return entry.amount - self.get_amount_paid(entry)


class LedgerPaymentCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = LedgerPayment
        fields = ["amount", "payment_method", "reference", "note"]
