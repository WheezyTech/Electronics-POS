from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib import admin
from django.test import RequestFactory, TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.configuration.models import BusinessSettings
from apps.inventory.models import StockBalance, StockLocation, StockMovement
from apps.purchases.models import Supplier
from apps.products.models import Category, Product, Unit
from .models import (
    GasBrand,
    GasCylinder,
    GasCylinderSize,
    GasExchange,
    GasAccessory,
    GasAccessorySale,
    GasAccessoryStock,
    GasAccessoryStockMovement,
    GasCylinderSaleAccessory,
    GasPayment,
    GasPurchase,
    GasRefill,
    GasRefillItem,
    GasStock,
    GasStockMovement,
    NewCylinderSale,
    NewCylinderSaleAccessory,
)


class GasExchangeTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(
            username="gas-manager",
            email="gas-manager@example.test",
            password="test-password",
            role="STORE_MANAGER",
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.location = StockLocation.objects.create(name="Gas Store", code="GAS")
        self.brand = GasBrand.objects.create(name="Total")
        self.size = GasCylinderSize.objects.create(name="13kg", weight_kg=13)

    def test_admin_can_set_refill_created_at(self):
        from .admin import GasRefillAdmin

        request = RequestFactory().get("/admin/gas/gasrefill/add/")
        request.user = self.user
        form = GasRefillAdmin(GasRefill, admin.site).get_form(request)

        self.assertIn("created_at", form.base_fields)

    def test_report_lists_low_stock_and_due_inspection_alerts(self):
        zero_stock_brand = GasBrand.objects.create(name="Zero stock")
        normal_stock_brand = GasBrand.objects.create(name="Normal stock")
        GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=1,
        )
        GasStock.objects.create(
            location=self.location,
            brand=zero_stock_brand,
            size=self.size,
            full_quantity=0,
        )
        GasStock.objects.create(
            location=self.location,
            brand=normal_stock_brand,
            size=self.size,
            full_quantity=2,
        )

        today = timezone.localdate()
        GasCylinder.objects.create(
            serial_number="CYL-DUE",
            brand=self.brand,
            size=self.size,
            location=self.location,
            next_inspection_date=today,
        )
        GasCylinder.objects.create(
            serial_number="CYL-OVERDUE",
            brand=self.brand,
            size=self.size,
            location=self.location,
            next_inspection_date=today - timedelta(days=1),
        )
        GasCylinder.objects.create(
            serial_number="CYL-FUTURE",
            brand=self.brand,
            size=self.size,
            location=self.location,
            next_inspection_date=today + timedelta(days=1),
        )
        GasCylinder.objects.create(
            serial_number="CYL-INACTIVE",
            brand=self.brand,
            size=self.size,
            location=self.location,
            next_inspection_date=today,
            active=False,
        )

        response = self.client.get("/api/gas/reports/")

        self.assertEqual(response.status_code, 200)
        stock_alerts = {
            alert["brand_name"]: alert
            for alert in response.data["low_stock_alerts"]
        }
        self.assertCountEqual(
            stock_alerts,
            [self.brand.name, zero_stock_brand.name],
        )
        self.assertEqual(
            stock_alerts[self.brand.name]["suggested_reorder_quantity"],
            0,
        )
        self.assertEqual(
            stock_alerts[zero_stock_brand.name]["suggested_reorder_quantity"],
            1,
        )
        inspection_alerts = {
            alert["serial_number"]: alert
            for alert in response.data["inspection_alerts"]
        }
        self.assertEqual(set(inspection_alerts), {"CYL-DUE", "CYL-OVERDUE"})
        self.assertEqual(
            inspection_alerts["CYL-DUE"]["inspection_status"],
            "DUE TODAY",
        )
        self.assertEqual(
            inspection_alerts["CYL-OVERDUE"]["inspection_status"],
            "OVERDUE",
        )

    def test_report_includes_taxed_gas_revenue_and_accessory_profit(self):
        GasRefill.objects.create(
            reference="REPORT-REFILL",
            location=self.location,
            brand=self.brand,
            size=self.size,
            refill_price="100.00",
            total_amount="100.00",
            tax_amount="16.00",
            recorded_by=self.user,
        )
        GasExchange.objects.create(
            reference="REPORT-EXCHANGE",
            location=self.location,
            brand=self.brand,
            size=self.size,
            customer_name="",
            refill_payment="50.00",
            tax_amount="8.00",
            recorded_by=self.user,
        )
        NewCylinderSale.objects.create(
            reference="REPORT-CYLINDER",
            location=self.location,
            brand=self.brand,
            size=self.size,
            status="FULL",
            selling_price="20.00",
            accessories_total="10.00",
            tax_amount="5.00",
            recorded_by=self.user,
        )
        GasAccessorySale.objects.create(
            reference="REPORT-ACCESSORY",
            location=self.location,
            subtotal="5.00",
            tax_amount="1.00",
            recorded_by=self.user,
        )

        response = self.client.get("/api/gas/reports/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["daily"]["gross_revenue"], Decimal("215.00"))
        self.assertEqual(response.data["daily"]["gas_profit"], Decimal("185.00"))

    def test_exchange_issues_full_and_receives_empty(self):
        stock = GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=2,
            empty_quantity=4,
        )

        response = self.client.post(
            "/api/gas/exchanges/create_exchange/",
            {
                "location": self.location.pk,
                "brand": self.brand.pk,
                "size": self.size.pk,
                "quantity": 1,
                "refill_payment": "800.00",
                "payment_method": "CASH",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        exchange = GasExchange.objects.get()
        self.assertEqual(exchange.customer_name, "")
        self.assertEqual(exchange.payment_method, "CASH")
        stock.refresh_from_db()
        self.assertEqual(stock.full_quantity, 1)
        self.assertEqual(stock.empty_quantity, 5)
        self.assertEqual(GasExchange.objects.count(), 1)
        movements = {
            movement.cylinder_status: movement.quantity_delta
            for movement in GasStockMovement.objects.all()
        }
        self.assertEqual(movements, {"FULL": -1, "EMPTY": 1})

    def test_refill_exchange_and_cylinder_sale_require_payment_method(self):
        GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=3,
        )
        requests = [
            (
                "/api/gas/refills/create_refill/",
                {
                    "location": self.location.pk,
                    "brand": self.brand.pk,
                    "size": self.size.pk,
                    "quantity": 1,
                    "refill_price": "800.00",
                },
            ),
            (
                "/api/gas/exchanges/create_exchange/",
                {
                    "location": self.location.pk,
                    "brand": self.brand.pk,
                    "size": self.size.pk,
                    "quantity": 1,
                    "refill_payment": "800.00",
                },
            ),
            (
                "/api/gas/sales/create_sale/",
                {
                    "location": self.location.pk,
                    "brand": self.brand.pk,
                    "size": self.size.pk,
                    "status": "FULL",
                    "quantity": 1,
                    "selling_price": "12000.00",
                },
            ),
        ]

        for endpoint, payload in requests:
            response = self.client.post(endpoint, payload, format="json")
            self.assertEqual(response.status_code, 400, response.data)
            self.assertIn("payment_method", response.data)

        self.assertFalse(GasRefill.objects.exists())
        self.assertFalse(GasExchange.objects.exists())
        self.assertFalse(NewCylinderSale.objects.exists())
        self.assertFalse(GasPayment.objects.exists())
        self.assertFalse(GasStockMovement.objects.exists())

    def test_exchange_records_split_payments_including_tax(self):
        BusinessSettings.objects.create(tax_enabled=True, tax_rate=Decimal("16.00"))
        stock = GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=1,
        )

        response = self.client.post(
            "/api/gas/exchanges/create_exchange/",
            {
                "location": self.location.pk,
                "brand": self.brand.pk,
                "size": self.size.pk,
                "quantity": 1,
                "refill_payment": "800.00",
                "payments": [
                    {"payment_method": "CASH", "amount": "400.00"},
                    {
                        "payment_method": "BANK",
                        "bank_name": "KCB",
                        "amount": "528.00",
                        "transaction_reference": "BANK-123",
                    },
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(
            [
                (payment["payment_method"], Decimal(payment["amount"]))
                for payment in response.data["payments"]
            ],
            [
                ("CASH", Decimal("400.00")),
                ("BANK", Decimal("528.00")),
            ],
        )
        self.assertEqual(response.data["payment_method"], "")
        self.assertEqual(GasPayment.objects.count(), 2)
        self.assertEqual(response.data["payments"][1]["bank_name"], "KCB")
        stock.refresh_from_db()
        self.assertEqual(stock.full_quantity, 0)

    def test_bank_payment_requires_a_bank_and_saves_its_selection(self):
        stock = GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=1,
        )
        payload = {
            "location": self.location.pk,
            "brand": self.brand.pk,
            "size": self.size.pk,
            "quantity": 1,
            "refill_payment": "800.00",
            "payment_method": "BANK",
        }

        missing_bank = self.client.post(
            "/api/gas/exchanges/create_exchange/",
            payload,
            format="json",
        )
        self.assertEqual(missing_bank.status_code, 400)
        self.assertIn("bank_name", missing_bank.data[0])

        payload["bank_name"] = "COOP_BANK"
        response = self.client.post(
            "/api/gas/exchanges/create_exchange/",
            payload,
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["bank_name"], "COOP_BANK")
        self.assertEqual(response.data["payments"][0]["bank_name"], "COOP_BANK")
        stock.refresh_from_db()
        self.assertEqual(stock.full_quantity, 0)

    def test_exchange_rejects_split_payments_that_do_not_match_total(self):
        stock = GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=1,
        )

        response = self.client.post(
            "/api/gas/exchanges/create_exchange/",
            {
                "location": self.location.pk,
                "brand": self.brand.pk,
                "size": self.size.pk,
                "quantity": 1,
                "refill_payment": "800.00",
                "payments": [
                    {"payment_method": "CASH", "amount": "300.00"},
                    {
                        "payment_method": "BANK",
                        "bank_name": "KCB",
                        "amount": "400.00",
                    },
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(GasExchange.objects.count(), 0)
        self.assertEqual(GasPayment.objects.count(), 0)
        self.assertEqual(GasStockMovement.objects.count(), 0)
        stock.refresh_from_db()
        self.assertEqual(stock.full_quantity, 1)

    def test_unpaid_refill_is_recorded_without_payments(self):
        GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=2,
        )

        response = self.client.post(
            "/api/gas/refills/create_refill/",
            {
                "location": self.location.pk,
                "brand": self.brand.pk,
                "size": self.size.pk,
                "quantity": 1,
                "refill_price": "100.00",
                "payment_status": "UNPAID",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        refill = GasRefill.objects.get()
        self.assertEqual(refill.payment_status, GasRefill.PaymentStatus.UNPAID)
        self.assertFalse(refill.payments.exists())

    def test_store_manager_can_mark_unpaid_refill_paid(self):
        refill = GasRefill.objects.create(
            reference="UNPAID-REFILL",
            location=self.location,
            brand=self.brand,
            size=self.size,
            refill_price="100.00",
            total_amount="100.00",
            payment_status=GasRefill.PaymentStatus.UNPAID,
            recorded_by=self.user,
        )

        response = self.client.post(
            f"/api/gas/refills/{refill.pk}/mark_paid/",
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)
        refill.refresh_from_db()
        self.assertEqual(refill.payment_status, GasRefill.PaymentStatus.PAID)
        self.assertEqual(refill.paid_by, self.user)
        self.assertIsNotNone(refill.paid_at)

    def test_refill_records_split_payment_allocations(self):
        GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=1,
        )

        response = self.client.post(
            "/api/gas/refills/create_refill/",
            {
                "location": self.location.pk,
                "brand": self.brand.pk,
                "size": self.size.pk,
                "quantity": 1,
                "refill_price": "100.00",
                "payments": [
                    {"payment_method": "CASH", "amount": "40.00"},
                    {
                        "payment_method": "BANK",
                        "bank_name": "KCB",
                        "amount": "60.00",
                    },
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        refill = GasRefill.objects.get()
        self.assertEqual(refill.payments.count(), 2)
        self.assertEqual(refill.payment_method, "")
        self.assertEqual(
            list(refill.payments.values_list("amount", flat=True)),
            [Decimal("40.00"), Decimal("60.00")],
        )

    def test_new_cylinder_sale_records_split_payment_allocations(self):
        GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=1,
        )

        response = self.client.post(
            "/api/gas/sales/create_sale/",
            {
                "location": self.location.pk,
                "brand": self.brand.pk,
                "size": self.size.pk,
                "status": "FULL",
                "quantity": 1,
                "selling_price": "1000.00",
                "payments": [
                    {"payment_method": "CASH", "amount": "500.00"},
                    {
                        "payment_method": "BANK",
                        "bank_name": "COOP_BANK",
                        "amount": "500.00",
                    },
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        sale = NewCylinderSale.objects.get()
        self.assertEqual(sale.payments.count(), 2)
        self.assertEqual(sale.payment_method, "")
        self.assertEqual(
            sum(sale.payments.values_list("amount", flat=True)),
            Decimal("1000.00"),
        )

    def test_exchange_without_full_stock_is_rejected_without_movement(self):
        stock = GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=0,
            empty_quantity=4,
        )

        response = self.client.post(
            "/api/gas/exchanges/create_exchange/",
            {
                "location": self.location.pk,
                "brand": self.brand.pk,
                "size": self.size.pk,
                "customer_name": "Customer",
                "quantity": 1,
                "refill_payment": "800.00",
                "payment_method": "CASH",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        stock.refresh_from_db()
        self.assertEqual(stock.full_quantity, 0)
        self.assertEqual(stock.empty_quantity, 4)
        self.assertEqual(GasExchange.objects.count(), 0)
        self.assertEqual(GasStockMovement.objects.count(), 0)

    def test_stock_adjustment_records_both_stock_types(self):
        response = self.client.post(
            "/api/gas/stock/record/",
            {
                "location": self.location.pk,
                "brand": self.brand.pk,
                "size": self.size.pk,
                "full_quantity": 3,
                "empty_quantity": 2,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        stock = GasStock.objects.get(
            location=self.location, brand=self.brand, size=self.size
        )
        self.assertEqual(stock.full_quantity, 3)
        self.assertEqual(stock.empty_quantity, 2)
        self.assertEqual(GasStockMovement.objects.count(), 2)
        self.assertTrue(
            all(
                movement.notes == ""
                for movement in GasStockMovement.objects.all()
            )
        )

    def test_manager_can_convert_cylinders_between_full_and_empty(self):
        stock = GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=4,
            empty_quantity=1,
        )

        response = self.client.post(
            "/api/gas/stock/convert/",
            {
                "location": self.location.pk,
                "brand": self.brand.pk,
                "size": self.size.pk,
                "from_status": "FULL",
                "quantity": 2,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        stock.refresh_from_db()
        self.assertEqual((stock.full_quantity, stock.empty_quantity), (2, 3))
        movements = list(GasStockMovement.objects.all())
        self.assertEqual(len(movements), 2)
        self.assertEqual(
            {(movement.cylinder_status, movement.quantity_delta) for movement in movements},
            {("FULL", -2), ("EMPTY", 2)},
        )
        self.assertEqual(movements[0].reference, movements[1].reference)

    def test_cylinder_conversion_rejects_insufficient_stock(self):
        stock = GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=1,
        )

        response = self.client.post(
            "/api/gas/stock/convert/",
            {
                "location": self.location.pk,
                "brand": self.brand.pk,
                "size": self.size.pk,
                "from_status": "FULL",
                "quantity": 2,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        stock.refresh_from_db()
        self.assertEqual((stock.full_quantity, stock.empty_quantity), (1, 0))
        self.assertFalse(GasStockMovement.objects.exists())

    def test_cylinder_conversion_rejects_fractional_quantity(self):
        response = self.client.post(
            "/api/gas/stock/convert/",
            {
                "location": self.location.pk,
                "brand": self.brand.pk,
                "size": self.size.pk,
                "from_status": "FULL",
                "quantity": "1.5",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(GasStock.objects.exists())

    def test_cashier_cannot_convert_cylinder_status(self):
        self.user.role = "CASHIER"
        self.user.save(update_fields=["role"])

        response = self.client.post(
            "/api/gas/stock/convert/",
            {
                "location": self.location.pk,
                "brand": self.brand.pk,
                "size": self.size.pk,
                "from_status": "FULL",
                "quantity": 1,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_cashier_can_record_exchange(self):
        self.user.role = "CASHIER"
        self.user.save(update_fields=["role"])
        GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=1,
            empty_quantity=0,
        )

        response = self.client.post(
            "/api/gas/exchanges/create_exchange/",
            {
                "location": self.location.pk,
                "brand": self.brand.pk,
                "size": self.size.pk,
                "customer_name": "Customer",
                "quantity": 1,
                "refill_payment": "800.00",
                "payment_method": "CASH",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            list(
                GasPayment.objects.values_list(
                    "payment_method",
                    "amount",
                )
            ),
            [("CASH", Decimal("800.00"))],
        )

    def test_cashier_cannot_adjust_gas_stock(self):
        self.user.role = "CASHIER"
        self.user.save(update_fields=["role"])

        response = self.client.post(
            "/api/gas/stock/record/",
            {
                "location": self.location.pk,
                "brand": self.brand.pk,
                "size": self.size.pk,
                "full_quantity": 1,
                "empty_quantity": 0,
                "notes": "Unauthorized stock change",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(GasStock.objects.exists())

    def test_gas_cashier_receives_full_and_returns_empty_stock(self):
        from apps.purchases.models import Supplier

        self.user.role = "GAS_LPG_CASHIER"
        self.user.save(update_fields=["role"])
        supplier = Supplier.objects.create(
            name="Gas Supplier",
            phone_number="0700000000",
        )
        stock = GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=2,
            empty_quantity=5,
        )

        response = self.client.post(
            "/api/gas/purchases/create_purchase/",
            {
                "location": self.location.pk,
                "supplier": supplier.pk,
                "brand": self.brand.pk,
                "size": self.size.pk,
                "full_cylinders_received": 3,
                "empty_cylinders_returned": 2,
                "purchase_price": "9000.00",
                "delivery_date": "2026-11-24",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        stock.refresh_from_db()
        self.assertEqual(stock.full_quantity, 5)
        self.assertEqual(stock.empty_quantity, 3)
        movements = {
            movement.cylinder_status: movement.quantity_delta
            for movement in GasStockMovement.objects.filter(
                reference=response.data["reference"]
            )
        }
        self.assertEqual(movements, {"FULL": 3, "EMPTY": -2})

    def test_gas_purchase_rejects_return_above_available_empty_stock(self):
        supplier = Supplier.objects.create(
            name="Gas Supplier",
            phone_number="0700000000",
        )
        stock = GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=2,
            empty_quantity=1,
        )

        response = self.client.post(
            "/api/gas/purchases/create_purchase/",
            {
                "location": self.location.pk,
                "supplier": supplier.pk,
                "brand": self.brand.pk,
                "size": self.size.pk,
                "full_cylinders_received": 3,
                "empty_cylinders_returned": 2,
                "purchase_price": "9000.00",
                "delivery_date": "2026-11-24",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        stock.refresh_from_db()
        self.assertEqual(stock.full_quantity, 2)
        self.assertEqual(stock.empty_quantity, 1)
        self.assertEqual(GasPurchase.objects.count(), 0)
        self.assertFalse(GasStockMovement.objects.exists())

    def test_refill_can_receive_customer_brand_and_issue_another_brand(self):
        customer_brand = GasBrand.objects.create(name="Rubis")
        stock = GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=2,
            empty_quantity=0,
        )

        response = self.client.post(
            "/api/gas/refills/create_refill/",
            {
                "location": self.location.pk,
                "brand": self.brand.pk,
                "customer_brand": customer_brand.pk,
                "size": self.size.pk,
                "quantity": 1,
                "refill_price": "900.00",
                "payment_method": "CASH",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["customer_brand_name"], customer_brand.name)
        refill = GasRefill.objects.get()
        self.assertEqual(refill.brand, self.brand)
        self.assertEqual(refill.customer_brand, customer_brand)
        self.assertEqual(refill.customer_name, "")
        self.assertEqual(refill.customer_phone, "")
        self.assertEqual(refill.payment_method, "CASH")
        stock.refresh_from_db()
        self.assertEqual(stock.full_quantity, 1)
        self.assertEqual(stock.empty_quantity, 0)
        customer_stock = GasStock.objects.get(
            location=self.location, brand=customer_brand, size=self.size
        )
        self.assertEqual(customer_stock.empty_quantity, 1)
        self.assertEqual(
            set(
                GasStockMovement.objects.values_list(
                    "brand_id", "cylinder_status", "quantity_delta"
                )
            ),
            {
                (self.brand.pk, "FULL", -1),
                (customer_brand.pk, "EMPTY", 1),
            },
        )

    def test_refill_records_multiple_brands_and_charges_the_combined_total(self):
        afri_brand = GasBrand.objects.create(name="Afri Gas")
        rubis_brand = GasBrand.objects.create(name="Rubis")
        total_stock = GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=2,
        )
        afri_stock = GasStock.objects.create(
            location=self.location,
            brand=afri_brand,
            size=self.size,
            full_quantity=2,
        )

        response = self.client.post(
            "/api/gas/refills/create_refill/",
            {
                "location": self.location.pk,
                "payment_method": "CASH",
                "items": [
                    {
                        "brand": self.brand.pk,
                        "customer_brand": rubis_brand.pk,
                        "size": self.size.pk,
                        "quantity": 1,
                        "refill_price": "900.00",
                    },
                    {
                        "brand": afri_brand.pk,
                        "customer_brand": afri_brand.pk,
                        "size": self.size.pk,
                        "quantity": 2,
                        "refill_price": "750.00",
                    },
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        refill = GasRefill.objects.get()
        self.assertEqual(refill.total_amount, Decimal("2400.00"))
        self.assertEqual(refill.quantity, 1)
        self.assertEqual(refill.items.count(), 2)
        self.assertEqual(response.data["total_quantity"], 3)
        self.assertEqual(
            {item["brand_name"] for item in response.data["items"]},
            {"Total", "Afri Gas"},
        )
        self.assertEqual(refill.payments.get().amount, Decimal("2400.00"))
        total_stock.refresh_from_db()
        afri_stock.refresh_from_db()
        self.assertEqual(total_stock.full_quantity, 1)
        self.assertEqual(afri_stock.full_quantity, 0)
        self.assertEqual(
            GasStock.objects.get(
                location=self.location,
                brand=rubis_brand,
                size=self.size,
            ).empty_quantity,
            1,
        )
        self.assertEqual(
            GasStock.objects.get(
                location=self.location,
                brand=afri_brand,
                size=self.size,
            ).empty_quantity,
            2,
        )
        self.assertEqual(GasStockMovement.objects.count(), 4)
        filtered_response = self.client.get(
            "/api/gas/refills/",
            {"brand": afri_brand.pk},
        )
        self.assertEqual(filtered_response.status_code, 200)
        self.assertEqual(len(filtered_response.data), 1)

    def test_multi_brand_refill_rolls_back_if_any_line_has_insufficient_stock(self):
        afri_brand = GasBrand.objects.create(name="Afri Gas")
        stock = GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=1,
        )

        response = self.client.post(
            "/api/gas/refills/create_refill/",
            {
                "location": self.location.pk,
                "payment_method": "CASH",
                "items": [
                    {
                        "brand": self.brand.pk,
                        "size": self.size.pk,
                        "quantity": 1,
                        "refill_price": "900.00",
                    },
                    {
                        "brand": afri_brand.pk,
                        "size": self.size.pk,
                        "quantity": 1,
                        "refill_price": "750.00",
                    },
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(GasRefill.objects.exists())
        self.assertFalse(GasRefillItem.objects.exists())
        self.assertFalse(GasPayment.objects.exists())
        self.assertFalse(GasStockMovement.objects.exists())
        stock.refresh_from_db()
        self.assertEqual(stock.full_quantity, 1)

    def create_accessory(self, *, stock_quantity):
        category = Category.objects.create(name="Gas and LPG products")
        unit = Unit.objects.create(name="Piece", abbreviation="pc")
        product = Product.objects.create(
            name="Gas regulator",
            sku="REGULATOR-1",
            category=category,
            unit=unit,
            cost_price=Decimal("500.00"),
            selling_price=Decimal("750.00"),
        )
        balance = StockBalance.objects.create(
            product=product,
            location=self.location,
            quantity_on_hand=stock_quantity,
        )
        return product, balance

    def test_complete_cylinder_sale_deducts_registered_accessory_stock(self):
        gas_stock = GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=2,
            empty_quantity=0,
        )
        accessory, product_balance = self.create_accessory(
            stock_quantity=Decimal("3.000")
        )

        response = self.client.post(
            "/api/gas/sales/create_sale/",
            {
                "location": self.location.pk,
                "brand": self.brand.pk,
                "size": self.size.pk,
                "status": "COMPLETE",
                "quantity": 1,
                "selling_price": "10000.00",
                "includes_gas": True,
                "payment_method": "CASH",
                "accessory_items": [
                    {"product": accessory.pk, "quantity": 1},
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["total_amount"], "10750.00")
        self.assertEqual(response.data["accessory_items"][0]["product_name"], accessory.name)
        sale = NewCylinderSale.objects.get()
        self.assertEqual(sale.status, "COMPLETE")
        self.assertEqual(sale.customer_name, "")
        self.assertEqual(sale.customer_phone, "")
        self.assertEqual(sale.payment_method, "CASH")
        self.assertEqual(sale.accessories_total, Decimal("750.00"))
        self.assertEqual(sale.total_amount, Decimal("10750.00"))
        self.assertEqual(NewCylinderSaleAccessory.objects.count(), 1)
        gas_stock.refresh_from_db()
        product_balance.refresh_from_db()
        self.assertEqual(gas_stock.full_quantity, 1)
        self.assertEqual(product_balance.quantity_on_hand, Decimal("2.000"))
        accessory_movement = StockMovement.objects.get()
        self.assertEqual(accessory_movement.movement_type, "ISSUE")
        self.assertEqual(accessory_movement.quantity_delta, Decimal("-1"))
        report_response = self.client.get("/api/gas/reports/")
        self.assertEqual(report_response.status_code, 200)
        self.assertEqual(
            Decimal(report_response.data["daily"]["new_cylinder_sales_amount"]),
            Decimal("10750.00"),
        )
        self.assertEqual(
            Decimal(report_response.data["daily"]["complete_accessory_sales"]),
            Decimal("750.00"),
        )

    def test_complete_sale_rolls_back_if_accessory_stock_is_insufficient(self):
        gas_stock = GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=1,
            empty_quantity=0,
        )
        accessory, product_balance = self.create_accessory(
            stock_quantity=Decimal("0.000")
        )

        response = self.client.post(
            "/api/gas/sales/create_sale/",
            {
                "location": self.location.pk,
                "brand": self.brand.pk,
                "size": self.size.pk,
                "status": "COMPLETE",
                "quantity": 1,
                "selling_price": "10000.00",
                "includes_gas": True,
                "payment_method": "CASH",
                "accessory_items": [
                    {"product": accessory.pk, "quantity": 1},
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(NewCylinderSale.objects.exists())
        self.assertFalse(NewCylinderSaleAccessory.objects.exists())
        gas_stock.refresh_from_db()
        product_balance.refresh_from_db()
        self.assertEqual(gas_stock.full_quantity, 1)
        self.assertEqual(product_balance.quantity_on_hand, Decimal("0.000"))
        self.assertFalse(GasStockMovement.objects.exists())
        self.assertFalse(StockMovement.objects.exists())


class GasAccessoryInventoryTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_user(
            username="accessory-manager",
            email="accessory-manager@example.test",
            password="test-password",
            role="STORE_MANAGER",
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.location = StockLocation.objects.create(name="LPG Shop", code="LPG")
        self.other_location = StockLocation.objects.create(
            name="LPG Warehouse",
            code="LPG-WH",
        )
        self.brand = GasBrand.objects.create(name="Gas Brand")
        self.size = GasCylinderSize.objects.create(name="13kg", weight_kg=13)

    def create_accessory(self, *, name="Regulator", size="13 kg", price="750.00"):
        return GasAccessory.objects.create(
            name=name,
            sku=f"{name.upper().replace(' ', '-')}-{size.replace(' ', '')}",
            accessory_type=GasAccessory.AccessoryType.REGULATOR,
            compatible_cylinder_size=size,
            cost_price=Decimal("500.00"),
            selling_price=Decimal(price),
        )

    def receive(self, accessory, location, quantity):
        return self.client.post(
            "/api/gas/accessory-stock/record/",
            {
                "accessory": accessory.pk,
                "location": location.pk,
                "quantity_delta": quantity,
                "unit_cost": "500.00",
                "reference": "INV-001",
            },
            format="json",
        )

    def test_standalone_accessory_sale_deducts_only_its_location_stock(self):
        regulator = self.create_accessory()
        self.assertEqual(self.receive(regulator, self.location, 3).status_code, 201)
        self.assertEqual(self.receive(regulator, self.other_location, 5).status_code, 201)

        response = self.client.post(
            "/api/gas/accessory-sales/create_sale/",
            {
                "location": self.location.pk,
                "customer_name": "Customer",
                "payment_method": "CASH",
                "items": [{"accessory": regulator.pk, "quantity": 2}],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["total_amount"], "1500.00")
        self.assertEqual(response.data["items"][0]["accessory_name"], "Regulator")
        self.assertEqual(GasAccessorySale.objects.count(), 1)
        self.assertEqual(GasPayment.objects.count(), 1)
        self.assertEqual(
            GasAccessoryStock.objects.get(
                location=self.location,
                accessory=regulator,
            ).quantity,
            1,
        )
        self.assertEqual(
            GasAccessoryStock.objects.get(
                location=self.other_location,
                accessory=regulator,
            ).quantity,
            5,
        )
        self.assertEqual(
            list(
                GasAccessoryStockMovement.objects.filter(
                    movement_type=GasAccessoryStockMovement.MovementType.SALE
                ).values_list("quantity_delta", flat=True)
            ),
            [-2],
        )

    def test_standalone_sale_with_insufficient_stock_is_rolled_back(self):
        regulator = self.create_accessory()
        self.receive(regulator, self.location, 1)

        response = self.client.post(
            "/api/gas/accessory-sales/create_sale/",
            {
                "location": self.location.pk,
                "payment_method": "CASH",
                "items": [{"accessory": regulator.pk, "quantity": 2}],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(GasAccessorySale.objects.exists())
        self.assertFalse(GasPayment.objects.exists())
        self.assertEqual(
            GasAccessoryStock.objects.get(
                location=self.location,
                accessory=regulator,
            ).quantity,
            1,
        )
        self.assertEqual(
            GasAccessoryStockMovement.objects.filter(
                movement_type=GasAccessoryStockMovement.MovementType.SALE
            ).count(),
            0,
        )

    def test_standalone_sale_records_split_payments_and_tax(self):
        BusinessSettings.objects.create(tax_enabled=True, tax_rate=Decimal("16.00"))
        regulator = self.create_accessory()
        self.receive(regulator, self.location, 2)

        response = self.client.post(
            "/api/gas/accessory-sales/create_sale/",
            {
                "location": self.location.pk,
                "payment_method": "CASH",
                "items": [{"accessory": regulator.pk, "quantity": 1}],
                "payments": [
                    {"payment_method": "CASH", "amount": "500.00"},
                    {
                        "payment_method": "BANK",
                        "bank_name": "COOP_BANK",
                        "amount": "370.00",
                    },
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["tax_amount"], "120.00")
        self.assertEqual(response.data["total_amount"], "870.00")
        self.assertEqual(GasPayment.objects.count(), 2)
        bank_payment = next(
            payment
            for payment in response.data["payments"]
            if payment["payment_method"] == "BANK"
        )
        self.assertEqual(bank_payment["bank_name"], "COOP_BANK")
        self.assertEqual(
            GasPayment.objects.filter(
                gas_accessory_sale__isnull=False,
                gas_refill__isnull=True,
                gas_exchange__isnull=True,
                cylinder_sale__isnull=True,
            ).count(),
            2,
        )

    def test_cashier_cannot_remove_accessory_stock(self):
        regulator = self.create_accessory()
        self.receive(regulator, self.location, 2)
        self.user.role = "CASHIER"
        self.user.save(update_fields=["role"])

        response = self.client.post(
            "/api/gas/accessory-stock/record/",
            {
                "accessory": regulator.pk,
                "location": self.location.pk,
                "quantity_delta": -1,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            GasAccessoryStock.objects.get(
                location=self.location,
                accessory=regulator,
            ).quantity,
            2,
        )

    def test_complete_cylinder_sale_uses_separate_gas_accessory_inventory(self):
        self.create_accessory()
        regulator = GasAccessory.objects.get()
        self.receive(regulator, self.location, 2)
        GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=1,
        )

        response = self.client.post(
            "/api/gas/sales/create_sale/",
            {
                "location": self.location.pk,
                "brand": self.brand.pk,
                "size": self.size.pk,
                "status": "COMPLETE",
                "quantity": 1,
                "selling_price": "10000.00",
                "payment_method": "CASH",
                "gas_accessory_items": [
                    {"accessory": regulator.pk, "quantity": 1},
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(
            response.data["gas_accessory_items"][0]["accessory_name"],
            "Regulator",
        )
        self.assertEqual(
            GasAccessoryStock.objects.get(
                location=self.location,
                accessory=regulator,
            ).quantity,
            1,
        )
        self.assertEqual(GasCylinderSaleAccessory.objects.count(), 1)

    def test_complete_cylinder_sale_rejects_wrong_size_regulator(self):
        regulator = self.create_accessory(size="6 kg")
        self.receive(regulator, self.location, 1)
        GasStock.objects.create(
            location=self.location,
            brand=self.brand,
            size=self.size,
            full_quantity=1,
        )

        response = self.client.post(
            "/api/gas/sales/create_sale/",
            {
                "location": self.location.pk,
                "brand": self.brand.pk,
                "size": self.size.pk,
                "status": "COMPLETE",
                "quantity": 1,
                "selling_price": "10000.00",
                "payment_method": "CASH",
                "gas_accessory_items": [
                    {"accessory": regulator.pk, "quantity": 1},
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(NewCylinderSale.objects.exists())
        self.assertEqual(
            GasAccessoryStock.objects.get(
                location=self.location,
                accessory=regulator,
            ).quantity,
            1,
        )
