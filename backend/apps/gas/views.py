import uuid
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Case, DecimalField, F, Q, Sum, Value, When
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    GasBrand, GasCylinderSize, GasCylinder, GasStock, GasStockMovement,
    GasRefill, GasRefillItem, GasExchange, GasPurchase, CylinderDeposit, GasPayment,
    GasAccessory, GasAccessoryStock, GasAccessoryStockMovement,
    GasAccessorySale, GasAccessorySaleItem, GasCylinderSaleAccessory,
    NewCylinderSale, NewCylinderSaleAccessory,
)
from .serializers import (
    GasBrandSerializer, GasCylinderSizeSerializer, GasCylinderSerializer,
    GasStockSerializer, GasMovementSerializer, CylinderDepositSerializer,
    GasPaymentInputSerializer, GasRefillSerializer, GasExchangeSerializer,
    GasPurchaseSerializer, GasAccessorySerializer, GasAccessoryStockSerializer,
    GasAccessoryMovementSerializer, GasAccessorySaleSerializer,
    NewCylinderSaleSerializer,
)
from .permissions import (
    GasAuthorizedPermission,
    GasPurchasePermission,
    GasTransactionPermission,
)
from apps.inventory.models import StockLocation, StockMovement
from apps.inventory.services import change_stock
from apps.products.models import Product
from apps.configuration.models import BusinessSettings


def get_transaction_tax(amount):
    settings = BusinessSettings.objects.filter(pk=1).first()
    if not settings or not settings.tax_enabled:
        return Decimal("0.00"), Decimal("0.00"), False
    rate = settings.tax_rate
    amount = Decimal(str(amount))
    if settings.prices_include_tax:
        tax = amount - (amount * Decimal("100.00") / (Decimal("100.00") + rate))
        tax_included = True
    else:
        tax = amount * rate / Decimal("100.00")
        tax_included = False
    return rate, tax.quantize(Decimal("0.01")), tax_included


def reference(prefix):
    return f"{prefix}-{uuid.uuid4().hex[:12].upper()}"


def normalized_size(value):
    return "".join(character for character in str(value).lower() if character.isalnum())


def accessory_fits_cylinder_size(accessory, size):
    compatible_size = normalized_size(accessory.compatible_cylinder_size)
    if not compatible_size or compatible_size == "universal":
        return True
    valid_sizes = {
        normalized_size(size.name),
        normalized_size(f"{size.weight_kg.normalize()}kg"),
    }
    return compatible_size in valid_sizes


def validate_gas_payments(data, amount_due):
    if "payments" not in data:
        payment_method = data.get("payment_method", "")
        if not payment_method:
            raise ValidationError({
                "payment_method": "Select a payment method for this gas sale."
            })
        payment_data = [{
            "payment_method": payment_method,
            "bank_name": data.get("bank_name", ""),
            "amount": amount_due,
            "transaction_reference": data.get("transaction_reference", ""),
        }]
    else:
        payment_data = data["payments"]

    serializer = GasPaymentInputSerializer(
        data=payment_data,
        many=True,
        allow_empty=False,
    )
    serializer.is_valid(raise_exception=True)
    payments = serializer.validated_data
    payment_total = sum(
        (payment["amount"] for payment in payments),
        Decimal("0.00"),
    )
    if payment_total != amount_due:
        raise ValidationError({
            "payments": (
                f"Payment amounts must equal the transaction total of "
                f"{amount_due}."
            )
        })
    return payments


def save_gas_payments(transaction, payments, user):
    if payments is None:
        return

    if isinstance(transaction, GasRefill):
        transaction_field = "gas_refill"
    elif isinstance(transaction, GasExchange):
        transaction_field = "gas_exchange"
    elif isinstance(transaction, GasAccessorySale):
        transaction_field = "gas_accessory_sale"
    else:
        transaction_field = "cylinder_sale"

    for payment in payments:
        GasPayment.objects.create(
            **{
                transaction_field: transaction,
                "payment_method": payment["payment_method"],
                "bank_name": payment.get("bank_name", ""),
                "amount": payment["amount"],
                "transaction_reference": payment.get(
                    "transaction_reference", ""
                ),
                "received_by": user,
            }
        )


def legacy_payment_fields(data, payments):
    if payments is None:
        return (
            data.get("payment_method", ""),
            data.get("bank_name", ""),
            data.get("transaction_reference", ""),
        )
    if len(payments) == 1:
        payment = payments[0]
        return (
            payment["payment_method"],
            payment.get("bank_name", ""),
            payment.get("transaction_reference", ""),
        )
    return "", "", ""


@transaction.atomic
def change_gas_stock(*, location, brand, size, cylinder_status, quantity_delta,
                     movement_type, performed_by, reference_value="", notes=""):
    stock, _ = GasStock.objects.select_for_update().get_or_create(
        location=location, brand=brand, size=size,
        defaults={"full_quantity": 0, "empty_quantity": 0},
    )
    if cylinder_status == "FULL":
        before = stock.full_quantity
        after = before + quantity_delta
        if after < 0:
            raise ValidationError("Full cylinder stock cannot be negative.")
        stock.full_quantity = after
    else:
        before = stock.empty_quantity
        after = before + quantity_delta
        if after < 0:
            raise ValidationError("Empty cylinder stock cannot be negative.")
        stock.empty_quantity = after
    stock.save(update_fields=["full_quantity", "empty_quantity", "updated_at"])
    GasStockMovement.objects.create(
        transaction_id=uuid.uuid4(),
        location=location,
        brand=brand,
        size=size,
        cylinder_status=cylinder_status,
        movement_type=movement_type,
        quantity_delta=quantity_delta,
        quantity_before=before,
        quantity_after=after,
        reference=reference_value,
        notes=notes,
        performed_by=performed_by,
    )
    return stock


