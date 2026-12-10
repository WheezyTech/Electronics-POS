from decimal import Decimal

from rest_framework import serializers

from .models import (
    GasBrand, GasCylinderSize, GasCylinder, GasStock, GasStockMovement,
    GasRefill, GasRefillItem, GasExchange, GasPurchase, CylinderDeposit, GasPayment,
    GasAccessory, GasAccessoryStock, GasAccessoryStockMovement,
    GasAccessorySale, GasAccessorySaleItem, GasCylinderSaleAccessory,
    NewCylinderSale, NewCylinderSaleAccessory, GasBank,
)


class GasBrandSerializer(serializers.ModelSerializer):
    class Meta:
        model = GasBrand
        fields = "__all__"


class GasCylinderSizeSerializer(serializers.ModelSerializer):
    class Meta:
        model = GasCylinderSize
        fields = "__all__"


class GasCylinderSerializer(serializers.ModelSerializer):
    brand_name = serializers.CharField(source="brand.name", read_only=True)
    size_name = serializers.CharField(source="size.name", read_only=True)
    location_name = serializers.CharField(source="location.name", read_only=True)

    class Meta:
        model = GasCylinder
        fields = "__all__"


class GasStockSerializer(serializers.ModelSerializer):
    brand_name = serializers.CharField(source="brand.name", read_only=True)
    size_name = serializers.CharField(source="size.name", read_only=True)
    location_name = serializers.CharField(source="location.name", read_only=True)

    class Meta:
        model = GasStock
        fields = "__all__"


class GasPaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = GasPayment
        fields = [
            "id",
            "payment_method",
            "bank_name",
            "amount",
            "transaction_reference",
            "created_at",
        ]
        read_only_fields = fields


class GasPaymentInputSerializer(serializers.Serializer):
    payment_method = serializers.ChoiceField(
        choices=GasPayment.PaymentMethod.choices
    )
    bank_name = serializers.ChoiceField(
        choices=GasBank.choices,
        required=False,
        allow_blank=True,
    )
    amount = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.01"),
    )
    transaction_reference = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=100,
    )

    def validate(self, attrs):
        if (
            attrs["payment_method"] == GasPayment.PaymentMethod.BANK
            and not attrs.get("bank_name")
        ):
            raise serializers.ValidationError({
                "bank_name": "Select KCB or Co-op Bank for a bank payment."
            })
        if (
            attrs["payment_method"] != GasPayment.PaymentMethod.BANK
            and attrs.get("bank_name")
        ):
            raise serializers.ValidationError({
                "bank_name": "Select a bank only when the payment method is Bank."
            })
        if (
            attrs["payment_method"] == GasPayment.PaymentMethod.MPESA
            and not attrs.get("transaction_reference", "").strip()
        ):
            raise serializers.ValidationError({
                "transaction_reference": (
                    "Enter the M-Pesa reference for a manually received payment."
                )
            })
        return attrs


class GasMovementSerializer(serializers.ModelSerializer):
    brand_name = serializers.CharField(source="brand.name", read_only=True)
    size_name = serializers.CharField(source="size.name", read_only=True)
    location_name = serializers.CharField(source="location.name", read_only=True)

    class Meta:
        model = GasStockMovement
        fields = "__all__"


class GasAccessorySerializer(serializers.ModelSerializer):
    class Meta:
        model = GasAccessory
        fields = "__all__"


class GasAccessoryStockSerializer(serializers.ModelSerializer):
    accessory_name = serializers.CharField(source="accessory.name", read_only=True)
    accessory_sku = serializers.CharField(source="accessory.sku", read_only=True)
    accessory_type = serializers.CharField(source="accessory.accessory_type", read_only=True)
    compatible_cylinder_size = serializers.CharField(
        source="accessory.compatible_cylinder_size",
        read_only=True,
    )
    selling_price = serializers.DecimalField(
        source="accessory.selling_price",
        max_digits=14,
        decimal_places=2,
        read_only=True,
    )
    location_name = serializers.CharField(source="location.name", read_only=True)

    class Meta:
        model = GasAccessoryStock
        fields = "__all__"


class GasAccessoryMovementSerializer(serializers.ModelSerializer):
    accessory_name = serializers.CharField(source="accessory.name", read_only=True)
    location_name = serializers.CharField(source="location.name", read_only=True)
    performed_by_name = serializers.CharField(
        source="performed_by.username",
        read_only=True,
    )

    class Meta:
        model = GasAccessoryStockMovement
        fields = "__all__"


class CylinderDepositSerializer(serializers.ModelSerializer):
    brand_name = serializers.CharField(source="brand.name", read_only=True)
    size_name = serializers.CharField(source="size.name", read_only=True)

    class Meta:
        model = CylinderDeposit
        fields = "__all__"
        read_only_fields = ["reference", "received_by", "refunded_at", "created_at"]


