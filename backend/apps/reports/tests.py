from decimal import Decimal

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.inventory.models import StockLocation
from apps.gas.models import (
    GasAccessorySale,
    GasBrand,
    GasCylinderSize,
    GasExchange,
    GasPayment,
    GasRefill,
    NewCylinderSale,
)
from apps.sales.models import (
    Sale,
    SalePayment,
    SaleRefundPayment,
    SaleReturn,
)


class DashboardRefundAccountingTests(APITestCase):
    def setUp(self):
        user_model = get_user_model()
        self.manager = user_model.objects.create_user(
            username="report-manager",
            email="report-manager@example.com",
            password="test-password",
            role="STORE_MANAGER",
        )
        self.cashier = user_model.objects.create_user(
            username="report-cashier",
            email="report-cashier@example.com",
            password="test-password",
            role="CASHIER",
        )
        self.location = StockLocation.objects.create(
            name="Report test store",
            code="REPORT-TEST",
        )
        self.completed_at = timezone.now()
        self.sale = Sale.objects.create(
            cashier=self.cashier,
            location=self.location,
            status=Sale.Status.COMPLETED,
            total_amount="100.00",
            completed_at=self.completed_at,
        )
        SalePayment.objects.create(
            sale=self.sale,
            payment_method=SalePayment.PaymentMethod.CASH,
            amount="100.00",
            received_by=self.cashier,
        )
        self.sale_return = SaleReturn.objects.create(
            sale=self.sale,
            reason=SaleReturn.Reason.DEFECTIVE,
            status=SaleReturn.Status.COMPLETED,
            refund_amount="30.00",
            processed_by=self.manager,
            completed_at=self.completed_at,
        )
        SaleRefundPayment.objects.create(
            sale_return=self.sale_return,
            amount="30.00",
            payment_method=SaleRefundPayment.PaymentMethod.MPESA,
            processed_by=self.manager,
        )

    def test_revenue_and_account_breakdown_are_netted_by_refunds(self):
        self.client.force_authenticate(user=self.manager)

        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["sales"]["gross_revenue"], "100.00")
        self.assertEqual(response.data["sales"]["refunds"], "30.00")
        self.assertEqual(response.data["sales"]["revenue"], "70.00")

        breakdown = {
            row["payment_method"]: row
            for row in response.data["payment_breakdown"]
        }
        self.assertEqual(breakdown["CASH"]["total"], "100.00")
        self.assertEqual(breakdown["MPESA"]["total"], "-30.00")
        self.assertEqual(
            response.data["daily_sales"][0]["revenue"],
            "70.00",
        )

    def test_completed_return_exposes_receipt_payment_details(self):
        self.client.force_authenticate(user=self.manager)

        response = self.client.get(
            reverse(
                "sale-returns-detail",
                args=[self.sale_return.id],
            )
        )

        self.assertEqual(response.status_code, 200)
        payment = response.data["refund_payments"][0]
        self.assertEqual(payment["payment_method"], "MPESA")
        self.assertEqual(payment["processed_by_name"], self.manager.username)

    def test_dashboard_separates_gas_and_electronics_payments_and_cashiers(self):
        brand = GasBrand.objects.create(name="Dashboard gas brand")
        size = GasCylinderSize.objects.create(
            name="Dashboard 6kg",
            weight_kg="6.00",
        )
        refill = GasRefill.objects.create(
            reference="DASH-REFILL-1",
            location=self.location,
            brand=brand,
            size=size,
            refill_price="80.00",
            total_amount="80.00",
            recorded_by=self.cashier,
            created_at=self.completed_at,
        )
        GasPayment.objects.create(
            gas_refill=refill,
            payment_method=GasPayment.PaymentMethod.MPESA,
            amount="80.00",
            received_by=self.cashier,
            created_at=self.completed_at,
        )
        exchange = GasExchange.objects.create(
            reference="DASH-EXCHANGE-1",
            location=self.location,
            brand=brand,
            size=size,
            customer_name="",
            refill_payment="20.00",
            recorded_by=self.cashier,
            created_at=self.completed_at,
        )
        GasPayment.objects.create(
            gas_exchange=exchange,
            payment_method=GasPayment.PaymentMethod.CASH,
            amount="20.00",
            received_by=self.cashier,
            created_at=self.completed_at,
        )
        GasRefill.objects.create(
            reference="DASH-REFILL-LEGACY",
            location=self.location,
            brand=brand,
            size=size,
            refill_price="50.00",
            total_amount="50.00",
            tax_amount="8.00",
            tax_included=False,
            payment_method="BANK",
            recorded_by=self.cashier,
            created_at=self.completed_at,
        )
        partially_paid_refill = GasRefill.objects.create(
            reference="DASH-REFILL-PARTIAL",
            location=self.location,
            brand=brand,
            size=size,
            refill_price="40.00",
            total_amount="40.00",
            recorded_by=self.cashier,
            created_at=self.completed_at,
        )
        GasPayment.objects.create(
            gas_refill=partially_paid_refill,
            payment_method=GasPayment.PaymentMethod.CASH,
            amount="10.00",
            received_by=self.cashier,
            created_at=self.completed_at,
        )
        GasExchange.objects.create(
            reference="DASH-EXCHANGE-UNRECORDED",
            location=self.location,
            brand=brand,
            size=size,
            customer_name="",
            refill_payment="5.00",
            recorded_by=self.cashier,
            created_at=self.completed_at,
        )
        GasAccessorySale.objects.create(
            reference="DASH-ACCESSORY-LEGACY",
            location=self.location,
            subtotal="12.00",
            payment_method="BANK",
            recorded_by=self.cashier,
            created_at=self.completed_at,
        )

        self.client.force_authenticate(user=self.manager)
        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 200)
        gas_breakdown = {
            row["payment_method"]: row
            for row in response.data["gas_payment_breakdown"]
        }
        self.assertEqual(gas_breakdown["CASH"]["collected"], "30.00")
        self.assertEqual(gas_breakdown["MPESA"]["collected"], "80.00")
        self.assertEqual(gas_breakdown["BANK"]["collected"], "70.00")
        self.assertEqual(gas_breakdown["Not recorded"]["collected"], "35.00")
        self.assertEqual(
            sum(
                Decimal(row["collected"])
                for row in response.data["gas_payment_breakdown"]
            ),
            Decimal("215.00"),
        )
        gas_cashier = response.data["gas_cashier_performance"][0]
        self.assertEqual(gas_cashier["cashier"], self.cashier.username)
        self.assertEqual(gas_cashier["transactions"], 5)
        self.assertEqual(gas_cashier["revenue"], "203.00")
        self.assertEqual(
            response.data["cashier_performance"][0]["cashier"],
            self.cashier.username,
        )


