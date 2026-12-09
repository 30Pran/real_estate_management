from io import BytesIO
from django.utils.timezone import localdate
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .models import Customer, Property, Agreement, Payment


def mask_aadhaar(value):
    return ('X' * 8 + value[-4:]) if value and len(value) >= 4 else ''


def customer_rows():
    return [[c.full_name, c.get_customer_type_display(), c.mobile, c.email, c.address,
             mask_aadhaar(c.aadhaar_number), c.pan_number, c.get_kyc_status_display(),
             localdate(c.created_at)]
            for c in Customer.objects.all()]


def property_rows():
    return [[p.title, p.get_property_type_display(), p.owner.full_name, p.city, p.address,
             p.area_sqft, p.expected_rent, p.expected_price, p.get_status_display()]
            for p in Property.objects.select_related('owner')]


def agreement_rows():
    rows = []
    for a in Agreement.objects.select_related('property', 'party_one', 'party_two'):
        rows.append([a.pk, a.get_agreement_type_display(), a.property.title,
                     a.party_one.full_name, a.party_two.full_name, a.start_date, a.end_date,
                     a.monthly_rent, a.security_deposit, a.sale_amount, a.brokerage_amount,
                     a.get_status_display()])
    return rows


def payment_rows():
    rows = []
    for p in Payment.objects.select_related('agreement__property', 'agreement__party_two', 'received_by'):
        rows.append([f'RCPT-{p.pk:05d}', p.payment_date, p.agreement_id, p.agreement.property.title,
                     p.agreement.party_two.full_name, p.get_payment_type_display(), p.amount,
                     p.get_mode_display(), p.reference_no, p.remarks,
                     p.received_by.username if p.received_by else ''])
    return rows


EXPORTS = {
    'customers': ('Customers',
                  ['Full Name', 'Type', 'Mobile', 'Email', 'Address', 'Aadhaar', 'PAN', 'KYC', 'Added On'],
                  customer_rows),
    'properties': ('Properties',
                   ['Title', 'Type', 'Owner', 'City', 'Address', 'Area (sq ft)', 'Expected Rent',
                    'Expected Price', 'Status'],
                   property_rows),
    'agreements': ('Agreements',
                   ['No.', 'Type', 'Property', 'Owner/Seller', 'Tenant/Buyer', 'Start', 'End',
                    'Monthly Rent', 'Deposit', 'Sale Amount', 'Brokerage', 'Status'],
                   agreement_rows),
    'payments': ('Payments',
                 ['Receipt', 'Date', 'Agreement', 'Property', 'Paid By', 'Type', 'Amount', 'Mode',
                  'Reference', 'Remarks', 'Received By'],
                 payment_rows),
}


def _fill_sheet(ws, headers, rows):
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='343A40')
        cell.alignment = Alignment(horizontal='center')
    for row in rows:
        ws.append(row)
    ws.freeze_panes = 'A2'
    for i, header in enumerate(headers, start=1):
        longest = max([len(str(header))] + [len(str(r[i - 1])) for r in rows if r[i - 1] is not None])
        ws.column_dimensions[get_column_letter(i)].width = min(longest + 2, 45)


def build_workbook(kind):
    """kind is 'customers', 'properties', 'agreements', 'payments' or 'all'."""
    wb = Workbook()
    wb.remove(wb.active)
    kinds = list(EXPORTS) if kind == 'all' else [kind]
    for k in kinds:
        title, headers, rows_fn = EXPORTS[k]
        _fill_sheet(wb.create_sheet(title), headers, rows_fn())
    buffer = BytesIO()
    wb.save(buffer)
    return buffer