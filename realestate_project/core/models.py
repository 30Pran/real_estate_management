import builtins
import calendar
from datetime import date, timedelta
from django.conf import settings
from django.db import models


def add_months(d, months):
    """Add months to a date, clamping the day (e.g. 31 Jan + 1 month = 28/29 Feb)."""
    month_index = d.month - 1 + months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


class Customer(models.Model):
    TYPE_CHOICES = [
        ('OWNER', 'Owner'), ('TENANT', 'Tenant'),
        ('BUYER', 'Buyer'), ('SELLER', 'Seller'),
    ]
    KYC_CHOICES = [
        ('PENDING', 'Pending'), ('APPROVED', 'Approved'), ('REJECTED', 'Rejected'),
    ]

    full_name = models.CharField(max_length=150)
    customer_type = models.CharField(max_length=10, choices=TYPE_CHOICES)
    mobile = models.CharField(max_length=15)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    aadhaar_number = models.CharField(max_length=12, blank=True)
    pan_number = models.CharField(max_length=10, blank=True)
    kyc_status = models.CharField(max_length=10, choices=KYC_CHOICES, default='PENDING')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name='customers_created')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.full_name} ({self.get_customer_type_display()})"


class Property(models.Model):
    TYPE_CHOICES = [
        ('FLAT', 'Flat'), ('HOUSE', 'House / Bungalow'), ('SHOP', 'Shop'),
        ('OFFICE', 'Office'), ('PLOT', 'Plot / Land'),
    ]
    STATUS_CHOICES = [
        ('AVAILABLE', 'Available'), ('RENTED', 'Rented'), ('SOLD', 'Sold'),
    ]

    owner = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='properties')
    title = models.CharField(max_length=150)
    property_type = models.CharField(max_length=10, choices=TYPE_CHOICES)
    address = models.TextField()
    city = models.CharField(max_length=80, default='Pune')
    area_sqft = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    expected_rent = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    expected_price = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='AVAILABLE')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = 'Properties'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.title} - {self.city}"


class Agreement(models.Model):
    TYPE_CHOICES = [
        ('LEAVE_LICENSE', 'Leave & License (Rent)'), ('SALE', 'Sale Agreement'),
    ]
    STATUS_CHOICES = [
        ('ACTIVE', 'Active'), ('EXPIRED', 'Expired'),
        ('RENEWED', 'Renewed'), ('TERMINATED', 'Terminated'),
    ]

    agreement_type = models.CharField(max_length=15, choices=TYPE_CHOICES, default='LEAVE_LICENSE')
    property = models.ForeignKey(Property, on_delete=models.PROTECT, related_name='agreements')
    # Owner/Seller side and Tenant/Buyer side
    party_one = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='agreements_as_owner')
    party_two = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='agreements_as_tenant')
    start_date = models.DateField()
    end_date = models.DateField(blank=True, null=True)   # auto-filled for Leave & License
    monthly_rent = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    security_deposit = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    sale_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    brokerage_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='ACTIVE')
    agreement_file = models.FileField(upload_to='agreements/', blank=True, null=True)
    reminder_sent = models.BooleanField(default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                   null=True, blank=True, related_name='agreements_created')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        # 11-month Leave & License: end date = start + 11 months - 1 day
        if self.agreement_type == 'LEAVE_LICENSE' and self.start_date and not self.end_date:
            self.end_date = add_months(self.start_date, 11) - timedelta(days=1)
        super().save(*args, **kwargs)

    @builtins.property
    def days_left(self):
        if self.end_date:
            return (self.end_date - date.today()).days
        return None

    def __str__(self):
        return f"Agreement #{self.pk} - {self.property.title}"


class Payment(models.Model):
    TYPE_CHOICES = [
        ('RENT', 'Rent'), ('BROKERAGE', 'Brokerage'),
        ('DEPOSIT', 'Security Deposit'), ('SALE', 'Sale Installment'),
    ]
    MODE_CHOICES = [
        ('CASH', 'Cash'), ('UPI', 'UPI'), ('BANK', 'Bank Transfer'), ('CHEQUE', 'Cheque'),
    ]

    agreement = models.ForeignKey(Agreement, on_delete=models.CASCADE, related_name='payments')
    payment_type = models.CharField(max_length=10, choices=TYPE_CHOICES)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    payment_date = models.DateField()
    mode = models.CharField(max_length=10, choices=MODE_CHOICES, default='UPI')
    reference_no = models.CharField(max_length=60, blank=True)
    remarks = models.CharField(max_length=200, blank=True)
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                    null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-payment_date']

    def __str__(self):
        return f"{self.get_payment_type_display()} ₹{self.amount} ({self.payment_date})"