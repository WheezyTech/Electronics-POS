from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class LedgerEntry(models.Model):
    class Sector(models.TextChoices):
        ELECTRONICS = "ELECTRONICS", "Electronics"
        GAS_LPG = "GAS_LPG", "Gas & LPG"

    class RecordType(models.TextChoices):
        DEBTOR = "DEBTOR", "Debtor"
        CREDITOR = "CREDITOR", "Creditor"

    sector = models.CharField(max_length=20, choices=Sector.choices, db_index=True)
    record_type = models.CharField(max_length=10, choices=RecordType.choices, db_index=True)
    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=30, blank=True)
    reference = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    due_date = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="ledger_entries",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["sector", "record_type", "created_at"])]

    @property
    def amount_paid(self):
        return sum(
            (payment.amount for payment in self.payments.all()),
            Decimal("0.00"),
        )

    @property
    def balance(self):
        return self.amount - self.amount_paid

    def __str__(self):
        return f"{self.get_record_type_display()}: {self.name}"


class LedgerPayment(models.Model):
    class PaymentMethod(models.TextChoices):
        CASH = "CASH", "Cash"
        MPESA = "MPESA", "M-Pesa"
        BANK = "BANK", "Bank transfer"
        OTHER = "OTHER", "Other"

    entry = models.ForeignKey(
        LedgerEntry,
        on_delete=models.PROTECT,
        related_name="payments",
    )
    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    payment_method = models.CharField(max_length=10, choices=PaymentMethod.choices)
    reference = models.CharField(max_length=100, blank=True)
    note = models.CharField(max_length=255, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="ledger_payments",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.entry} payment - {self.amount}"
