import calendar
import random
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from core.models import Customer, Property, Agreement, Payment, add_months
from core.services import refresh_property_status, invalidate_customer_cache


def lease_start_for(end_date):
    """Start date that gives this end date under the 11-month rule."""
    return add_months(end_date + timedelta(days=1), -11)


# All e-mail addresses use the reserved example.com / .org / .net domains, so even with real SMTP
# configured nothing can reach a stranger. Mobile, PAN and Aadhaar numbers are made up.
# key, name, type, mobile, email, PAN, Aadhaar, address, KYC status
PEOPLE = [
    ('amit', 'Amit Kulkarni', 'OWNER', '9823041876', 'amit.kulkarni@example.com',
     'AKLPK4172H', '486213907254', 'Bungalow 3, Rutuja Park, Model Colony, Pune 411016', 'APPROVED'),
    ('sunita', 'Sunita Deshmukh', 'OWNER', '9890267315', 'sunita.deshmukh@example.org',
     'BQRPD8305J', '732094158361', 'Row House 14, Gandhar Society, Karve Nagar, Pune 411052', 'APPROVED'),
    ('prakash', 'Prakash Bhosale', 'OWNER', '7385120964', '',
     'CDWPB2961M', '295480617732', 'Bungalow 7, Sahyadri Colony, Aundh, Pune 411007', 'APPROVED'),
    ('meenal', 'Meenal Gokhale', 'OWNER', '9422718603', 'meenal.gokhale@example.com',
     'ADHPG5748C', '618357029418', 'B-12, Vasant Vihar, Paud Road, Kothrud, Pune 411038', 'APPROVED'),
    ('rajesh', 'Rajesh Patil', 'SELLER', '9604853127', 'rajeshpatil72@example.org',
     'BNKPP6093R', '340862915076', 'Flat 4, Ganesh Krupa, Pimple Gurav, Pune 411061', 'APPROVED'),
    ('anjali', 'Anjali Phadke', 'SELLER', '9168402953', 'anjali.phadke@example.net',
     'AHVPP1827Q', '957126048339', 'A-3, Parijat Society, Sadashiv Peth, Pune 411030', 'APPROVED'),
    ('neha', 'Neha Joshi', 'TENANT', '8830976241', 'neha.joshi91@example.com',
     'DFTPJ3650L', '821506394720', 'Flat 12, Shivaji Nagar Housing Society, College Road, Nashik 422005', 'APPROVED'),
    ('vikram', 'Vikram Shah', 'TENANT', '9922035578', 'vikram.shah@example.org',
     'BXMPS7419K', '564091873254', 'Shop 9, Laxmi Road, Budhwar Peth, Pune 411002', 'APPROVED'),
    ('priya', 'Priya Nair', 'TENANT', '7767095410', 'priya.nair96@example.net',
     'EJYPN9284B', '703428169581', 'House 21, Ayyappa Nagar, Thrissur, Kerala 680001', 'APPROVED'),
    ('rohan', 'Rohan Gaikwad', 'TENANT', '8888143026', 'rohan.gaikwad@example.com',
     'CRSPG4036E', '238764150927', 'At Post Kagal, Tal. Kagal, Kolhapur 416216', 'APPROVED'),
    ('farhan', 'Farhan Sheikh', 'TENANT', '9356791480', 'farhan.sheikh@example.org',
     'AZPPS8152D', '679315842063', 'Flat 5, Noor Manzil, East Street, Camp, Pune 411001', 'APPROVED'),
    ('karan', 'Karan Mehta', 'TENANT', '9970318264', 'karan.mehta@example.net',
     'FGHPM2570N', '415870296314', 'Sector 14, Vashi, Navi Mumbai 400703', 'PENDING'),
    ('ishita', 'Ishita Verma', 'TENANT', '8767245093', 'ishita.verma@example.com',
     'BTCPV6718F', '892043617598', 'Vijay Nagar, Indore 452010', 'REJECTED'),
    ('sanjay', 'Sanjay More', 'BUYER', '9545632081', 'sanjay.more@example.com',
     'AMSPM3394A', '357218946025', 'Flat 31, Shubham Park, Warje, Pune 411058', 'APPROVED'),
    ('kavita', 'Kavita Jadhav', 'BUYER', '8180452769', 'kavita.jadhav@example.net',
     'CVLPJ5207G', '524693807142', 'Lane 5, Sinhagad Road, Vadgaon Budruk, Pune 411041', 'APPROVED'),
]

