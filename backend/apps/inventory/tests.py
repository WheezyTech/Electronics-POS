from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.products.models import Category, Product, ProductBarcode, Unit
from .models import StockBalance, StockLocation, StockMovement
from .services import change_stock, transfer_stock


class OpeningStockTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.manager = get_user_model().objects.create_user(
            username="manager",
            email="manager@example.com",
            password="Secure-manager-password-928!",
            role="STORE_MANAGER",
        )
        self.admin = get_user_model().objects.create_user(
            username="inventory-admin",
            email="inventory-admin@example.com",
            password="Secure-admin-password-928!",
            role="ADMINISTRATOR",
        )
        self.supervisor = get_user_model().objects.create_user(
            username="inventory-supervisor",
            email="inventory-supervisor@example.com",
            password="Secure-supervisor-password-928!",
            role="SUPERVISOR",
        )
        self.client.force_authenticate(user=self.manager)
        self.location = StockLocation.objects.create(
            name="Main shop",
            code="MAIN",
            is_default=True,
        )
        category = Category.objects.create(name="Electronics")
        unit = Unit.objects.create(name="Piece", abbreviation="pc")
        self.product = Product.objects.create(
            name="Test phone",
            sku="TEST-PHONE",
            category=category,
            unit=unit,
            cost_price="100.00",
            selling_price="150.00",
        )

    def test_scanned_registered_barcode_shows_product_and_records_receipt(self):
        ProductBarcode.objects.create(
            product=self.product,
            barcode="6000000000001",
            barcode_type=ProductBarcode.BarcodeType.EAN13,
            is_primary=True,
        )

        lookup = self.client.get(
            reverse("stock-scan-receive"),
            {"code": "6000000000001"},
        )

        self.assertEqual(lookup.status_code, 200)
        self.assertEqual(lookup.data["id"], self.product.id)
        self.assertEqual(lookup.data["name"], self.product.name)

        response = self.client.post(
            reverse("stock-scan-receive"),
            {
                "code": "6000000000001",
                "location": self.location.id,
                "quantity": "4",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertFalse(response.data["barcode_registered"])
        self.assertEqual(
            StockBalance.objects.get(
                product=self.product,
                location=self.location,
            ).quantity_on_hand,
            Decimal("4.000"),
        )
        self.assertEqual(
            response.data["movement"]["movement_type"],
            StockMovement.MovementType.RECEIPT,
        )

    def test_supervisor_can_register_unknown_barcode_and_receive_stock(self):
        self.client.force_authenticate(user=self.supervisor)

        response = self.client.post(
            reverse("stock-scan-receive"),
            {
                "code": "QR-NEW-PHONE-001",
                "product": self.product.id,
                "location": self.location.id,
                "quantity": "3",
                "barcode_type": ProductBarcode.BarcodeType.QR,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(response.data["barcode_registered"])
        barcode = ProductBarcode.objects.get(barcode="QR-NEW-PHONE-001")
        self.assertEqual(barcode.product, self.product)
        self.assertEqual(barcode.barcode_type, ProductBarcode.BarcodeType.QR)
        self.assertEqual(
            StockBalance.objects.get(
                product=self.product,
                location=self.location,
            ).quantity_on_hand,
            Decimal("3.000"),
        )

    def test_unknown_scan_requires_existing_product_selection(self):
        response = self.client.post(
            reverse("stock-scan-receive"),
            {
                "code": "UNKNOWN-CODE",
                "location": self.location.id,
                "quantity": "3",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            ProductBarcode.objects.filter(barcode="UNKNOWN-CODE").exists()
        )
        self.assertFalse(
            StockBalance.objects.filter(
                product=self.product,
                location=self.location,
            ).exists()
        )

    def test_cashier_cannot_use_scan_receiving_or_register_barcode(self):
        cashier = get_user_model().objects.create_user(
            username="scan-cashier",
            email="scan-cashier@example.com",
            password="Secure-cashier-password-928!",
            role="CASHIER",
        )
        self.client.force_authenticate(user=cashier)

        response = self.client.post(
            reverse("stock-scan-receive"),
            {
                "code": "UNAUTHORIZED-CODE",
                "product": self.product.id,
                "location": self.location.id,
                "quantity": "1",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            ProductBarcode.objects.filter(barcode="UNAUTHORIZED-CODE").exists()
        )

    def test_scan_cannot_assign_known_barcode_to_a_different_product(self):
        ProductBarcode.objects.create(
            product=self.product,
            barcode="6000000000002",
        )
        other_product = Product.objects.create(
            name="Other product",
            sku="OTHER-PRODUCT",
            category=self.product.category,
            unit=self.product.unit,
            cost_price="50.00",
            selling_price="75.00",
        )

        response = self.client.post(
            reverse("stock-scan-receive"),
            {
                "code": "6000000000002",
                "product": other_product.id,
                "location": self.location.id,
                "quantity": "2",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            StockBalance.objects.filter(
                product=other_product,
                location=self.location,
            ).exists()
        )

    def test_manager_can_enter_existing_stock_without_a_receipt(self):
        response = self.client.post(
            reverse("stock-adjustment"),
            {
                "product": self.product.id,
                "location": self.location.id,
                "quantity": "12",
                "reference": "OPENING",
                "notes": "Opening stock entered manually.",
            },
        )

        self.assertEqual(response.status_code, 201)
        balance = StockBalance.objects.get(
            product=self.product,
            location=self.location,
        )
        self.assertEqual(balance.quantity_on_hand, 12)
        self.assertEqual(
            StockMovement.objects.get(balance=balance).movement_type,
            StockMovement.MovementType.ADJUSTMENT,
        )

    def test_manager_can_add_and_remove_stock_with_audited_adjustments(self):
        for quantity in ("5", "-2"):
            response = self.client.post(
                reverse("stock-adjustment"),
                {
                    "product": self.product.id,
                    "location": self.location.id,
                    "quantity": quantity,
                    "notes": "Manual inventory correction.",
                },
            )
            self.assertEqual(response.status_code, 201)

        balance = StockBalance.objects.get(
            product=self.product,
            location=self.location,
        )
        self.assertEqual(balance.quantity_on_hand, 3)
        self.assertCountEqual(
            list(
                StockMovement.objects.filter(balance=balance)
                .values_list("quantity_delta", flat=True)
            ),
            [Decimal("5.000"), Decimal("-2.000")],
        )

    def test_stock_cannot_be_adjusted_below_reserved_quantity(self):
        self.client.post(
            reverse("stock-adjustment"),
            {
                "product": self.product.id,
                "location": self.location.id,
                "quantity": "5",
            },
        )
        balance = StockBalance.objects.get(
            product=self.product,
            location=self.location,
        )
        balance.quantity_reserved = 3
        balance.save(update_fields=["quantity_reserved"])

        response = self.client.post(
            reverse("stock-adjustment"),
            {
                "product": self.product.id,
                "location": self.location.id,
                "quantity": "-3",
            },
        )

        self.assertEqual(response.status_code, 400)
        balance.refresh_from_db()
        self.assertEqual(balance.quantity_on_hand, 5)

    def test_cashier_cannot_manually_adjust_stock(self):
        cashier = get_user_model().objects.create_user(
            username="inventory-cashier",
            email="inventory-cashier@example.com",
            password="Secure-cashier-password-928!",
            role="CASHIER",
        )
        self.client.force_authenticate(user=cashier)

        response = self.client.post(
            reverse("stock-adjustment"),
            {
                "product": self.product.id,
                "location": self.location.id,
                "quantity": "1",
            },
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            StockBalance.objects.filter(
                product=self.product,
                location=self.location,
            ).exists()
        )

    def test_only_administrators_can_edit_movements_and_balance_history_reflows(self):
        first = change_stock(
            product=self.product,
            location=self.location,
            quantity_delta=5,
            movement_type=StockMovement.MovementType.RECEIPT,
            user=self.manager,
        )
        second = change_stock(
            product=self.product,
            location=self.location,
            quantity_delta=-2,
            movement_type=StockMovement.MovementType.ISSUE,
            user=self.manager,
        )
        url = reverse("stock-movement-edit", args=[first.pk])
        payload = {"quantity_delta": "4.000", "reference": "corrected"}

        self.client.force_authenticate(user=self.manager)
        response = self.client.patch(url, payload, format="json")
        self.assertEqual(response.status_code, 403)

        self.client.force_authenticate(user=self.admin)
        response = self.client.patch(url, payload, format="json")

        self.assertEqual(response.status_code, 200, response.data)
        first.refresh_from_db()
        second.refresh_from_db()
        balance = StockBalance.objects.get(
            product=self.product,
            location=self.location,
        )
        self.assertEqual(first.quantity_after, Decimal("4.000"))
        self.assertEqual(first.reference, "corrected")
        self.assertEqual(second.quantity_before, Decimal("4.000"))
        self.assertEqual(second.quantity_after, Decimal("2.000"))
        self.assertEqual(balance.quantity_on_hand, Decimal("2.000"))

    def test_movement_edit_rejects_negative_later_balance_without_partial_changes(self):
        first = change_stock(
            product=self.product,
            location=self.location,
            quantity_delta=5,
            movement_type=StockMovement.MovementType.RECEIPT,
            user=self.manager,
        )
        later = change_stock(
            product=self.product,
            location=self.location,
            quantity_delta=-4,
            movement_type=StockMovement.MovementType.ISSUE,
            user=self.manager,
        )
        self.client.force_authenticate(user=self.admin)

        response = self.client.patch(
            reverse("stock-movement-edit", args=[first.pk]),
            {"quantity_delta": "3.000"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        first.refresh_from_db()
        later.refresh_from_db()
        balance = StockBalance.objects.get(
            product=self.product,
            location=self.location,
        )
        self.assertEqual(first.quantity_delta, Decimal("5.000"))
        self.assertEqual(later.quantity_before, Decimal("5.000"))
        self.assertEqual(balance.quantity_on_hand, Decimal("1.000"))

    def test_editing_a_transfer_movement_updates_both_transfer_legs(self):
        destination = StockLocation.objects.create(
            name="Second shop",
            code="SECOND",
        )
        change_stock(
            product=self.product,
            location=self.location,
            quantity_delta=10,
            movement_type=StockMovement.MovementType.RECEIPT,
            user=self.manager,
        )
        outgoing, incoming = transfer_stock(
            product=self.product,
            source=self.location,
            destination=destination,
            quantity=4,
            user=self.manager,
        )
        self.client.force_authenticate(user=self.admin)

        response = self.client.patch(
            reverse("stock-movement-edit", args=[outgoing.pk]),
            {"quantity_delta": "-6.000"},
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)
        outgoing.refresh_from_db()
        incoming.refresh_from_db()
        self.assertEqual(outgoing.quantity_delta, Decimal("-6.000"))
        self.assertEqual(incoming.quantity_delta, Decimal("6.000"))
        self.assertEqual(
            StockBalance.objects.get(
                product=self.product,
                location=self.location,
            ).quantity_on_hand,
            Decimal("4.000"),
        )
        self.assertEqual(
            StockBalance.objects.get(
                product=self.product,
                location=destination,
            ).quantity_on_hand,
            Decimal("6.000"),
        )
