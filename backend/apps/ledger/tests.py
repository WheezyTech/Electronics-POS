from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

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
