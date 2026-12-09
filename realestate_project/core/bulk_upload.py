from io import BytesIO
from openpyxl import Workbook, load_workbook

from .forms import CustomerForm
from .models import Customer
from .services import invalidate_customer_cache

HEADERS = ['Full Name', 'Type', 'Mobile', 'Email', 'Address', 'Aadhaar', 'PAN']
FIELDS = ['full_name', 'customer_type', 'mobile', 'email', 'address', 'aadhaar_number', 'pan_number']
TYPE_MAP = {label.lower(): code for code, label in Customer.TYPE_CHOICES}
MAX_ROWS = 1000


def _text(value):
    """Excel stores 9876543210 as a number: turn it back into clean text."""
    if value is None:
        return ''
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def template_workbook():
    wb = Workbook()
    ws = wb.active
    ws.title = 'Customers'
    ws.append(HEADERS)
    ws.append(['Amit Kulkarni', 'Owner', '9876543210', 'amit@example.com',
               'Baner, Pune', '', 'ABCDE1234F'])
    buffer = BytesIO()
    wb.save(buffer)
    return buffer


def import_customers(file, user):
    """Validate each row with CustomerForm; create the valid ones in one bulk insert."""
    wb = load_workbook(file, read_only=True, data_only=True)
    try:
        rows = wb.active.iter_rows(values_only=True)
        header = next(rows, None)
        found = [_text(h).lower() for h in (header or [])[:7]]
        if found != [h.lower() for h in HEADERS]:
            raise ValueError('The first row must be exactly: ' + ', '.join(HEADERS))

        existing = set(Customer.objects.values_list('mobile', 'customer_type'))
        seen, to_create, errors, duplicates = set(), [], [], 0

        for number, row in enumerate(rows, start=2):
            if number - 1 > MAX_ROWS:
                errors.append((number, f'Row limit of {MAX_ROWS} reached; the rest was ignored.'))
                break
            values = [_text(v) for v in row[:7]]
            values += [''] * (7 - len(values))
            if not any(values):
                continue                      # blank line
            data = dict(zip(FIELDS, values))
            data['customer_type'] = TYPE_MAP.get(data['customer_type'].lower(), data['customer_type'])

            form = CustomerForm(data)
            if not form.is_valid():
                errors.append((number, '; '.join(
                    f"{name}: {' '.join(msgs)}" for name, msgs in form.errors.items())))
                continue
            key = (form.cleaned_data['mobile'], form.cleaned_data['customer_type'])
            if key in existing or key in seen:
                duplicates += 1
                continue
            seen.add(key)
            customer = form.save(commit=False)
            customer.created_by = user
            to_create.append(customer)

        Customer.objects.bulk_create(to_create)
        invalidate_customer_cache()           # bulk_create does not fire signals
        return {'created': len(to_create), 'duplicates': duplicates, 'errors': errors}
    finally:
        wb.close()