# key, owner, title, type, address, area (sq ft), expected rent, expected price
PROPERTIES = [
    ('baner', 'amit', '2BHK Flat - Shreeji Heights, Baner', 'FLAT',
     'Flat 502, Shreeji Heights, Baner Road, Baner, Pune 411045', 980, 28000, None),
    ('wakad', 'amit', '1BHK Flat - Park Avenue, Wakad', 'FLAT',
     'Flat 207, Park Avenue, Datta Mandir Road, Wakad, Pune 411057', 620, 16500, None),
    ('kothrud_shop', 'sunita', 'Shop - Karve Road, Kothrud', 'SHOP',
     'Shop 4, Gandhar Chambers, Karve Road, Kothrud, Pune 411038', 380, 42000, None),
    ('hinjewadi', 'sunita', 'Office - Commerce Zone, Hinjewadi', 'OFFICE',
     'Office 310, Commerce Zone, Phase 1, Hinjewadi, Pune 411057', 1150, 58000, None),
    ('aundh', 'prakash', '3BHK Flat - Sahyadri Heights, Aundh', 'FLAT',
     'Flat 1101, Sahyadri Heights, ITI Road, Aundh, Pune 411007', 1450, 45000, None),
    ('viman', 'meenal', '1RK Studio - Silver Oak, Viman Nagar', 'FLAT',
     'Flat 14, Silver Oak Apartments, Viman Nagar, Pune 411014', 380, 14000, None),
    ('plot', 'rajesh', 'Residential Plot - Pimple Saudagar', 'PLOT',
     'Plot 23, Sai Nagar, Pimple Saudagar, Pune 411027', 2400, None, 9600000),
    ('kalyani', 'anjali', '3BHK Flat - Lakeview Towers, Kalyani Nagar', 'FLAT',
     'Flat 902, Lakeview Towers, Kalyani Nagar, Pune 411006', 1380, None, 17800000),
    ('kothrud_sale', 'meenal', '2BHK Flat - Vasant Vihar, Kothrud (for sale)', 'FLAT',
     'Flat 6, Vasant Vihar, Paud Road, Kothrud, Pune 411038', 1020, None, 8900000),
]

assert len({row[3] for row in PEOPLE}) == len(PEOPLE), 'mobile numbers must be unique'