class GasRefillSerializer(serializers.ModelSerializer):
    payments = GasPaymentSerializer(many=True, read_only=True)
    items = serializers.SerializerMethodField()
    total_quantity = serializers.SerializerMethodField()
    brand_name = serializers.CharField(source="brand.name", read_only=True)
    customer_brand_name = serializers.CharField(
        source="customer_brand.name", read_only=True, allow_null=True
    )
    size_name = serializers.CharField(source="size.name", read_only=True)
    location_name = serializers.CharField(source="location.name", read_only=True)
    recorded_by_name = serializers.CharField(source="recorded_by.username", read_only=True)
    paid_by_name = serializers.CharField(source="paid_by.username", read_only=True)

    class Meta:
        model = GasRefill
        fields = "__all__"
        read_only_fields = ["reference", "total_amount", "recorded_by", "created_at"]

    def get_items(self, refill):
        items = list(refill.items.all())
        if not items:
            return [{
                "id": None,
                "brand": refill.brand_id,
                "brand_name": refill.brand.name,
                "customer_brand": refill.customer_brand_id or refill.brand_id,
                "customer_brand_name": (
                    refill.customer_brand.name
                    if refill.customer_brand_id
                    else refill.brand.name
                ),
                "size": refill.size_id,
                "size_name": refill.size.name,
                "quantity": refill.quantity,
                "refill_price": refill.refill_price,
                "total_amount": refill.refill_price * refill.quantity,
            }]
        return GasRefillItemSerializer(items, many=True).data

    def get_total_quantity(self, refill):
        items = list(refill.items.all())
        return sum(item.quantity for item in items) if items else refill.quantity


class GasRefillItemSerializer(serializers.ModelSerializer):
    brand_name = serializers.CharField(source="brand.name", read_only=True)
    customer_brand_name = serializers.CharField(
        source="customer_brand.name",
        read_only=True,
    )
    size_name = serializers.CharField(source="size.name", read_only=True)

    class Meta:
        model = GasRefillItem
        fields = [
            "id",
            "brand",
            "brand_name",
            "customer_brand",
            "customer_brand_name",
            "size",
            "size_name",
            "quantity",
            "refill_price",
            "total_amount",
        ]
        read_only_fields = fields


class GasExchangeSerializer(serializers.ModelSerializer):
    payments = GasPaymentSerializer(many=True, read_only=True)
    brand_name = serializers.CharField(source="brand.name", read_only=True)
    size_name = serializers.CharField(source="size.name", read_only=True)
    location_name = serializers.CharField(source="location.name", read_only=True)
    recorded_by_name = serializers.CharField(source="recorded_by.username", read_only=True)

    class Meta:
        model = GasExchange
        fields = "__all__"
        read_only_fields = ["reference", "recorded_by", "created_at"]


class GasPurchaseSerializer(serializers.ModelSerializer):
    brand_name = serializers.CharField(source="brand.name", read_only=True)
    size_name = serializers.CharField(source="size.name", read_only=True)
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)

    class Meta:
        model = GasPurchase
        fields = "__all__"
        read_only_fields = ["reference", "recorded_by", "created_at"]


class NewCylinderSaleAccessorySerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    line_total = serializers.DecimalField(
        max_digits=14, decimal_places=2, read_only=True
    )

    class Meta:
        model = NewCylinderSaleAccessory
        fields = [
            "id", "product", "product_name", "quantity", "unit_price", "line_total"
        ]


class GasCylinderSaleAccessorySerializer(serializers.ModelSerializer):
    accessory_name = serializers.CharField(source="accessory.name", read_only=True)
    compatible_cylinder_size = serializers.CharField(
        source="accessory.compatible_cylinder_size",
        read_only=True,
    )
    line_total = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        read_only=True,
    )

    class Meta:
        model = GasCylinderSaleAccessory
        fields = [
            "id",
            "accessory",
            "accessory_name",
            "compatible_cylinder_size",
            "quantity",
            "unit_price",
            "line_total",
        ]


class NewCylinderSaleSerializer(serializers.ModelSerializer):
    payments = GasPaymentSerializer(many=True, read_only=True)
    brand_name = serializers.CharField(source="brand.name", read_only=True)
    size_name = serializers.CharField(source="size.name", read_only=True)
    location_name = serializers.CharField(source="location.name", read_only=True)
    recorded_by_name = serializers.CharField(source="recorded_by.username", read_only=True)
    accessory_items = NewCylinderSaleAccessorySerializer(many=True, read_only=True)
    gas_accessory_items = GasCylinderSaleAccessorySerializer(many=True, read_only=True)
    total_amount = serializers.DecimalField(
        max_digits=14, decimal_places=2, read_only=True
    )

    class Meta:
        model = NewCylinderSale
        fields = "__all__"
        read_only_fields = ["reference", "recorded_by", "created_at"]


class GasAccessorySaleItemSerializer(serializers.ModelSerializer):
    accessory_name = serializers.CharField(source="accessory.name", read_only=True)
    sku = serializers.CharField(source="accessory.sku", read_only=True)
    line_total = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        read_only=True,
    )

    class Meta:
        model = GasAccessorySaleItem
        fields = [
            "id",
            "accessory",
            "accessory_name",
            "sku",
            "quantity",
            "unit_price",
            "line_total",
        ]


class GasAccessorySaleSerializer(serializers.ModelSerializer):
    payments = GasPaymentSerializer(many=True, read_only=True)
    location_name = serializers.CharField(source="location.name", read_only=True)
    recorded_by_name = serializers.CharField(source="recorded_by.username", read_only=True)
    items = GasAccessorySaleItemSerializer(many=True, read_only=True)
    total_amount = serializers.DecimalField(
        max_digits=14,
        decimal_places=2,
        read_only=True,
    )

    class Meta:
        model = GasAccessorySale
        fields = "__all__"
