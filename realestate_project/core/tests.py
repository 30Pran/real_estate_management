from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from .forms import AgreementForm, PaymentForm
from .models import Customer, Property, Agreement, add_months
from .services import mark_expired_agreements, refresh_property_status, send_renewal_reminders


class AddMonthsTests(TestCase):
    def test_plain_addition(self):
        self.assertEqual(add_months(date(2026, 12, 1), 11), date(2027, 11, 1))

    def test_day_is_clamped_to_month_end(self):
        self.assertEqual(add_months(date(2026, 1, 31), 1), date(2026, 2, 28))

    def test_negative_months(self):
        self.assertEqual(add_months(date(2026, 3, 15), -5), date(2025, 10, 15))


class AgreementFlowTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = Customer.objects.create(
            full_name='Owner One', customer_type='OWNER', mobile='9000000001',
            email='owner@example.com', kyc_status='APPROVED')
        self.tenant = Customer.objects.create(
            full_name='Tenant One', customer_type='TENANT', mobile='9000000002',
            email='tenant@example.com', kyc_status='APPROVED')
        self.prop = Property.objects.create(
            owner=self.owner, title='Test Flat', property_type='FLAT', address='Pune')

    def make_agreement(self, **kwargs):
        data = dict(agreement_type='LEAVE_LICENSE', property=self.prop, party_one=self.owner,
                    party_two=self.tenant, start_date=date.today(), monthly_rent=10000)
        data.update(kwargs)
        return Agreement.objects.create(**data)

    def ending_in(self, days):
        end = date.today() + timedelta(days=days)
        return self.make_agreement(start_date=add_months(end + timedelta(days=1), -11), end_date=end)

    def test_end_date_is_11_months_minus_one_day(self):
        agreement = self.make_agreement(start_date=date(2026, 12, 1))
        self.assertEqual(agreement.end_date, date(2027, 10, 31))

    def test_expiry_marks_agreement_and_frees_property(self):
        agreement = self.make_agreement(start_date=date.today() - timedelta(days=400))
        refresh_property_status(self.prop)
        self.prop.refresh_from_db()
        self.assertEqual(self.prop.status, 'RENTED')

        self.assertEqual(mark_expired_agreements(), 1)
        agreement.refresh_from_db()
        self.prop.refresh_from_db()
        self.assertEqual(agreement.status, 'EXPIRED')
        self.assertEqual(self.prop.status, 'AVAILABLE')

    def test_reminder_is_sent_once_to_tenant_and_owner(self):
        self.ending_in(10)
        first = send_renewal_reminders()
        self.assertEqual((first['agreements'], first['sent']), (1, 2))
        self.assertEqual(len(mail.outbox), 2)

        second = send_renewal_reminders()
        self.assertEqual(second['agreements'], 0)
        self.assertEqual(len(mail.outbox), 2)

    def test_agreement_ending_later_is_not_reminded(self):
        self.ending_in(60)
        self.assertEqual(send_renewal_reminders()['agreements'], 0)
        self.assertEqual(len(mail.outbox), 0)

    def test_missing_emails_are_skipped(self):
        Customer.objects.update(email='')
        self.ending_in(10)
        result = send_renewal_reminders()
        self.assertEqual(result['no_email'], 1)
        self.assertEqual(len(mail.outbox), 0)

    def test_pending_kyc_customer_cannot_be_selected(self):
        pending = Customer.objects.create(
            full_name='Pending Tenant', customer_type='TENANT', mobile='9000000003')
        form = AgreementForm()
        self.assertNotIn(pending, form.fields['party_two'].queryset)
        self.assertIn(self.tenant, form.fields['party_two'].queryset)

    def test_brokerage_cannot_exceed_agreed_amount(self):
        agreement = self.make_agreement(brokerage_amount=5000)
        form = PaymentForm(data={
            'agreement': agreement.pk, 'payment_type': 'BROKERAGE', 'amount': '6000',
            'payment_date': date.today().isoformat(), 'mode': 'UPI'})
        self.assertFalse(form.is_valid())
        self.assertIn('amount', form.errors)


class AccessAndCacheTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_dashboard_requires_login(self):
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response['Location'])

    def test_customer_cache_is_cleared_when_a_customer_changes(self):
        get_user_model().objects.create_user('tester', password='pass12345')
        self.client.login(username='tester', password='pass12345')

        self.client.get(reverse('customer_list'))                       # warm the cache
        self.assertTrue(self.client.get(reverse('customer_list')).context['from_cache'])

        Customer.objects.create(full_name='New Person', customer_type='BUYER', mobile='9000000009')
        self.assertFalse(self.client.get(reverse('customer_list')).context['from_cache'])

class RolesAndRegistrationTests(TestCase):
    def setUp(self):
        from django.contrib.auth.models import Group
        from .permissions import ADMIN_GROUP
        cache.clear()
        User = get_user_model()
        self.admin = User.objects.create_user('boss', password='pass12345')
        self.admin.groups.add(Group.objects.get_or_create(name=ADMIN_GROUP)[0])
        self.staff = User.objects.create_user('clerk', password='pass12345')
        self.customer = Customer.objects.create(
            full_name='Some Buyer', customer_type='BUYER', mobile='9000000010')

    def signup(self, **overrides):
        data = {'username': 'newbie', 'first_name': 'New', 'last_name': 'Person',
                'email': 'newbie@example.com', 'password1': 'Tr1cky-Horse-Battery!',
                'password2': 'Tr1cky-Horse-Battery!'}
        data.update(overrides)
        return self.client.post(reverse('register'), data)

    def test_staff_cannot_delete_or_decide_kyc(self):
        self.client.login(username='clerk', password='pass12345')
        self.assertEqual(self.client.post(reverse('customer_delete', args=[self.customer.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('customer_kyc', args=[self.customer.pk, 'APPROVED'])).status_code, 403)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.kyc_status, 'PENDING')

    def test_staff_can_still_add_and_edit(self):
        self.client.login(username='clerk', password='pass12345')
        self.assertEqual(self.client.get(reverse('customer_add')).status_code, 200)
        self.assertEqual(self.client.get(reverse('customer_edit', args=[self.customer.pk])).status_code, 200)

    def test_admin_can_delete(self):
        self.client.login(username='boss', password='pass12345')
        self.client.post(reverse('customer_delete', args=[self.customer.pk]))
        self.assertFalse(Customer.objects.filter(pk=self.customer.pk).exists())

    def test_staff_cannot_open_user_management(self):
        self.client.login(username='clerk', password='pass12345')
        self.assertEqual(self.client.get(reverse('user_list')).status_code, 403)

    def test_registration_creates_inactive_account_that_cannot_log_in(self):
        self.signup()
        user = get_user_model().objects.get(username='newbie')
        self.assertFalse(user.is_active)
        self.assertFalse(self.client.login(username='newbie', password='Tr1cky-Horse-Battery!'))

    def test_admin_approves_registration(self):
        self.signup()
        newbie = get_user_model().objects.get(username='newbie')
        self.client.login(username='boss', password='pass12345')
        self.client.post(reverse('user_action', args=[newbie.pk, 'approve']))
        newbie.refresh_from_db()
        self.assertTrue(newbie.is_active)
        self.client.logout()
        self.assertTrue(self.client.login(username='newbie', password='Tr1cky-Horse-Battery!'))

    def test_staff_cannot_approve_users(self):
        self.signup()
        newbie = get_user_model().objects.get(username='newbie')
        self.client.login(username='clerk', password='pass12345')
        self.assertEqual(self.client.post(reverse('user_action', args=[newbie.pk, 'approve'])).status_code, 403)

    def test_duplicate_email_is_rejected(self):
        self.signup()
        self.signup(username='second')
        self.assertFalse(get_user_model().objects.filter(username='second').exists())

    def test_registration_can_be_switched_off(self):
        with self.settings(ALLOW_REGISTRATION=False):
            self.assertEqual(self.client.get(reverse('register')).status_code, 404)
