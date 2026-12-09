from datetime import date, timedelta
from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail

from .models import Agreement, Customer

REMINDER_DAYS = 30


def refresh_property_status(prop):
    """Derive a property's status from its active agreements."""
    active = prop.agreements.filter(status='ACTIVE')
    if active.filter(agreement_type='SALE').exists():
        prop.status = 'SOLD'
    elif active.filter(agreement_type='LEAVE_LICENSE').exists():
        prop.status = 'RENTED'
    else:
        prop.status = 'AVAILABLE'
    prop.save(update_fields=['status'])


def mark_expired_agreements():
    """Active Leave & License agreements past their end date become Expired."""
    expired = (Agreement.objects
               .filter(status='ACTIVE', agreement_type='LEAVE_LICENSE', end_date__lt=date.today())
               .select_related('property'))
    count = 0
    for agreement in expired:
        agreement.status = 'EXPIRED'
        agreement.save(update_fields=['status'])
        refresh_property_status(agreement.property)
        count += 1
    return count


def _build_message(person, role, agreement, days_left):
    if role == 'tenant':
        intro = 'Your Leave & License agreement is due for renewal.'
    else:
        intro = 'The Leave & License agreement on your property is due for renewal.'
    subject = f'Renewal reminder: {agreement.property.title} ends in {days_left} day(s)'
    body = (
        f'Dear {person.full_name},\n\n'
        f'{intro}\n\n'
        f'Agreement no.: #{agreement.pk}\n'
        f'Property: {agreement.property.title}, {agreement.property.city}\n'
        f'Owner: {agreement.party_one.full_name}\n'
        f'Tenant: {agreement.party_two.full_name}\n'
        f'Ends on: {agreement.end_date:%d %b %Y} ({days_left} day(s) left)\n\n'
        f'Please contact your broker to renew the agreement before it expires.\n\n'
        f'Regards,\nReal Estate Agreement & Client Management System'
    )
    return subject, body


def send_renewal_reminders(days=REMINDER_DAYS):
    """Email tenant and owner for agreements ending within `days` days. One reminder per agreement."""
    today = date.today()
    due = (Agreement.objects
           .filter(status='ACTIVE', agreement_type='LEAVE_LICENSE', reminder_sent=False,
                   end_date__gte=today, end_date__lte=today + timedelta(days=days))
           .select_related('property', 'party_one', 'party_two'))

    result = {'agreements': 0, 'sent': 0, 'no_email': 0, 'failed': 0}
    for agreement in due:
        days_left = (agreement.end_date - today).days
        had_address = False
        delivered = 0
        for person, role in ((agreement.party_two, 'tenant'), (agreement.party_one, 'owner')):
            if not person.email:
                continue
            had_address = True
            subject, body = _build_message(person, role, agreement, days_left)
            try:
                send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [person.email])
                delivered += 1
            except OSError:          # SMTP / network problems
                result['failed'] += 1
        if not had_address:
            result['no_email'] += 1
        if delivered:
            agreement.reminder_sent = True
            agreement.save(update_fields=['reminder_sent'])
            result['agreements'] += 1
            result['sent'] += delivered
    return result

# ---------- Customer list cache (LocMemCache) ----------
CUSTOMER_CACHE_TTL = 300  # seconds


def _customer_key(ctype):
    return f'customers:{ctype or "all"}'


def get_customers(ctype=''):
    """Return (customers, from_cache). Cached per customer type for 5 minutes."""
    key = _customer_key(ctype)
    data = cache.get(key)
    if data is not None:
        return data, True
    qs = Customer.objects.all()
    if ctype:
        qs = qs.filter(customer_type=ctype)
    data = list(qs)
    cache.set(key, data, CUSTOMER_CACHE_TTL)
    return data, False


def invalidate_customer_cache():
    keys = [_customer_key('')] + [_customer_key(v) for v, _ in Customer.TYPE_CHOICES]
    cache.delete_many(keys)