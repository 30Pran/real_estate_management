import itertools
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from core.models import Customer, Property, Agreement, Payment, add_months
from core.services import refresh_property_status, invalidate_customer_cache


def lease_start_for(end_date):
    """Start date that gives this end date under the 11-month rule."""
    return add_months(end_date + timedelta(days=1), -11)


class Command(BaseCommand):
    help = 'Loads sample customers, properties, agreements and payments for demos.'

    def add_arguments(self, parser):
        parser.add_argument('--reset', action='store_true',
                            help='Delete existing customers, properties, agreements and payments first.')

    @transaction.atomic
    def handle(self, *args, **options):
        if Customer.objects.exists() or Property.objects.exists():
            if not options['reset']:
                self.stdout.write(self.style.WARNING(
                    'Data already exists. Run with --reset to wipe it and load the demo data.'))
                return
            Payment.objects.all().delete()
            Agreement.objects.all().delete()
            Property.objects.all().delete()
            Customer.objects.all().delete()

        today = date.today()
        admin = get_user_model().objects.filter(is_superuser=True).first()
        counter = itertools.count(1)

        def person(name, kind, mobile, kyc='APPROVED'):
            n = next(counter)
            return Customer.objects.create(
                full_name=name, customer_type=kind, mobile=mobile,
                email=name.lower().replace(' ', '.') + '@example.com',
                address='Pune, Maharashtra', pan_number=f'ABCPK{1000 + n}F',
                kyc_status=kyc, created_by=admin)

        def prop(owner, title, ptype, address, **extra):
            return Property.objects.create(owner=owner, title=title, property_type=ptype,
                                           address=address, city='Pune', **extra)

        def pay(agreement, ptype, amount, when, mode='UPI'):
            Payment.objects.create(agreement=agreement, payment_type=ptype, amount=amount,
                                   payment_date=when, mode=mode, received_by=admin)

        # People
        amit = person('Amit Kulkarni', 'OWNER', '9800000001')
        sunita = person('Sunita Deshmukh', 'OWNER', '9800000002')
        rajesh = person('Rajesh Patil', 'SELLER', '9800000003')
        neha = person('Neha Joshi', 'TENANT', '9800000004')
        vikram = person('Vikram Shah', 'TENANT', '9800000005')
        priya = person('Priya Nair', 'TENANT', '9800000006')
        sanjay = person('Sanjay More', 'BUYER', '9800000007')
        person('Karan Mehta', 'TENANT', '9800000008', kyc='PENDING')   # shows the KYC workflow

        # Properties
        baner = prop(amit, '2BHK Flat, Baner', 'FLAT', 'Baner Road', area_sqft=950, expected_rent=25000)
        wakad = prop(amit, '1BHK Flat, Wakad', 'FLAT', 'Wakad', area_sqft=600, expected_rent=18000)
        kothrud = prop(sunita, 'Shop, Kothrud', 'SHOP', 'Karve Road, Kothrud', area_sqft=400, expected_rent=40000)
        prop(sunita, 'Office, Hinjewadi', 'OFFICE', 'Phase 1, Hinjewadi', area_sqft=1200, expected_rent=60000)
        aundh = prop(rajesh, '3BHK Flat, Aundh', 'FLAT', 'Aundh', area_sqft=1400, expected_price=8500000)

        # 1) Active, ends in 10 days: shows up on the dashboard and gets a reminder
        end1 = today + timedelta(days=10)
        a1 = Agreement.objects.create(
            agreement_type='LEAVE_LICENSE', property=baner, party_one=amit, party_two=neha,
            start_date=lease_start_for(end1), end_date=end1, monthly_rent=25000,
            security_deposit=100000, brokerage_amount=25000, status='ACTIVE', created_by=admin)
        pay(a1, 'DEPOSIT', 100000, a1.start_date)
        pay(a1, 'BROKERAGE', 25000, a1.start_date, 'CASH')
        for days_ago in (62, 32, 2):
            pay(a1, 'RENT', 25000, today - timedelta(days=days_ago))

        # 2) Active, ends in 75 days: healthy
        end2 = today + timedelta(days=75)
        a2 = Agreement.objects.create(
            agreement_type='LEAVE_LICENSE', property=kothrud, party_one=sunita, party_two=vikram,
            start_date=lease_start_for(end2), end_date=end2, monthly_rent=40000,
            security_deposit=200000, brokerage_amount=40000, status='ACTIVE', created_by=admin)
        pay(a2, 'DEPOSIT', 200000, a2.start_date, 'BANK')
        pay(a2, 'BROKERAGE', 40000, a2.start_date)
        pay(a2, 'RENT', 40000, today - timedelta(days=5))

        # 3) Sale agreement with instalments
        a3 = Agreement.objects.create(
            agreement_type='SALE', property=aundh, party_one=rajesh, party_two=sanjay,
            start_date=today - timedelta(days=45), sale_amount=8500000,
            brokerage_amount=85000, status='ACTIVE', created_by=admin)
        pay(a3, 'SALE', 1000000, a3.start_date, 'CHEQUE')
        pay(a3, 'SALE', 3000000, today - timedelta(days=30), 'BANK')
        pay(a3, 'BROKERAGE', 85000, a3.start_date)

        # 4) Already expired: property is available again
        end4 = today - timedelta(days=20)
        a4 = Agreement.objects.create(
            agreement_type='LEAVE_LICENSE', property=wakad, party_one=amit, party_two=priya,
            start_date=lease_start_for(end4), end_date=end4, monthly_rent=18000,
            security_deposit=54000, brokerage_amount=18000, status='EXPIRED', created_by=admin)
        pay(a4, 'DEPOSIT', 54000, a4.start_date)
        pay(a4, 'RENT', 18000, end4 - timedelta(days=10))

        for p in Property.objects.all():
            refresh_property_status(p)
        invalidate_customer_cache()

        self.stdout.write(self.style.SUCCESS(
            f'Demo data loaded: {Customer.objects.count()} customers, {Property.objects.count()} properties, '
            f'{Agreement.objects.count()} agreements, {Payment.objects.count()} payments.'))