class Command(BaseCommand):
    help = 'Loads realistic sample customers, properties, agreements and payments for demos.'

    def add_arguments(self, parser):
        parser.add_argument('--reset', action='store_true',
                            help='Delete existing customers, properties, agreements and payments first.')
        parser.add_argument('--demo-email', metavar='ADDRESS',
                            help='Send the renewal-reminder demo to this address: it replaces the e-mail of '
                                 'the people on the two agreements that are about to expire.')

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
        rng = random.Random(2026)        # fixed seed: the same reference numbers on every run

        # ---------- people and properties ----------
        c = {}
        for key, name, kind, mobile, email, pan, aadhaar, address, kyc in PEOPLE:
            c[key] = Customer.objects.create(
                full_name=name, customer_type=kind, mobile=mobile, email=email, address=address,
                pan_number=pan, aadhaar_number=aadhaar, kyc_status=kyc, created_by=admin)

        p = {}
        for key, owner, title, ptype, address, area, rent, price in PROPERTIES:
            p[key] = Property.objects.create(
                owner=c[owner], title=title, property_type=ptype, address=address, city='Pune',
                area_sqft=area, expected_rent=rent, expected_price=price)

        # ---------- helpers ----------
        def reference(mode):
            if mode == 'UPI':
                return str(rng.randint(10 ** 11, 10 ** 12 - 1))          # 12-digit UPI ref
            if mode == 'BANK':
                return f'UTR{rng.randint(10 ** 11, 10 ** 12 - 1)}'
            if mode == 'CHEQUE':
                return str(rng.randint(100000, 999999))                  # cheque number
            return ''

        def pay(agreement, ptype, amount, when, mode, remarks=''):
            Payment.objects.create(
                agreement=agreement, payment_type=ptype, amount=amount, payment_date=when,
                mode=mode, reference_no=reference(mode), remarks=remarks, received_by=admin)

        def rent_run(agreement, day, mode):
            """First month paid at signing, then on `day` of each month (sometimes 1-2 days late),
            up to today or the end date. Only the last 12 months are recorded."""
            last = min(today, agreement.end_date)
            horizon = today - timedelta(days=365)
            dates = [agreement.start_date]
            year, month = agreement.start_date.year, agreement.start_date.month
            while True:
                month += 1
                if month > 12:
                    year, month = year + 1, 1
                due = date(year, month, min(day, calendar.monthrange(year, month)[1]))
                due += timedelta(days=rng.choice([0, 0, 0, 1, 2]))
                if due > last:
                    break
                dates.append(due)
            for d in dates[:11]:                 # an 11-month lease has 11 rent payments
                if d >= horizon:
                    pay(agreement, 'RENT', agreement.monthly_rent, d, mode, f'Rent for {d:%b %Y}')

        def lease(prop, owner, tenant, end, rent, deposit, brokerage, status='ACTIVE'):
            return Agreement.objects.create(
                agreement_type='LEAVE_LICENSE', property=p[prop], party_one=c[owner], party_two=c[tenant],
                start_date=lease_start_for(end), end_date=end, monthly_rent=rent,
                security_deposit=deposit, brokerage_amount=brokerage, status=status, created_by=admin)

        def deposit_and_brokerage(a, deposit_mode, brokerage_mode, brokerage_note='Brokerage - new agreement'):
            months = int(a.security_deposit // a.monthly_rent)
            pay(a, 'DEPOSIT', a.security_deposit, a.start_date, deposit_mode,
                f'Security deposit ({months} months rent)')
            pay(a, 'BROKERAGE', a.brokerage_amount, a.start_date, brokerage_mode, brokerage_note)

        # ---------- 1) Baner: Neha Joshi, renewed once; current term ends in 10 days ----------
        end1 = today + timedelta(days=10)
        prev = lease('baner', 'amit', 'neha', lease_start_for(end1) - timedelta(days=1),
                     26000, 140000, 26000, status='RENEWED')
        deposit_and_brokerage(prev, 'BANK', 'CASH')
        rent_run(prev, 5, 'UPI')

        a1 = lease('baner', 'amit', 'neha', end1, 28000, 140000, 14000)
        pay(a1, 'BROKERAGE', 14000, a1.start_date, 'UPI', 'Brokerage - renewal (half month)')
        rent_run(a1, 5, 'UPI')

        # ---------- 2) Kothrud shop: Vikram Shah, healthy (ends in 75 days) ----------
        a2 = lease('kothrud_shop', 'sunita', 'vikram', today + timedelta(days=75), 42000, 252000, 42000)
        deposit_and_brokerage(a2, 'CHEQUE', 'BANK')
        rent_run(a2, 1, 'BANK')

        # ---------- 3) Wakad: Priya Nair, ended 20 days ago (flat is available again) ----------
        a3 = lease('wakad', 'amit', 'priya', today - timedelta(days=20), 16500, 66000, 16500, status='EXPIRED')
        deposit_and_brokerage(a3, 'BANK', 'UPI')
        rent_run(a3, 3, 'UPI')

        # ---------- 4) Aundh: Farhan Sheikh, ends in 22 days (owner has no e-mail on file) ----------
        a4 = lease('aundh', 'prakash', 'farhan', today + timedelta(days=22), 45000, 180000, 45000)
        deposit_and_brokerage(a4, 'BANK', 'CASH')
        rent_run(a4, 3, 'UPI')

        # ---------- 5) Viman Nagar: Rohan Gaikwad, recent, ends in about 5 months ----------
        a5 = lease('viman', 'meenal', 'rohan', today + timedelta(days=160), 14000, 56000, 14000)
        deposit_and_brokerage(a5, 'BANK', 'UPI')
        rent_run(a5, 7, 'UPI')

        # ---------- 6) Plot sale, fully paid in three instalments; 1% brokerage ----------
        s1 = today - timedelta(days=100)
        a6 = Agreement.objects.create(
            agreement_type='SALE', property=p['plot'], party_one=c['rajesh'], party_two=c['kavita'],
            start_date=s1, sale_amount=9600000, brokerage_amount=96000, status='ACTIVE', created_by=admin)
        pay(a6, 'SALE', 500000, s1, 'CHEQUE', 'Token amount')
        pay(a6, 'SALE', 4000000, s1 + timedelta(days=35), 'BANK', 'Instalment 2 (RTGS)')
        pay(a6, 'SALE', 5100000, s1 + timedelta(days=80), 'BANK', 'Final payment at registration')
        pay(a6, 'BROKERAGE', 96000, s1 + timedelta(days=80), 'BANK', 'Brokerage (1%)')

        # ---------- 7) Flat sale in progress: instalments and brokerage still pending ----------
        s2 = today - timedelta(days=24)
        a7 = Agreement.objects.create(
            agreement_type='SALE', property=p['kalyani'], party_one=c['anjali'], party_two=c['sanjay'],
            start_date=s2, sale_amount=17800000, brokerage_amount=178000, status='ACTIVE', created_by=admin)
        pay(a7, 'SALE', 1000000, s2, 'CHEQUE', 'Token amount')
        pay(a7, 'SALE', 3500000, s2 + timedelta(days=12), 'BANK', 'Instalment 2 (RTGS)')
        pay(a7, 'BROKERAGE', 100000, s2 + timedelta(days=12), 'BANK', 'Brokerage - part payment')

        # ---------- optional: send the reminder demo to a real inbox ----------
        if options['demo_email']:
            for key in ('neha', 'amit', 'farhan', 'prakash'):
                Customer.objects.filter(pk=c[key].pk).update(email=options['demo_email'])

        for prop in Property.objects.all():
            refresh_property_status(prop)
        invalidate_customer_cache()

        self.stdout.write(self.style.SUCCESS(
            f'Demo data loaded: {Customer.objects.count()} customers, {Property.objects.count()} properties, '
            f'{Agreement.objects.count()} agreements, {Payment.objects.count()} payments.'))
        if options['demo_email']:
            self.stdout.write(f"Reminder e-mails for expiring agreements will go to {options['demo_email']}.")