@transaction.atomic
def change_gas_accessory_stock(
    *,
    location,
    accessory,
    quantity_delta,
    movement_type,
    performed_by,
    unit_cost=Decimal("0.00"),
    reference_value="",
    notes="",
):
    stock, _ = GasAccessoryStock.objects.select_for_update().get_or_create(
        location=location,
        accessory=accessory,
        defaults={"quantity": 0},
    )
    before = stock.quantity
    after = before + quantity_delta
    if after < 0:
        raise ValidationError(
            f"Insufficient {accessory.name} stock at {location.name}. "
            f"Available quantity: {before}."
        )
    stock.quantity = after
    stock.save(update_fields=["quantity", "updated_at"])
    GasAccessoryStockMovement.objects.create(
        transaction_id=uuid.uuid4(),
        location=location,
        accessory=accessory,
        movement_type=movement_type,
        quantity_delta=quantity_delta,
        quantity_before=before,
        quantity_after=after,
        unit_cost=unit_cost,
        reference=reference_value,
        notes=notes,
        performed_by=performed_by,
    )
    return stock


class BrandViewSet(viewsets.ModelViewSet):
    queryset = GasBrand.objects.all()
    serializer_class = GasBrandSerializer
    permission_classes = [IsAuthenticated, GasAuthorizedPermission]


class SizeViewSet(viewsets.ModelViewSet):
    queryset = GasCylinderSize.objects.all()
    serializer_class = GasCylinderSizeSerializer
    permission_classes = [IsAuthenticated, GasAuthorizedPermission]


class CylinderViewSet(viewsets.ModelViewSet):
    queryset = GasCylinder.objects.select_related("brand", "size", "location")
    serializer_class = GasCylinderSerializer
    permission_classes = [IsAuthenticated, GasAuthorizedPermission]

    def get_queryset(self):
        qs = super().get_queryset()
        for field in ("brand", "size", "location", "status"):
            value = self.request.query_params.get(field)
            if value:
                qs = qs.filter(**{f"{field}_id": value} if field != "status" else {"status": value})
        return qs


class StockViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = GasStock.objects.select_related("location", "brand", "size")
    serializer_class = GasStockSerializer
    permission_classes = [IsAuthenticated, GasAuthorizedPermission]

    def get_queryset(self):
        queryset = super().get_queryset()
        for field in ("location", "brand", "size"):
            value = self.request.query_params.get(field)
            if value:
                queryset = queryset.filter(**{f"{field}_id": value})
        return queryset

    @action(detail=False, methods=["post"])
    @transaction.atomic
    def convert(self, request):
        user = request.user
        if not (
            user.is_superuser
            or getattr(user, "role", "") in {"ADMINISTRATOR", "STORE_MANAGER"}
        ):
            raise PermissionDenied(
                "Only administrators and store managers can change cylinder status."
            )

        data = request.data
        try:
            from apps.inventory.models import StockLocation

            location = StockLocation.objects.get(pk=data["location"])
            brand = GasBrand.objects.get(pk=data["brand"])
            size = GasCylinderSize.objects.get(pk=data["size"])
            from_status = str(data["from_status"]).upper()
            quantity_value = Decimal(str(data["quantity"]))
        except (KeyError, ValueError, TypeError, StockLocation.DoesNotExist,
                GasBrand.DoesNotExist, GasCylinderSize.DoesNotExist,
                InvalidOperation):
            raise ValidationError(
                "Location, brand, size, source status and a valid quantity are required."
            )

        if from_status not in {"FULL", "EMPTY"}:
            raise ValidationError("Source status must be FULL or EMPTY.")
        if not quantity_value.is_finite() or quantity_value != quantity_value.to_integral_value():
            raise ValidationError("Quantity must be a whole number.")
        quantity = int(quantity_value)
        if quantity <= 0:
            raise ValidationError("Enter a quantity greater than zero.")

        stock = GasStock.objects.select_for_update().filter(
            location=location,
            brand=brand,
            size=size,
        ).first()
        available = (
            getattr(stock, "full_quantity" if from_status == "FULL" else "empty_quantity")
            if stock
            else 0
        )
        if quantity > available:
            raise ValidationError(
                f"Cannot mark {quantity} cylinders {from_status.lower()}. "
                f"Only {available} are available."
            )

        to_status = "EMPTY" if from_status == "FULL" else "FULL"
        tx_reference = reference("GSC")
        notes = f"Cylinder status changed from {from_status} to {to_status}."
        change_gas_stock(
            location=location,
            brand=brand,
            size=size,
            cylinder_status=from_status,
            quantity_delta=-quantity,
            movement_type=GasStockMovement.MovementType.ADJUSTMENT,
            performed_by=user,
            reference_value=tx_reference,
            notes=notes,
        )
        stock = change_gas_stock(
            location=location,
            brand=brand,
            size=size,
            cylinder_status=to_status,
            quantity_delta=quantity,
            movement_type=GasStockMovement.MovementType.ADJUSTMENT,
            performed_by=user,
            reference_value=tx_reference,
            notes=notes,
        )
        return Response(
            {
                "reference": tx_reference,
                "stock": GasStockSerializer(stock).data,
            },
            status=status.HTTP_201_CREATED,
        )

    @action(detail=False, methods=["post"])
    @transaction.atomic
    def record(self, request):
        data = request.data
        try:
            from apps.inventory.models import StockLocation

            location = StockLocation.objects.get(pk=data["location"])
            brand = GasBrand.objects.get(pk=data["brand"])
            size = GasCylinderSize.objects.get(pk=data["size"])
            full_delta = int(data.get("full_quantity", 0))
            empty_delta = int(data.get("empty_quantity", 0))
        except (KeyError, ValueError, TypeError):
            raise ValidationError(
                "Location, brand and size are required, with valid stock quantities."
            )
        if full_delta == 0 and empty_delta == 0:
            raise ValidationError("Enter a non-zero full or empty stock adjustment.")
        note = str(data.get("notes", "")).strip()

        tx_reference = str(data.get("reference", "")).strip() or reference("GSA")
        if full_delta:
            change_gas_stock(
                location=location,
                brand=brand,
                size=size,
                cylinder_status="FULL",
                quantity_delta=full_delta,
                movement_type=GasStockMovement.MovementType.ADJUSTMENT,
                performed_by=request.user,
                reference_value=tx_reference,
                notes=note,
            )
        if empty_delta:
            change_gas_stock(
                location=location,
                brand=brand,
                size=size,
                cylinder_status="EMPTY",
                quantity_delta=empty_delta,
                movement_type=GasStockMovement.MovementType.ADJUSTMENT,
                performed_by=request.user,
                reference_value=tx_reference,
                notes=note,
            )
        stock = GasStock.objects.get(location=location, brand=brand, size=size)
        return Response(
            {
                "reference": tx_reference,
                "stock": GasStockSerializer(stock).data,
            },
            status=status.HTTP_201_CREATED,
        )


class MovementViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = GasStockMovement.objects.select_related("location", "brand", "size", "performed_by")
    serializer_class = GasMovementSerializer
    permission_classes = [IsAuthenticated, GasAuthorizedPermission]


class GasAccessoryViewSet(viewsets.ModelViewSet):
    queryset = GasAccessory.objects.all()
    serializer_class = GasAccessorySerializer
    permission_classes = [IsAuthenticated, GasAuthorizedPermission]

    def get_queryset(self):
        queryset = super().get_queryset()
        accessory_type = self.request.query_params.get("accessory_type")
        if accessory_type:
            queryset = queryset.filter(accessory_type=accessory_type)
        if self.request.query_params.get("active_only") == "true":
            queryset = queryset.filter(is_active=True)
        return queryset


class GasAccessoryStockViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = GasAccessoryStock.objects.select_related("location", "accessory")
    serializer_class = GasAccessoryStockSerializer
    permission_classes = [IsAuthenticated, GasPurchasePermission]

    def get_queryset(self):
        queryset = super().get_queryset()
        location = self.request.query_params.get("location")
        accessory = self.request.query_params.get("accessory")
        if location:
            queryset = queryset.filter(location_id=location)
        if accessory:
            queryset = queryset.filter(accessory_id=accessory)
        return queryset

    @action(detail=False, methods=["post"])
    @transaction.atomic
    def record(self, request):
        data = request.data
        try:
            location_id = int(data["location"])
            accessory_id = int(data["accessory"])
            quantity_delta = int(data["quantity_delta"])
            unit_cost = Decimal(str(data.get("unit_cost", "0.00")))
            location = StockLocation.objects.get(pk=location_id, is_active=True)
            accessory = GasAccessory.objects.get(pk=accessory_id)
        except (KeyError, TypeError, ValueError, ArithmeticError, StockLocation.DoesNotExist, GasAccessory.DoesNotExist):
            raise ValidationError(
                "Choose a valid active location and accessory, and enter a valid quantity."
            )

        if quantity_delta == 0:
            raise ValidationError("Stock quantity must be non-zero.")
        if (
            not unit_cost.is_finite()
            or unit_cost < 0
            or unit_cost >= Decimal("1000000000000")
            or unit_cost.as_tuple().exponent < -2
        ):
            raise ValidationError(
                "Unit cost must be non-negative and use no more than two decimal places."
            )
        if quantity_delta > 0:
            movement_type = GasAccessoryStockMovement.MovementType.RECEIPT
        else:
            movement_type = GasAccessoryStockMovement.MovementType.ADJUSTMENT
            user = request.user
            if not (
                user.is_superuser
                or getattr(user, "role", "") in {"ADMINISTRATOR", "STORE_MANAGER"}
            ):
                raise PermissionDenied(
                    "Only administrators and store managers can reduce accessory stock."
                )

        reference_value = str(data.get("reference", "")).strip()
        if len(reference_value) > 100:
            raise ValidationError({"reference": "Reference must be 100 characters or fewer."})
        stock = change_gas_accessory_stock(
            location=location,
            accessory=accessory,
            quantity_delta=quantity_delta,
            movement_type=movement_type,
            performed_by=request.user,
            unit_cost=unit_cost,
            reference_value=reference_value,
            notes=str(data.get("notes", "")).strip(),
        )
        return Response(
            GasAccessoryStockSerializer(stock).data,
            status=status.HTTP_201_CREATED,
        )


class GasAccessoryMovementViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = GasAccessoryStockMovement.objects.select_related(
        "location", "accessory", "performed_by"
    )
    serializer_class = GasAccessoryMovementSerializer
    permission_classes = [IsAuthenticated, GasAuthorizedPermission]

    def get_queryset(self):
        queryset = super().get_queryset()
        location = self.request.query_params.get("location")
        accessory = self.request.query_params.get("accessory")
        if location:
            queryset = queryset.filter(location_id=location)
        if accessory:
            queryset = queryset.filter(accessory_id=accessory)
        return queryset


class DepositViewSet(viewsets.ModelViewSet):
    queryset = CylinderDeposit.objects.select_related("brand", "size", "cylinder")
    serializer_class = CylinderDepositSerializer
    permission_classes = [IsAuthenticated, GasAuthorizedPermission]

    def perform_create(self, serializer):
        serializer.save(reference=reference("DEP"), received_by=self.request.user)

    @action(detail=True, methods=["post"])
    def refund(self, request, pk=None):
        deposit = self.get_object()
        if deposit.status != CylinderDeposit.Status.OUTSTANDING:
            raise ValidationError("This deposit is already closed.")
        deposit.status = CylinderDeposit.Status.REFUNDED
        deposit.refunded_at = timezone.now()
        deposit.save(update_fields=["status", "refunded_at"])
        return Response(CylinderDepositSerializer(deposit).data)


class RefillViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = GasRefill.objects.select_related(
        "location", "brand", "customer_brand", "size"
    ).prefetch_related(
        "payments",
        "items__brand",
        "items__customer_brand",
        "items__size",
    )
    serializer_class = GasRefillSerializer
    permission_classes = [IsAuthenticated, GasTransactionPermission]

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        if not (
            user.is_superuser
            or getattr(user, "role", "") in {
                "ADMINISTRATOR",
                "STORE_MANAGER",
                "SUPERVISOR",
            }
        ):
            queryset = queryset.filter(recorded_by=user)
        for field in ("location",):
            value = self.request.query_params.get(field)
            if value:
                queryset = queryset.filter(**{f"{field}_id": value})
        brand_id = self.request.query_params.get("brand")
        if brand_id:
            queryset = queryset.filter(
                Q(brand_id=brand_id) | Q(items__brand_id=brand_id)
            ).distinct()
        size_id = self.request.query_params.get("size")
        if size_id:
            queryset = queryset.filter(
                Q(size_id=size_id) | Q(items__size_id=size_id)
            ).distinct()
        date_from = self.request.query_params.get("date_from")
        date_to = self.request.query_params.get("date_to")
        if date_from:
            queryset = queryset.filter(created_at__date__gte=date_from)
        if date_to:
            queryset = queryset.filter(created_at__date__lte=date_to)
        return queryset

    @action(detail=True, methods=["post"])
    def mark_paid(self, request, pk=None):
        user = request.user
        if not (
            user.is_superuser
            or getattr(user, "role", "") in {
                "ADMINISTRATOR",
                "STORE_MANAGER",
            }
        ):
            raise PermissionDenied("Only an administrator or store manager can mark a refill as paid.")

        refill = self.get_object()
        if refill.payment_status == GasRefill.PaymentStatus.PAID:
            return Response(GasRefillSerializer(refill).data)

        refill.payment_status = GasRefill.PaymentStatus.PAID
        refill.paid_at = timezone.now()
        refill.paid_by = user
        refill.save(update_fields=["payment_status", "paid_at", "paid_by"])
        return Response(GasRefillSerializer(refill).data)

    @action(detail=False, methods=["post"])
    @transaction.atomic
    def create_refill(self, request):
        data = request.data
        try:
            location_id = data["location"]
        except (KeyError, TypeError):
            raise ValidationError({"location": "Select a stock location."})

        raw_items = data.get("items")
        if raw_items is None:
            raw_items = [data]
        if not isinstance(raw_items, list) or not raw_items:
            raise ValidationError({"items": "Add at least one refill line."})

        try:
            location = StockLocation.objects.get(pk=location_id, is_active=True)
        except (StockLocation.DoesNotExist, ValueError, TypeError):
            raise ValidationError("The selected location is invalid or inactive.")

        refill_lines = []
        for index, item in enumerate(raw_items):
            if not isinstance(item, dict):
                raise ValidationError({
                    "items": f"Refill line {index + 1} must be an object."
                })
            try:
                brand = GasBrand.objects.get(
                    pk=item["brand"],
                    is_active=True,
                )
                customer_brand = GasBrand.objects.get(
                    pk=item.get("customer_brand") or item["brand"],
                    is_active=True,
                )
                size = GasCylinderSize.objects.get(
                    pk=item["size"],
                    is_active=True,
                )
                quantity = int(item.get("quantity", 1))
                refill_price = Decimal(str(item["refill_price"]))
            except (KeyError, ValueError, TypeError, ArithmeticError):
                raise ValidationError({
                    "items": f"Refill line {index + 1} has invalid brand, size, quantity or price."
                })
            except GasBrand.DoesNotExist:
                raise ValidationError({
                    "items": f"Refill line {index + 1} has an inactive or invalid brand."
                })
            except GasCylinderSize.DoesNotExist:
                raise ValidationError({
                    "items": f"Refill line {index + 1} has an inactive or invalid size."
                })
            if quantity < 1 or not refill_price.is_finite() or refill_price < 0:
                raise ValidationError({
                    "items": f"Refill line {index + 1} must have a positive quantity and valid price."
                })
            try:
                refill_price = refill_price.quantize(Decimal("0.01"))
            except InvalidOperation:
                raise ValidationError({
                    "items": f"Refill line {index + 1} has an invalid price."
                })
            refill_lines.append({
                "brand": brand,
                "customer_brand": customer_brand,
                "size": size,
                "quantity": quantity,
                "refill_price": refill_price,
                "total_amount": refill_price * quantity,
            })

        primary_line = refill_lines[0]
        total = sum(
            (line["total_amount"] for line in refill_lines),
            Decimal("0.00"),
        )
        tax_rate, tax_amount, tax_included = get_transaction_tax(total)
        amount_due = total if tax_included else total + tax_amount
        payment_status = data.get("payment_status", "PAID")
        if payment_status not in (
            GasRefill.PaymentStatus.PAID,
            GasRefill.PaymentStatus.UNPAID,
        ):
            raise ValidationError({"payment_status": "Invalid payment status."})
        payments = (
            None
            if payment_status == GasRefill.PaymentStatus.UNPAID
            else validate_gas_payments(data, amount_due)
        )
        payment_method, bank_name, transaction_reference = legacy_payment_fields(
            data,
            payments,
        )
        tx_reference = reference("REF")
        refill = GasRefill.objects.create(
            reference=tx_reference,
            location=location,
            brand=primary_line["brand"],
            customer_brand=primary_line["customer_brand"],
            size=primary_line["size"],
            customer_name=data.get("customer_name", ""),
            customer_phone=data.get("customer_phone", ""),
            quantity=primary_line["quantity"],
            standard_option=data.get("standard_option", ""),
            refill_price=primary_line["refill_price"],
            total_amount=total,
            tax_rate=tax_rate,
            tax_amount=tax_amount,
            tax_included=tax_included,
            payment_method=payment_method,
            bank_name=bank_name,
            transaction_reference=transaction_reference,
            payment_status=payment_status,
            recorded_by=request.user,
        )
        GasRefillItem.objects.bulk_create([
            GasRefillItem(gas_refill=refill, **line)
            for line in refill_lines
        ])
        save_gas_payments(refill, payments, request.user)
        for line in refill_lines:
            change_gas_stock(
                location=location,
                brand=line["brand"],
                size=line["size"],
                cylinder_status="FULL",
                quantity_delta=-line["quantity"],
                movement_type=GasStockMovement.MovementType.REFILL_ISSUE,
                performed_by=request.user,
                reference_value=tx_reference,
            )
            change_gas_stock(
                location=location,
                brand=line["customer_brand"],
                size=line["size"],
                cylinder_status="EMPTY",
                quantity_delta=line["quantity"],
                movement_type=GasStockMovement.MovementType.REFILL_RETURN,
                performed_by=request.user,
                reference_value=tx_reference,
            )
        return Response(GasRefillSerializer(refill).data, status=status.HTTP_201_CREATED)


class ExchangeViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = GasExchange.objects.select_related(
        "location", "brand", "size"
    ).prefetch_related("payments")
    serializer_class = GasExchangeSerializer
    permission_classes = [IsAuthenticated, GasTransactionPermission]

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        if not (
            user.is_superuser
            or getattr(user, "role", "") in {
                "ADMINISTRATOR",
                "STORE_MANAGER",
                "SUPERVISOR",
            }
        ):
            queryset = queryset.filter(recorded_by=user)
        for field in ("location", "brand", "size"):
            value = self.request.query_params.get(field)
            if value:
                queryset = queryset.filter(**{f"{field}_id": value})
        date_from = self.request.query_params.get("date_from")
        date_to = self.request.query_params.get("date_to")
        if date_from:
            queryset = queryset.filter(created_at__date__gte=date_from)
        if date_to:
            queryset = queryset.filter(created_at__date__lte=date_to)
        return queryset

    @action(detail=False, methods=["post"])
    @transaction.atomic
    def create_exchange(self, request):
        data = request.data
        try:
            quantity = int(data.get("quantity", 1))
            refill_payment = Decimal(str(data.get("refill_payment", "0")))
            from apps.inventory.models import StockLocation
            location = StockLocation.objects.get(pk=data["location"])
            brand = GasBrand.objects.get(pk=data["brand"])
            size = GasCylinderSize.objects.get(pk=data["size"])
        except (KeyError, ValueError, ArithmeticError):
            raise ValidationError("Location, brand, size and quantity are required.")
        if quantity < 1:
            raise ValidationError("Quantity must be greater than zero.")
        tx_reference = reference("EXC")
        tax_rate, tax_amount, tax_included = get_transaction_tax(refill_payment)
        amount_due = refill_payment if tax_included else refill_payment + tax_amount
        payments = validate_gas_payments(data, amount_due)
        payment_method, bank_name, transaction_reference = legacy_payment_fields(
            data,
            payments,
        )
        exchange = GasExchange.objects.create(
            reference=tx_reference,
            location=location,
            brand=brand,
            size=size,
            customer_name=data.get("customer_name", ""),
            customer_phone=data.get("customer_phone", ""),
            quantity=quantity,
            refill_payment=refill_payment,
            tax_rate=tax_rate,
            tax_amount=tax_amount,
            tax_included=tax_included,
            payment_method=payment_method,
            bank_name=bank_name,
            transaction_reference=transaction_reference,
            recorded_by=request.user,
        )
        save_gas_payments(exchange, payments, request.user)
        change_gas_stock(location=location, brand=brand, size=size, cylinder_status="EMPTY",
                         quantity_delta=quantity, movement_type=GasStockMovement.MovementType.EXCHANGE_RECEIVED,
                         performed_by=request.user, reference_value=tx_reference)
        change_gas_stock(location=location, brand=brand, size=size, cylinder_status="FULL",
                         quantity_delta=-quantity, movement_type=GasStockMovement.MovementType.EXCHANGE_ISSUE,
                         performed_by=request.user, reference_value=tx_reference)
        return Response(GasExchangeSerializer(exchange).data, status=status.HTTP_201_CREATED)


class PurchaseViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = GasPurchase.objects.select_related("supplier", "location", "brand", "size")
    serializer_class = GasPurchaseSerializer
    permission_classes = [IsAuthenticated, GasPurchasePermission]

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        if not (
            user.is_superuser
            or getattr(user, "role", "") in {
                "ADMINISTRATOR",
                "STORE_MANAGER",
                "SUPERVISOR",
            }
        ):
            queryset = queryset.filter(recorded_by=user)
        return queryset

    @action(detail=False, methods=["post"])
    @transaction.atomic
    def create_purchase(self, request):
        data = request.data
        try:
            from apps.inventory.models import StockLocation
            from apps.purchases.models import Supplier
            location = StockLocation.objects.get(pk=data["location"])
            supplier = Supplier.objects.get(pk=data["supplier"])
            brand = GasBrand.objects.get(pk=data["brand"])
            size = GasCylinderSize.objects.get(pk=data["size"])
            full_quantity = int(data.get("full_cylinders_received", 0))
            empty_quantity = int(data.get("empty_cylinders_returned", 0))
            purchase_price = Decimal(str(data["purchase_price"]))
        except (KeyError, ValueError, ArithmeticError):
            raise ValidationError("Supplier, location, brand, size and purchase price are required.")
        if full_quantity < 0 or empty_quantity < 0 or purchase_price < 0:
            raise ValidationError("Purchase quantities and price must be valid.")
        if full_quantity == 0 and empty_quantity == 0:
            raise ValidationError("Receive at least one full or empty cylinder.")
        if empty_quantity:
            stock = GasStock.objects.filter(
                location=location,
                brand=brand,
                size=size,
            ).select_for_update().first()
            available_empty = stock.empty_quantity if stock else 0
            if empty_quantity > available_empty:
                raise ValidationError(
                    f"Cannot return {empty_quantity} empty cylinders. "
                    f"Only {available_empty} are available."
                )
        tx_reference = reference("GP")
        purchase = GasPurchase.objects.create(
            reference=tx_reference,
            supplier=supplier,
            location=location,
            brand=brand,
            size=size,
            full_cylinders_received=full_quantity,
            empty_cylinders_returned=empty_quantity,
            purchase_price=purchase_price,
            delivery_date=data["delivery_date"],
            invoice_reference=data.get("invoice_reference", ""),
            compliance_reference=data.get("compliance_reference", ""),
            recorded_by=request.user,
        )
        if full_quantity:
            change_gas_stock(location=location, brand=brand, size=size, cylinder_status="FULL",
                             quantity_delta=full_quantity, movement_type=GasStockMovement.MovementType.PURCHASE_FULL,
                             performed_by=request.user, reference_value=tx_reference)
        if empty_quantity:
            change_gas_stock(location=location, brand=brand, size=size, cylinder_status="EMPTY",
                             quantity_delta=-empty_quantity, movement_type=GasStockMovement.MovementType.PURCHASE_EMPTY,
                             performed_by=request.user, reference_value=tx_reference)
        return Response(GasPurchaseSerializer(purchase).data, status=status.HTTP_201_CREATED)


class NewCylinderSaleViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = NewCylinderSale.objects.select_related(
        "location", "brand", "size"
    ).prefetch_related(
        "accessory_items__product",
        "gas_accessory_items__accessory",
        "payments",
    )
    serializer_class = NewCylinderSaleSerializer
    permission_classes = [IsAuthenticated, GasTransactionPermission]

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        if not (
            user.is_superuser
            or getattr(user, "role", "") in {
                "ADMINISTRATOR",
                "STORE_MANAGER",
                "SUPERVISOR",
            }
        ):
            queryset = queryset.filter(recorded_by=user)
        for field in ("location", "brand", "size"):
            value = self.request.query_params.get(field)
            if value:
                queryset = queryset.filter(**{f"{field}_id": value})
        date_from = self.request.query_params.get("date_from")
        date_to = self.request.query_params.get("date_to")
        if date_from:
            queryset = queryset.filter(created_at__date__gte=date_from)
        if date_to:
            queryset = queryset.filter(created_at__date__lte=date_to)
        return queryset

    @action(detail=False, methods=["post"])
    @transaction.atomic
    def create_sale(self, request):
        data = request.data
        try:
            quantity = int(data.get("quantity", 1))
            selling_price = Decimal(str(data["selling_price"]))
            deposit_amount = Decimal(str(data.get("deposit_amount", "0")))
            from apps.inventory.models import StockLocation
            location = StockLocation.objects.get(pk=data["location"])
            brand = GasBrand.objects.get(pk=data["brand"])
            size = GasCylinderSize.objects.get(pk=data["size"])
            status_value = data["status"]
        except (KeyError, ValueError, ArithmeticError):
            raise ValidationError("Location, brand, size, status and selling price are required.")
        if quantity < 1 or selling_price < 0 or deposit_amount < 0:
            raise ValidationError("Quantity, selling price and deposit must be valid.")
        if status_value not in ("FULL", "EMPTY", "COMPLETE"):
            raise ValidationError("Cylinder status must be FULL, EMPTY or COMPLETE.")

        accessory_data = data.get("accessory_items", [])
        gas_accessory_data = data.get("gas_accessory_items", [])
        if not isinstance(accessory_data, list) or not isinstance(gas_accessory_data, list):
            raise ValidationError({"accessory_items": "Accessories must be a list."})
        if status_value == "COMPLETE" and not (accessory_data or gas_accessory_data):
            raise ValidationError(
                {"accessory_items": "Select at least one registered accessory for a complete sale."}
            )
        if status_value != "COMPLETE" and (accessory_data or gas_accessory_data):
            raise ValidationError(
                {"accessory_items": "Registered accessories can only be included in a complete sale."}
            )

        accessories = []
        product_ids = []
        for item in accessory_data:
            try:
                product_id = int(item["product"])
                accessory_quantity = int(item["quantity"])
            except (KeyError, TypeError, ValueError):
                raise ValidationError(
                    {"accessory_items": "Each accessory needs a product and valid quantity."}
                )
            if accessory_quantity < 1 or product_id in product_ids:
                raise ValidationError(
                    {"accessory_items": "Accessory quantities must be positive and each product can only be selected once."}
                )
            product_ids.append(product_id)
            accessories.append((product_id, accessory_quantity))

        gas_accessories = []
        gas_accessory_ids = []
        for item in gas_accessory_data:
            try:
                accessory_id = int(item["accessory"])
                accessory_quantity = int(item["quantity"])
            except (KeyError, TypeError, ValueError):
                raise ValidationError(
                    {"gas_accessory_items": "Each accessory needs an item and valid quantity."}
                )
            if accessory_quantity < 1 or accessory_id in gas_accessory_ids:
                raise ValidationError(
                    {"gas_accessory_items": "Accessory quantities must be positive and each item can only be selected once."}
                )
            gas_accessory_ids.append(accessory_id)
            gas_accessories.append((accessory_id, accessory_quantity))

        accessory_products = {
            product.pk: product
            for product in Product.objects.filter(pk__in=product_ids, is_active=True)
        }
        if len(accessory_products) != len(product_ids):
            raise ValidationError(
                {"accessory_items": "One or more selected products are unavailable."}
            )

        gas_accessory_objects = {
            accessory.pk: accessory
            for accessory in GasAccessory.objects.filter(
                pk__in=gas_accessory_ids,
                is_active=True,
            )
        }
        if len(gas_accessory_objects) != len(gas_accessory_ids):
            raise ValidationError(
                {"gas_accessory_items": "One or more selected gas accessories are unavailable."}
            )
        if any(
            not accessory_fits_cylinder_size(
                gas_accessory_objects[accessory_id],
                size,
            )
            for accessory_id, _ in gas_accessories
        ):
            raise ValidationError({
                "gas_accessory_items": (
                    f"Choose accessories compatible with the {size.name} cylinder."
                )
            })

        if status_value == "COMPLETE" and not data.get("includes_gas", True):
            raise ValidationError("A complete cylinder sale must include gas.")

        accessories_total = sum(
            (
                accessory_products[product_id].selling_price * accessory_quantity
                for product_id, accessory_quantity in accessories
            ),
            Decimal("0.00"),
        ) + sum(
            (
                gas_accessory_objects[accessory_id].selling_price * accessory_quantity
                for accessory_id, accessory_quantity in gas_accessories
            ),
            Decimal("0.00"),
        )
        cylinder_total = selling_price * quantity
        gross_total = cylinder_total + accessories_total
        tax_rate, tax_amount, tax_included = get_transaction_tax(gross_total)
        amount_due = gross_total if tax_included else gross_total + tax_amount
        payments = validate_gas_payments(data, amount_due)
        payment_method, bank_name, transaction_reference = legacy_payment_fields(
            data,
            payments,
        )
        tx_reference = reference("GCS")
        sale = NewCylinderSale.objects.create(
            reference=tx_reference,
            location=location,
            brand=brand,
            size=size,
            status=status_value,
            quantity=quantity,
            selling_price=selling_price,
            accessories_total=accessories_total,
            tax_rate=tax_rate,
            tax_amount=tax_amount,
            tax_included=tax_included,
            deposit_amount=deposit_amount,
            includes_gas=(
                True if status_value == "COMPLETE" else data.get("includes_gas", True)
            ),
            customer_name=data.get("customer_name", ""),
            customer_phone=data.get("customer_phone", ""),
            accessories=data.get("accessories", []),
            payment_method=payment_method,
            bank_name=bank_name,
            transaction_reference=transaction_reference,
            recorded_by=request.user,
        )
        save_gas_payments(sale, payments, request.user)
        for product_id, accessory_quantity in accessories:
            product = accessory_products[product_id]
            NewCylinderSaleAccessory.objects.create(
                sale=sale,
                product=product,
                quantity=accessory_quantity,
                unit_price=product.selling_price,
            )
            try:
                change_stock(
                    product=product,
                    location=location,
                    quantity_delta=-accessory_quantity,
                    movement_type=StockMovement.MovementType.ISSUE,
                    user=request.user,
                    reference=tx_reference,
                    notes="Included in complete cylinder sale.",
                    unit_cost=product.cost_price,
                )
            except ValueError as exc:
                raise ValidationError(str(exc))

        for accessory_id, accessory_quantity in gas_accessories:
            accessory = gas_accessory_objects[accessory_id]
            GasCylinderSaleAccessory.objects.create(
                sale=sale,
                accessory=accessory,
                quantity=accessory_quantity,
                unit_price=accessory.selling_price,
            )
            change_gas_accessory_stock(
                location=location,
                accessory=accessory,
                quantity_delta=-accessory_quantity,
                movement_type=GasAccessoryStockMovement.MovementType.SALE,
                performed_by=request.user,
                unit_cost=accessory.cost_price,
                reference_value=tx_reference,
                notes="Included in complete cylinder sale.",
            )

        cylinder_status = "FULL" if status_value == "COMPLETE" else status_value
        movement_type = (
            GasStockMovement.MovementType.EMPTY_CYLINDER_SALE
            if cylinder_status == "EMPTY"
            else GasStockMovement.MovementType.NEW_CYLINDER_SALE
        )
        change_gas_stock(location=location, brand=brand, size=size, cylinder_status=cylinder_status,
                         quantity_delta=-quantity, movement_type=movement_type,
                         performed_by=request.user, reference_value=tx_reference)
        if deposit_amount > 0:
            CylinderDeposit.objects.create(
                reference=reference("DEP"),
                customer_name=data.get("customer_name", ""),
                customer_phone=data.get("customer_phone", ""),
                brand=brand,
                size=size,
                amount=deposit_amount,
                received_by=request.user,
            )
        return Response(NewCylinderSaleSerializer(sale).data, status=status.HTTP_201_CREATED)


class GasAccessorySaleViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = GasAccessorySale.objects.select_related(
        "location", "recorded_by"
    ).prefetch_related("items__accessory", "payments")
    serializer_class = GasAccessorySaleSerializer
    permission_classes = [IsAuthenticated, GasTransactionPermission]

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        if not (
            user.is_superuser
            or getattr(user, "role", "") in {
                "ADMINISTRATOR",
                "STORE_MANAGER",
                "SUPERVISOR",
            }
        ):
            queryset = queryset.filter(recorded_by=user)
        location = self.request.query_params.get("location")
        if location:
            queryset = queryset.filter(location_id=location)
        date_from = self.request.query_params.get("date_from")
        date_to = self.request.query_params.get("date_to")
        if date_from:
            queryset = queryset.filter(created_at__date__gte=date_from)
        if date_to:
            queryset = queryset.filter(created_at__date__lte=date_to)
        return queryset

    @action(detail=False, methods=["post"])
    @transaction.atomic
    def create_sale(self, request):
        data = request.data
        try:
            location = StockLocation.objects.get(
                pk=data["location"],
                is_active=True,
            )
        except (KeyError, TypeError, ValueError, StockLocation.DoesNotExist):
            raise ValidationError("Choose a valid active stock location.")
        customer_name = str(data.get("customer_name", "")).strip()
        customer_phone = str(data.get("customer_phone", "")).strip()
        if len(customer_name) > 150 or len(customer_phone) > 30:
            raise ValidationError(
                "Customer name must be 150 characters or less and phone 30 characters or less."
            )

        item_data = data.get("items", [])
        if not isinstance(item_data, list) or not item_data:
            raise ValidationError({"items": "Add at least one gas accessory."})

        quantities = {}
        for item in item_data:
            try:
                accessory_id = int(item["accessory"])
                quantity = int(item["quantity"])
            except (KeyError, TypeError, ValueError):
                raise ValidationError(
                    {"items": "Each accessory needs an item and valid quantity."}
                )
            if quantity < 1 or accessory_id in quantities:
                raise ValidationError(
                    {"items": "Quantities must be positive and each accessory can only be listed once."}
                )
            quantities[accessory_id] = quantity

        accessories = {
            accessory.pk: accessory
            for accessory in GasAccessory.objects.select_for_update().filter(
                pk__in=quantities,
                is_active=True,
            )
        }
        if len(accessories) != len(quantities):
            raise ValidationError({"items": "One or more accessories are unavailable."})

        for accessory_id, quantity in quantities.items():
            available = GasAccessoryStock.objects.select_for_update().filter(
                location=location,
                accessory_id=accessory_id,
            ).first()
            available_quantity = available.quantity if available else 0
            if quantity > available_quantity:
                accessory = accessories[accessory_id]
                raise ValidationError({
                    "items": (
                        f"Insufficient {accessory.name} stock at {location.name}. "
                        f"Available quantity: {available_quantity}."
                    )
                })

        subtotal = sum(
            (
                accessories[accessory_id].selling_price * quantity
                for accessory_id, quantity in quantities.items()
            ),
            Decimal("0.00"),
        )
        tax_rate, tax_amount, tax_included = get_transaction_tax(subtotal)
        amount_due = subtotal if tax_included else subtotal + tax_amount
        payments = validate_gas_payments(data, amount_due)
        payment_method, bank_name, transaction_reference = legacy_payment_fields(data, payments)
        sale = GasAccessorySale.objects.create(
            reference=reference("GAS"),
            location=location,
            customer_name=customer_name,
            customer_phone=customer_phone,
            subtotal=subtotal,
            tax_rate=tax_rate,
            tax_amount=tax_amount,
            tax_included=tax_included,
            payment_method=payment_method,
            bank_name=bank_name,
            transaction_reference=transaction_reference,
            recorded_by=request.user,
        )
        save_gas_payments(sale, payments, request.user)
        for accessory_id, quantity in quantities.items():
            accessory = accessories[accessory_id]
            GasAccessorySaleItem.objects.create(
                sale=sale,
                accessory=accessory,
                quantity=quantity,
                unit_price=accessory.selling_price,
            )
            change_gas_accessory_stock(
                location=location,
                accessory=accessory,
                quantity_delta=-quantity,
                movement_type=GasAccessoryStockMovement.MovementType.SALE,
                performed_by=request.user,
                unit_cost=accessory.cost_price,
                reference_value=sale.reference,
                notes="Standalone gas accessory sale.",
            )
        return Response(
            GasAccessorySaleSerializer(sale).data,
            status=status.HTTP_201_CREATED,
        )


