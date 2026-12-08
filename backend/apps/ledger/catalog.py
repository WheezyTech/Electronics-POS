from decimal import Decimal

from django.db.models import Q
from rest_framework.exceptions import ValidationError

from apps.gas.models import (
    GasAccessoryStock,
    GasPurchase,
    GasStock,
    NewCylinderSale,
)
from apps.inventory.models import StockBalance, StockLocation

from .models import LedgerEntry, LedgerLine


def catalog_for_sector(sector, location_id, record_type):
    location = StockLocation.objects.filter(
        pk=location_id,
        is_active=True,
    ).first()
    if not location:
        raise ValidationError({"location": "Select an active stock location."})

    if sector == LedgerEntry.Sector.ELECTRONICS:
        balances = StockBalance.objects.filter(
            location=location,
            product__is_active=True,
        ).filter(
            ~Q(product__category__name__iregex=r".*(gas|lpg).*")
            & ~Q(product__product_type__name__iregex=r".*(gas|lpg).*")
        ).select_related("product")
        return [
            {
                "item_type": LedgerLine.ItemType.ELECTRONICS_PRODUCT,
                "item_id": balance.product_id,
                "name": balance.product.name,
                "sku": balance.product.sku,
                "location": location.pk,
                "location_name": location.name,
                "available_quantity": balance.quantity_on_hand - balance.quantity_reserved,
                "unit_price": (
                    balance.product.cost_price
                    if record_type == LedgerEntry.RecordType.CREDITOR
                    else balance.product.selling_price
                ),
            }
            for balance in balances
            if balance.quantity_on_hand > balance.quantity_reserved
        ]

    if sector != LedgerEntry.Sector.GAS_LPG:
        raise ValidationError({"sector": "Select a valid business sector."})

    accessories = GasAccessoryStock.objects.filter(
        location=location,
        accessory__is_active=True,
        quantity__gt=0,
    ).select_related("accessory")
    items = [
        {
            "item_type": LedgerLine.ItemType.GAS_ACCESSORY,
            "item_id": stock.accessory_id,
            "name": str(stock.accessory),
            "sku": stock.accessory.sku,
            "location": location.pk,
            "location_name": location.name,
            "available_quantity": Decimal(stock.quantity),
            "unit_price": (
                stock.accessory.cost_price
                if record_type == LedgerEntry.RecordType.CREDITOR
                else stock.accessory.selling_price
            ),
        }
        for stock in accessories
    ]

    cylinders = GasStock.objects.filter(
        location=location,
    ).select_related("brand", "size")
    for stock in cylinders:
        for cylinder_status, available in (
            ("FULL", stock.full_quantity),
            ("EMPTY", stock.empty_quantity),
        ):
            if available <= 0:
                continue
            name = f"{stock.brand.name} {stock.size.name} cylinder ({cylinder_status.lower()})"
            previous_sale = NewCylinderSale.objects.filter(
                location=location,
                brand=stock.brand,
                size=stock.size,
                status=cylinder_status,
            ).order_by("-created_at").first()
            price = previous_sale.selling_price if previous_sale else Decimal("0.00")
            if record_type == LedgerEntry.RecordType.CREDITOR:
                purchase = GasPurchase.objects.filter(
                    location=location,
                    brand=stock.brand,
                    size=stock.size,
                    full_cylinders_received__gt=0,
                ).order_by("-created_at").first()
                if purchase:
                    price = purchase.purchase_price / purchase.full_cylinders_received

            items.append({
                "item_type": (
                    LedgerLine.ItemType.FULL_CYLINDER
                    if cylinder_status == "FULL"
                    else LedgerLine.ItemType.EMPTY_CYLINDER
                ),
                "item_id": stock.pk,
                "name": name,
                "sku": "",
                "location": location.pk,
                "location_name": location.name,
                "available_quantity": Decimal(available),
                "unit_price": price,
            })
    return items


def resolve_catalog_item(sector, record_type, item_type, item_id, location_id):
    item = next(
        (
            row
            for row in catalog_for_sector(sector, location_id, record_type)
            if row["item_type"] == item_type and row["item_id"] == item_id
        ),
        None,
    )
    if item is None:
        raise ValidationError(
            "The selected item is not available in stock for this business and location."
        )
    return item
