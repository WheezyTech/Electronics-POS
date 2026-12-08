from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.gas.models import GasAccessory, GasAccessoryStock
from apps.inventory.models import StockBalance, StockLocation
from apps.products.models import Category, Product, Unit

from .models import LedgerEntry, LedgerPayment


class LedgerAccessTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.electronics_cashier = user_model.objects.create_user(
            username="electronics-cashier",
            email="electronics-cashier@example.test",
            password="test-password",
            role="ELECTRONICS_CASHIER",
        )
        self.gas_cashier = user_model.objects.create_user(
            username="gas-cashier",
            email="gas-cashier@example.test",
            password="test-password",
            role="GAS_LPG_CASHIER",
        )
        self.manager = user_model.objects.create_user(
            username="store-manager",
            email="store-manager@example.test",
            password="test-password",
            role="STORE_MANAGER",
        )
        self.client = APIClient()
        self.electronics_record = LedgerEntry.objects.create(
            sector=LedgerEntry.Sector.ELECTRONICS,
            record_type=LedgerEntry.RecordType.DEBTOR,
            name="Electronics customer",
            amount=Decimal("1000.00"),
            created_by=self.electronics_cashier,
        )
        self.gas_record = LedgerEntry.objects.create(
            sector=LedgerEntry.Sector.GAS_LPG,
            record_type=LedgerEntry.RecordType.CREDITOR,
            name="Gas supplier",
            amount=Decimal("2500.00"),
            created_by=self.gas_cashier,
        )

    def test_cashier_can_only_list_and_create_their_own_sector(self):
        self.client.force_authenticate(user=self.electronics_cashier)

        response = self.client.get("/api/ledger/records/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [record["id"] for record in response.data],
            [self.electronics_record.id],
        )

        rejected = self.client.post(
            "/api/ledger/records/",
            {
                "sector": LedgerEntry.Sector.GAS_LPG,
                "record_type": LedgerEntry.RecordType.DEBTOR,
                "name": "Cross-sector attempt",
                "amount": "50.00",
            },
            format="json",
        )

        self.assertEqual(rejected.status_code, 400)
        self.assertFalse(
            LedgerEntry.objects.filter(name="Cross-sector attempt").exists()
        )

    def test_store_manager_can_view_and_create_for_both_sectors(self):
        self.client.force_authenticate(user=self.manager)

        response = self.client.get("/api/ledger/records/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)

        created = self.client.post(
            "/api/ledger/records/",
            {
                "sector": LedgerEntry.Sector.GAS_LPG,
                "record_type": LedgerEntry.RecordType.DEBTOR,
                "name": "Manager gas debtor",
                "amount": "750.00",
            },
            format="json",
        )

        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.data["sector"], LedgerEntry.Sector.GAS_LPG)

    def test_cashier_cannot_view_another_sectors_record_by_id(self):
        self.client.force_authenticate(user=self.electronics_cashier)

        response = self.client.get(
            f"/api/ledger/records/{self.gas_record.pk}/"
        )

        self.assertEqual(response.status_code, 404)

    def test_gas_cashier_sees_only_gas_lpg_records(self):
        self.client.force_authenticate(user=self.gas_cashier)

        response = self.client.get("/api/ledger/records/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [record["id"] for record in response.data],
            [self.gas_record.id],
        )

    def test_administrator_can_view_both_businesses(self):
        administrator = get_user_model().objects.create_user(
            username="ledger-admin",
            email="ledger-admin@example.test",
            password="test-password",
            role="ADMINISTRATOR",
        )
        self.client.force_authenticate(user=administrator)

        response = self.client.get("/api/ledger/records/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)


class LedgerPaymentTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.cashier = user_model.objects.create_user(
            username="ledger-cashier",
            email="ledger-cashier@example.test",
            password="test-password",
            role="GAS_LPG_CASHIER",
        )
        self.entry = LedgerEntry.objects.create(
            sector=LedgerEntry.Sector.GAS_LPG,
            record_type=LedgerEntry.RecordType.DEBTOR,
            name="LPG customer",
            amount=Decimal("900.00"),
            created_by=self.cashier,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.cashier)

    def test_payment_reduces_balance_and_excess_is_rejected(self):
        endpoint = f"/api/ledger/records/{self.entry.pk}/payments/"
        payment = self.client.post(
            endpoint,
            {
                "amount": "300.00",
                "payment_method": LedgerPayment.PaymentMethod.MPESA,
                "reference": "MPESA-1",
            },
            format="json",
        )

        self.assertEqual(payment.status_code, 201)
        record = self.client.get(f"/api/ledger/records/{self.entry.pk}/")
        self.assertEqual(record.data["amount_paid"], Decimal("300.00"))
        self.assertEqual(record.data["balance"], Decimal("600.00"))

        excessive_payment = self.client.post(
            endpoint,
            {
                "amount": "600.01",
                "payment_method": LedgerPayment.PaymentMethod.CASH,
            },
            format="json",
        )

        self.assertEqual(excessive_payment.status_code, 400)
        self.assertEqual(self.entry.payments.count(), 1)


class LedgerCatalogTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.electronics_cashier = user_model.objects.create_user(
            username="catalog-electronics",
            email="catalog-electronics@example.test",
            password="test-password",
            role="ELECTRONICS_CASHIER",
        )
        self.gas_cashier = user_model.objects.create_user(
            username="catalog-gas",
            email="catalog-gas@example.test",
            password="test-password",
            role="GAS_LPG_CASHIER",
        )
        self.location = StockLocation.objects.create(
            name="Ledger catalog store",
            code="LEDGER-CATALOG",
            is_default=True,
        )
        unit = Unit.objects.create(name="Piece", abbreviation="pc")
        electronics_category = Category.objects.create(name="Electronics catalog")
        self.product = Product.objects.create(
            name="Catalog charger",
            sku="CATALOG-CHARGER",
            category=electronics_category,
            unit=unit,
            cost_price="600.00",
            selling_price="1000.00",
        )
        StockBalance.objects.create(
            location=self.location,
            product=self.product,
            quantity_on_hand="5.000",
            quantity_reserved="1.000",
        )
        self.accessory = GasAccessory.objects.create(
            name="Catalog regulator",
            sku="CATALOG-REGULATOR",
            selling_price="800.00",
            cost_price="450.00",
        )
        GasAccessoryStock.objects.create(
            location=self.location,
            accessory=self.accessory,
            quantity=3,
        )
        self.client = APIClient()

    def test_electronics_cashier_catalog_is_stocked_electronics_only(self):
        self.client.force_authenticate(user=self.electronics_cashier)

        response = self.client.get(
            "/api/ledger/catalog/",
            {
                "sector": "ELECTRONICS",
                "record_type": "DEBTOR",
                "location": self.location.pk,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["name"], "Catalog charger")
        self.assertEqual(response.data[0]["available_quantity"], Decimal("4.000"))
        self.assertEqual(response.data[0]["unit_price"], Decimal("1000.00"))

    def test_gas_cashier_catalog_is_stocked_gas_and_lpg_only(self):
        self.client.force_authenticate(user=self.gas_cashier)

        response = self.client.get(
            "/api/ledger/catalog/",
            {
                "sector": "GAS_LPG",
                "record_type": "CREDITOR",
                "location": self.location.pk,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["name"], "Catalog regulator")
        self.assertEqual(response.data[0]["unit_price"], Decimal("450.00"))

    def test_itemized_debtor_creates_invoice_and_initial_balance(self):
        self.client.force_authenticate(user=self.electronics_cashier)

        response = self.client.post(
            "/api/ledger/records/",
            {
                "sector": "ELECTRONICS",
                "record_type": "DEBTOR",
                "name": "Credit customer",
                "items_input": [{
                    "item_type": "ELECTRONICS_PRODUCT",
                    "item_id": self.product.pk,
                    "location": self.location.pk,
                    "quantity": "2",
                    "unit_price": "1.00",
                }],
                "initial_payment": "500.00",
                "initial_payment_method": "CASH",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["amount"], "2000.00")
        self.assertEqual(response.data["amount_paid"], Decimal("500.00"))
        self.assertEqual(response.data["balance"], Decimal("1500.00"))
        self.assertTrue(response.data["invoice_number"].startswith("INV-"))
        self.assertEqual(response.data["items"][0]["unit_price"], "1000.00")
        self.assertEqual(StockBalance.objects.get(product=self.product).quantity_on_hand, Decimal("5.000"))

    def test_itemized_record_cannot_exceed_available_stock(self):
        self.client.force_authenticate(user=self.electronics_cashier)

        response = self.client.post(
            "/api/ledger/records/",
            {
                "sector": "ELECTRONICS",
                "record_type": "DEBTOR",
                "name": "Over-stock customer",
                "items_input": [{
                    "item_type": "ELECTRONICS_PRODUCT",
                    "item_id": self.product.pk,
                    "location": self.location.pk,
                    "quantity": "5",
                }],
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(LedgerEntry.objects.filter(name="Over-stock customer").exists())
