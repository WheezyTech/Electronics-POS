import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class LedgerEntry(models.Model):
    class Sector(models.TextChoices):
        ELECTRONICS = "ELECTRONICS", "Electronics"
        GAS_LPG = "GAS_LPG", "Gas & LPG"

    class RecordType(models.TextChoices):
        DEBTOR = "DEBTOR", "Debtor"
        CREDITOR = "CREDITOR", "Creditor"

    sector = models.CharField(max_length=20, choices=Sector.choices, db_index=True)
    record_type = models.CharField(max_length=10, choices=RecordType.choices, db_index=True)
    invoice_number = models.CharField(
        max_length=40,
        unique=True,
        blank=True,
        editable=False,
    )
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

    def save(self, *args, **kwargs):
        if not self.invoice_number:
            day = timezone.now().strftime("%Y%m%d")
            self.invoice_number = f"INV-{day}-{uuid.uuid4().hex[:8].upper()}"
        super().save(*args, **kwargs)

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


class LedgerLine(models.Model):
    class ItemType(models.TextChoices):
        ELECTRONICS_PRODUCT = "ELECTRONICS_PRODUCT", "Electronics product"
        GAS_ACCESSORY = "GAS_ACCESSORY", "Gas & LPG accessory"
        FULL_CYLINDER = "FULL_CYLINDER", "Full gas cylinder"
        EMPTY_CYLINDER = "EMPTY_CYLINDER", "Empty gas cylinder"

    entry = models.ForeignKey(
        LedgerEntry,
        on_delete=models.CASCADE,
        related_name="items",
    )
    item_type = models.CharField(max_length=24, choices=ItemType.choices)
    inventory_item_id = models.PositiveBigIntegerField()
    item_name = models.CharField(max_length=200)
    sku = models.CharField(max_length=100, blank=True)
    location = models.ForeignKey(
        "inventory.StockLocation",
        on_delete=models.PROTECT,
        related_name="ledger_lines",
    )
    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))],
    )
    unit_price = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    line_total = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gt=0),
                name="ledger_line_quantity_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(unit_price__gt=0),
                name="ledger_line_price_positive",
            ),
        ]

    def __str__(self):
        return f"{self.item_name} x {self.quantity}"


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