class SalesHistoryReportTests(APITestCase):
    def setUp(self):
        user_model = get_user_model()
        self.manager = user_model.objects.create_user(
            username="sales-report-manager",
            email="sales-report-manager@example.com",
            password="test-password",
            role="STORE_MANAGER",
        )
        self.cashier = user_model.objects.create_user(
            username="sales-report-cashier",
            email="sales-report-cashier@example.com",
            password="test-password",
            role="CASHIER",
        )
        self.location = StockLocation.objects.create(
            name="Sales report store",
            code="SALES-REPORT",
        )
        self.created_at = timezone.now()
        self.report_date = timezone.localdate(self.created_at).isoformat()

        sale = Sale.objects.create(
            cashier=self.cashier,
            location=self.location,
            customer_name="Do not include this name",
            status=Sale.Status.COMPLETED,
            total_amount="600.00",
            completed_at=self.created_at,
        )
        SalePayment.objects.create(
            sale=sale,
            payment_method=SalePayment.PaymentMethod.BANK,
            amount="400.00",
            received_by=self.cashier,
        )
        SalePayment.objects.create(
            sale=sale,
            payment_method=SalePayment.PaymentMethod.CASH,
            amount="200.00",
            received_by=self.cashier,
        )

        brand = GasBrand.objects.create(name="Report OLA")
        size = GasCylinderSize.objects.create(
            name="Small 6Kg",
            weight_kg="6.00",
        )
        refill = GasRefill.objects.create(
            reference="REPORT-REFILL-1",
            location=self.location,
            brand=brand,
            size=size,
            customer_name="Do not include this gas customer",
            refill_price="158.62",
            total_amount="158.62",
            recorded_by=self.cashier,
            created_at=self.created_at,
        )
        GasPayment.objects.create(
            gas_refill=refill,
            payment_method=GasPayment.PaymentMethod.CASH,
            amount="1000.00",
            received_by=self.cashier,
            created_at=self.created_at,
        )
        GasPayment.objects.create(
            gas_refill=refill,
            payment_method=GasPayment.PaymentMethod.BANK,
            bank_name="KCB",
            amount="150.00",
            received_by=self.cashier,
            created_at=self.created_at,
        )

    def test_sales_history_includes_both_sectors_and_omits_customer_names(self):
        self.client.force_authenticate(user=self.manager)

        response = self.client.get(
            reverse("sales-history-report"),
            {"date_from": self.report_date, "date_to": self.report_date},
        )

        self.assertEqual(response.status_code, 200)
        transactions = response.data["transactions"]
        self.assertEqual(len(transactions), 2)
        electronics = next(
            row for row in transactions if row["sector"] == "Electronics"
        )
        gas = next(row for row in transactions if row["sector"] == "Gas & LPG")
        self.assertEqual(electronics["amount"], "600.00")
        self.assertEqual(
            {payment["method"] for payment in electronics["payments"]},
            {"BANK", "CASH"},
        )
        self.assertEqual(gas["items"][0]["name"], "Report OLA Small 6Kg")
        self.assertEqual(
            {payment["method"] for payment in gas["payments"]},
            {"CASH", "BANK"},
        )
        self.assertEqual(
            next(
                payment["bank_name"]
                for payment in gas["payments"]
                if payment["method"] == "BANK"
            ),
            "KCB",
        )
        self.assertTrue(all("customer_name" not in row for row in transactions))
        self.assertNotIn(
            "Do not include this name",
            str(response.data),
        )

    def test_sales_history_rejects_invalid_date_filters(self):
        self.client.force_authenticate(user=self.manager)

        response = self.client.get(
            reverse("sales-history-report"),
            {"date_from": "not-a-date"},
        )

        self.assertEqual(response.status_code, 400)
