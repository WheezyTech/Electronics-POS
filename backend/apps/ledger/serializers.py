from decimal import Decimal

from rest_framework import serializers
from django.db import transaction

from .catalog import resolve_catalog_item
from .models import LedgerEntry, LedgerLine, LedgerPayment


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
    initial_payment = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.00"),
        required=False,
        write_only=True,
    )
    initial_payment_method = serializers.ChoiceField(
        choices=LedgerPayment.PaymentMethod.choices,
        required=False,
        write_only=True,
    )
    initial_payment_reference = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
        write_only=True,
    )
    amount = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
    )
    items_input = serializers.ListField(
        child=serializers.DictField(),
        required=False,
        write_only=True,
    )

    class LedgerLineOutputSerializer(serializers.ModelSerializer):
        location_name = serializers.CharField(source="location.name", read_only=True)

        class Meta:
            model = LedgerLine
            fields = [
                "id",
                "item_type",
                "inventory_item_id",
                "item_name",
                "sku",
                "location",
                "location_name",
                "quantity",
                "unit_price",
                "line_total",
            ]
            read_only_fields = fields

    items = LedgerLineOutputSerializer(many=True, read_only=True)

    class Meta:
        model = LedgerEntry
        fields = [
            "id",
            "sector",
            "record_type",
            "invoice_number",
            "name",
            "phone",
            "reference",
            "description",
            "amount",
            "items",
            "items_input",
            "initial_payment",
            "initial_payment_method",
            "initial_payment_reference",
            "amount_paid",
            "balance",
            "due_date",
            "created_by_name",
            "created_at",
            "payments",
        ]
        read_only_fields = [
            "id",
            "invoice_number",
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

    def validate(self, attrs):
        items = attrs.get("items_input")
        if items is not None:
            if not items:
                raise serializers.ValidationError({
                    "items_input": "Add at least one in-stock item."
                })
            total = Decimal("0.00")
            resolved_lines = []
            for index, row in enumerate(items):
                try:
                    item_type = str(row["item_type"])
                    item_id = int(row["item_id"])
                    location_id = int(row["location"])
                    quantity = Decimal(str(row["quantity"]))
                    unit_price_input = row.get("unit_price")
                    unit_price_override = (
                        Decimal(str(unit_price_input))
                        if unit_price_input not in (None, "")
                        else None
                    )
                except (KeyError, ValueError, TypeError, ArithmeticError):
                    raise serializers.ValidationError({
                        "items_input": f"Item {index + 1} needs a valid item, location, and quantity."
                    })

                if not quantity.is_finite() or quantity <= 0:
                    raise serializers.ValidationError({
                        "items_input": f"Item {index + 1} quantity must be greater than zero."
                    })
                try:
                    catalog_item = resolve_catalog_item(
                        attrs["sector"],
                        attrs["record_type"],
                        item_type,
                        item_id,
                        location_id,
                    )
                except serializers.ValidationError as error:
                    raise serializers.ValidationError({
                        "items_input": f"Item {index + 1}: {error.detail}"
                    })

                if quantity > Decimal(str(catalog_item["available_quantity"])):
                    raise serializers.ValidationError({
                        "items_input": (
                            f"Item {index + 1} exceeds available stock "
                            f"({catalog_item['available_quantity']})."
                        )
                    })
                if (
                    item_type in {
                        LedgerLine.ItemType.FULL_CYLINDER,
                        LedgerLine.ItemType.EMPTY_CYLINDER,
                    }
                    and quantity != quantity.to_integral_value()
                ):
                    raise serializers.ValidationError({
                        "items_input": f"Item {index + 1} cylinder quantity must be a whole number."
                    })

                unit_price = Decimal(str(catalog_item["unit_price"]))
                if unit_price <= 0:
                    unit_price = unit_price_override or Decimal("0.00")
                if not unit_price.is_finite() or unit_price <= 0:
                    raise serializers.ValidationError({
                        "items_input": (
                            f"Item {index + 1} has no configured price. "
                            "Enter a unit price."
                        )
                    })
                line_total = (quantity * unit_price).quantize(Decimal("0.01"))
                total += line_total
                resolved_lines.append({
                    "catalog_item": catalog_item,
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "line_total": line_total,
                })

            item_keys = [
                (
                    line["catalog_item"]["item_type"],
                    line["catalog_item"]["item_id"],
                    line["catalog_item"]["location"],
                )
                for line in resolved_lines
            ]
            if len(item_keys) != len(set(item_keys)):
                raise serializers.ValidationError({
                    "items_input": "An item can only appear once per invoice."
                })

            attrs["amount"] = total
            attrs["resolved_lines"] = resolved_lines
        elif "amount" not in attrs:
            raise serializers.ValidationError({
                "items_input": "Add at least one in-stock item."
            })

        initial_payment = attrs.get("initial_payment", Decimal("0.00"))
        if initial_payment > attrs["amount"]:
            raise serializers.ValidationError({
                "initial_payment": "The initial payment cannot exceed the invoice total."
            })
        if initial_payment > 0 and not attrs.get("initial_payment_method"):
            raise serializers.ValidationError({
                "initial_payment_method": "Select how the initial payment was made."
            })
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        resolved_lines = validated_data.pop("resolved_lines", [])
        initial_payment = validated_data.pop("initial_payment", Decimal("0.00"))
        initial_payment_method = validated_data.pop("initial_payment_method", "")
        initial_payment_reference = validated_data.pop(
            "initial_payment_reference",
            "",
        )
        validated_data.pop("items_input", None)
        entry = super().create(validated_data)
        for line in resolved_lines:
            catalog_item = line["catalog_item"]
            LedgerLine.objects.create(
                entry=entry,
                item_type=catalog_item["item_type"],
                inventory_item_id=catalog_item["item_id"],
                item_name=catalog_item["name"],
                sku=catalog_item["sku"],
                location_id=catalog_item["location"],
                quantity=line["quantity"],
                unit_price=line["unit_price"],
                line_total=line["line_total"],
            )
        if initial_payment > 0:
            LedgerPayment.objects.create(
                entry=entry,
                amount=initial_payment,
                payment_method=initial_payment_method,
                reference=initial_payment_reference,
                recorded_by=validated_data["created_by"],
            )
        return entry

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