class GasReportAPIView(APIView):
    permission_classes = [IsAuthenticated, GasAuthorizedPermission]

    def get(self, request):
        date_from = request.query_params.get("date_from")
        date_to = request.query_params.get("date_to")

        def apply_date(queryset, field="created_at"):
            if date_from:
                queryset = queryset.filter(**{f"{field}__date__gte": date_from})
            if date_to:
                queryset = queryset.filter(**{f"{field}__date__lte": date_to})
            return queryset

        refills = apply_date(GasRefill.objects.all())
        exchanges = apply_date(GasExchange.objects.all())
        purchases = apply_date(GasPurchase.objects.all())
        sales = apply_date(NewCylinderSale.objects.all())
        standalone_accessory_sales_queryset = apply_date(
            GasAccessorySale.objects.all()
        )
        standalone_accessory_sales = list(standalone_accessory_sales_queryset)
        stocks = GasStock.objects.select_related("location", "brand", "size")
        low_stock_alerts = [
            {
                **GasStockSerializer(stock).data,
                "suggested_reorder_quantity": max(1 - stock.full_quantity, 0),
            }
            for stock in stocks.filter(full_quantity__lte=1).order_by(
                "location__name",
                "brand__name",
                "size__weight_kg",
            )
        ]
        today = timezone.localdate()
        inspection_alerts = [
            {
                **GasCylinderSerializer(cylinder).data,
                "inspection_status": (
                    "OVERDUE"
                    if cylinder.next_inspection_date < today
                    else "DUE TODAY"
                ),
            }
            for cylinder in GasCylinder.objects.filter(
                active=True,
                next_inspection_date__lte=today,
            ).select_related("location", "brand", "size").order_by(
                "next_inspection_date",
                "serial_number",
            )
        ]
        deposit_total = CylinderDeposit.objects.filter(status=CylinderDeposit.Status.OUTSTANDING).aggregate(
            total=Sum("amount")
        )["total"] or Decimal("0.00")

        refill_sales = refills.aggregate(total=Sum("total_amount"))["total"] or Decimal("0.00")
        exchange_sales = exchanges.aggregate(total=Sum("refill_payment"))["total"] or Decimal("0.00")
        cylinder_sales = sales.aggregate(
            total=Sum(F("selling_price") * F("quantity"))
        )["total"] or Decimal("0.00")
        complete_accessory_sales = sales.aggregate(
            total=Sum("accessories_total")
        )["total"] or Decimal("0.00")
        cylinder_sales_total = cylinder_sales + complete_accessory_sales
        purchase_cost = purchases.aggregate(total=Sum("purchase_price"))["total"] or Decimal("0.00")
        tax_if_excluded = Case(
            When(tax_included=False, then=F("tax_amount")),
            default=Value(Decimal("0.00")),
            output_field=DecimalField(max_digits=14, decimal_places=2),
        )
        gross_refill_sales = refills.aggregate(
            total=Sum(F("total_amount") + tax_if_excluded)
        )["total"] or Decimal("0.00")
        gross_exchange_sales = exchanges.aggregate(
            total=Sum(F("refill_payment") + tax_if_excluded)
        )["total"] or Decimal("0.00")
        gross_cylinder_sales = sales.aggregate(
            total=Sum(
                F("selling_price") * F("quantity")
                + F("accessories_total")
                + tax_if_excluded
            )
        )["total"] or Decimal("0.00")
        standalone_accessory_sales_amount = standalone_accessory_sales_queryset.aggregate(
            total=Sum(F("subtotal") + tax_if_excluded)
        )["total"] or Decimal("0.00")
        standalone_accessory_sales_base = standalone_accessory_sales_queryset.aggregate(
            total=Sum("subtotal")
        )["total"] or Decimal("0.00")
        gas_profit = (
            refill_sales
            + exchange_sales
            + cylinder_sales_total
            + standalone_accessory_sales_base
        ) - purchase_cost

        return Response({
            "daily": {
                "refills": refills.count(),
                "refill_sales": refill_sales,
                "exchanges": exchanges.count(),
                "exchange_sales": exchange_sales,
                "new_cylinder_sales": sales.count(),
                "new_cylinder_sales_amount": cylinder_sales_total,
                "complete_accessory_sales": complete_accessory_sales,
                "standalone_accessory_sales": len(standalone_accessory_sales),
                "standalone_accessory_sales_amount": sum(
                    (sale.subtotal for sale in standalone_accessory_sales),
                    Decimal("0.00"),
                ),
                "gross_revenue": (
                    gross_refill_sales
                    + gross_exchange_sales
                    + gross_cylinder_sales
                    + standalone_accessory_sales_amount
                ),
                "purchases": purchases.count(),
                "purchase_cost": purchase_cost,
                "gas_profit": gas_profit,
                "cylinders_issued": (
                    GasStockMovement.objects.filter(
                        movement_type__in=[
                            "REFILL_ISSUE",
                            "EXCHANGE_ISSUE",
                            "NEW_CYLINDER_SALE",
                        ]
                    ).aggregate(total=Sum("quantity_delta"))["total"] or 0
                ) * -1,
                "cylinders_received_or_returned": (
                    GasStockMovement.objects.filter(
                        movement_type__in=[
                            "EXCHANGE_RECEIVED",
                            "REFILL_RETURN",
                        ]
                    ).aggregate(total=Sum("quantity_delta"))["total"] or 0
                ),
            },
            "stock": {
                "full_cylinders": sum(stock.full_quantity for stock in stocks),
                "empty_cylinders": sum(stock.empty_quantity for stock in stocks),
            },
            "low_stock_alerts": low_stock_alerts,
            "inspection_alerts": inspection_alerts,
            "outstanding_cylinder_deposits": deposit_total,
            "movements": GasMovementSerializer(
                GasStockMovement.objects.select_related("location", "brand", "size").order_by("-created_at")[:200],
                many=True,
            ).data,
        })
