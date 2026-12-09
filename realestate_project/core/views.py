from datetime import date, timedelta
from zipfile import BadZipFile

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group
from django.db.models import Q, Sum, ProtectedError
from django.http import Http404, HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.template.loader import get_template
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST
from openpyxl.utils.exceptions import InvalidFileException
from xhtml2pdf import pisa

from .bulk_upload import import_customers, template_workbook
from .exports import EXPORTS, build_workbook
from .forms import CustomerForm, PropertyForm, AgreementForm, PaymentForm, BulkUploadForm, RegisterForm
from .models import Customer, Property, Agreement, Payment
from .permissions import ADMIN_GROUP, admin_required
from .services import (refresh_property_status, mark_expired_agreements,
                       send_renewal_reminders, get_customers)


@login_required
def dashboard(request):
    today = date.today()
    soon = today + timedelta(days=30)
    expiring = (Agreement.objects
                .filter(status='ACTIVE', agreement_type='LEAVE_LICENSE',
                        end_date__range=(today, soon))
                .select_related('property', 'party_one', 'party_two')
                .order_by('end_date'))
    month_total = (Payment.objects
                   .filter(payment_date__year=today.year, payment_date__month=today.month)
                   .aggregate(total=Sum('amount'))['total'] or 0)
    context = {
        'customer_count': Customer.objects.count(),
        'property_count': Property.objects.count(),
        'active_agreements': Agreement.objects.filter(status='ACTIVE').count(),
        'pending_kyc': Customer.objects.filter(kyc_status='PENDING').count(),
        'month_total': month_total,
        'expiring': expiring,
    }
    return render(request, 'dashboard.html', context)


@login_required
def customer_list(request):
    ctype = request.GET.get('type', '')
    if ctype not in dict(Customer.TYPE_CHOICES):
        ctype = ''
    customers, from_cache = get_customers(ctype)
    return render(request, 'customers/list.html', {
        'customers': customers,
        'from_cache': from_cache,
        'type_choices': Customer.TYPE_CHOICES,
        'selected_type': ctype,
    })

@login_required
def customer_add(request):
    form = CustomerForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        customer = form.save(commit=False)
        customer.created_by = request.user
        customer.save()
        messages.success(request, f'{customer.full_name} added.')
        return redirect('customer_list')
    return render(request, 'customers/form.html', {'form': form, 'title': 'Add Customer'})


@login_required
def customer_edit(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    form = CustomerForm(request.POST or None, instance=customer)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'{customer.full_name} updated.')
        return redirect('customer_list')
    return render(request, 'customers/form.html', {'form': form, 'title': 'Edit Customer'})


@admin_required
def customer_delete(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    if request.method == 'POST':
        try:
            customer.delete()
            messages.success(request, 'Customer deleted.')
        except ProtectedError:
            messages.error(request, 'Cannot delete: this customer is linked to a property or agreement.')
        return redirect('customer_list')
    return render(request, 'customers/confirm_delete.html', {'customer': customer})


@admin_required
@require_POST
def customer_kyc(request, pk, status):
    customer = get_object_or_404(Customer, pk=pk)
    if status in ('APPROVED', 'REJECTED'):
        customer.kyc_status = status
        customer.save(update_fields=['kyc_status'])
        messages.success(request, f'KYC {status.lower()} for {customer.full_name}.')
    return redirect('customer_list')

@login_required
def property_list(request):
    properties = Property.objects.select_related('owner')
    status = request.GET.get('status', '')
    if status in dict(Property.STATUS_CHOICES):
        properties = properties.filter(status=status)
    return render(request, 'properties/list.html', {
        'properties': properties,
        'status_choices': Property.STATUS_CHOICES,
        'selected_status': status,
    })


@login_required
def property_add(request):
    form = PropertyForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        prop = form.save()
        messages.success(request, f'{prop.title} added.')
        return redirect('property_list')
    return render(request, 'properties/form.html', {'form': form, 'title': 'Add Property'})


@login_required
def property_edit(request, pk):
    prop = get_object_or_404(Property, pk=pk)
    form = PropertyForm(request.POST or None, instance=prop)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'{prop.title} updated.')
        return redirect('property_list')
    return render(request, 'properties/form.html', {'form': form, 'title': 'Edit Property'})


@admin_required
def property_delete(request, pk):
    prop = get_object_or_404(Property, pk=pk)
    if request.method == 'POST':
        try:
            prop.delete()
            messages.success(request, 'Property deleted.')
        except ProtectedError:
            messages.error(request, 'Cannot delete: this property has agreements linked to it.')
        return redirect('property_list')
    return render(request, 'properties/confirm_delete.html', {'prop': prop})

@login_required
def agreement_list(request):
    agreements = Agreement.objects.select_related('property', 'party_one', 'party_two')
    status = request.GET.get('status', '')
    if status in dict(Agreement.STATUS_CHOICES):
        agreements = agreements.filter(status=status)
    return render(request, 'agreements/list.html', {
        'agreements': agreements,
        'status_choices': Agreement.STATUS_CHOICES,
        'selected_status': status,
    })


@login_required
def agreement_add(request):
    form = AgreementForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        agreement = form.save(commit=False)
        agreement.created_by = request.user
        agreement.save()
        refresh_property_status(agreement.property)
        messages.success(request, f'Agreement #{agreement.pk} created.')
        return redirect('agreement_list')
    return render(request, 'agreements/form.html', {'form': form, 'title': 'New Agreement'})


@login_required
def agreement_edit(request, pk):
    agreement = get_object_or_404(Agreement, pk=pk)
    old_property_id = agreement.property_id
    form = AgreementForm(request.POST or None, request.FILES or None, instance=agreement)
    if request.method == 'POST' and form.is_valid():
        agreement = form.save(commit=False)
        if 'end_date' in form.changed_data:
            agreement.reminder_sent = False      # new end date -> remind again
        agreement.save()
        refresh_property_status(agreement.property)
        if old_property_id != agreement.property_id:
            refresh_property_status(Property.objects.get(pk=old_property_id))
        messages.success(request, f'Agreement #{agreement.pk} updated.')
        return redirect('agreement_list')
    return render(request, 'agreements/form.html', {'form': form, 'title': f'Edit Agreement #{pk}'})


@admin_required
def agreement_delete(request, pk):
    agreement = get_object_or_404(Agreement, pk=pk)
    if request.method == 'POST':
        prop = agreement.property
        agreement.delete()
        refresh_property_status(prop)
        messages.success(request, 'Agreement deleted.')
        return redirect('agreement_list')
    return render(request, 'agreements/confirm_delete.html', {'agreement': agreement})

@login_required
def payment_list(request):
    payments = Payment.objects.select_related(
        'agreement__property', 'agreement__party_two', 'received_by')
    agreement_id = request.GET.get('agreement', '')
    ptype = request.GET.get('type', '')
    if agreement_id.isdigit():
        payments = payments.filter(agreement_id=agreement_id)
    if ptype in dict(Payment.TYPE_CHOICES):
        payments = payments.filter(payment_type=ptype)
    total = payments.aggregate(t=Sum('amount'))['t'] or 0
    return render(request, 'payments/list.html', {
        'payments': payments,
        'type_choices': Payment.TYPE_CHOICES,
        'selected_type': ptype,
        'agreement_id': agreement_id if agreement_id.isdigit() else '',
        'total': total,
    })


@login_required
def payment_add(request):
    initial = {}
    agreement_id = request.GET.get('agreement', '')
    if agreement_id.isdigit():
        initial['agreement'] = int(agreement_id)
    form = PaymentForm(request.POST or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        payment = form.save(commit=False)
        payment.received_by = request.user
        payment.save()
        messages.success(request, f'Payment of ₹{payment.amount} recorded.')
        return redirect('payment_list')
    return render(request, 'payments/form.html', {'form': form, 'title': 'Record Payment'})


@login_required
def payment_edit(request, pk):
    payment = get_object_or_404(Payment, pk=pk)
    form = PaymentForm(request.POST or None, instance=payment)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Payment updated.')
        return redirect('payment_list')
    return render(request, 'payments/form.html', {'form': form, 'title': f'Edit Payment #{pk}'})


@admin_required
def payment_delete(request, pk):
    payment = get_object_or_404(Payment, pk=pk)
    if request.method == 'POST':
        payment.delete()
        messages.success(request, 'Payment deleted.')
        return redirect('payment_list')
    return render(request, 'payments/confirm_delete.html', {'payment': payment})


@login_required
def payment_receipt(request, pk):
    payment = get_object_or_404(
        Payment.objects.select_related(
            'agreement__property', 'agreement__party_one',
            'agreement__party_two', 'received_by'),
        pk=pk)
    html = get_template('payments/receipt.html').render({'p': payment})
    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="receipt_{payment.pk:05d}.pdf"'
    result = pisa.CreatePDF(html, dest=response)
    if result.err:
        return HttpResponse('Could not generate the PDF receipt.', status=500)
    return response

@login_required
@require_POST
def run_reminders(request):
    expired = mark_expired_agreements()
    r = send_renewal_reminders()
    text = (f"{r['agreements']} agreement(s) reminded ({r['sent']} email(s)); "
            f"{expired} marked expired.")
    if r['no_email']:
        text += f" {r['no_email']} skipped: no email address on file."
    if r['failed']:
        text += f" {r['failed']} email(s) failed to send."
    messages.warning(request, text) if (r['no_email'] or r['failed']) else messages.success(request, text)
    return redirect('dashboard')


@login_required
@require_POST
def agreement_renew(request, pk):
    old = get_object_or_404(Agreement, pk=pk)
    if old.agreement_type != 'LEAVE_LICENSE' or old.status not in ('ACTIVE', 'EXPIRED'):
        messages.error(request, 'Only Active or Expired Leave & License agreements can be renewed.')
        return redirect('agreement_list')
    if Agreement.objects.filter(property=old.property, status='ACTIVE').exclude(pk=old.pk).exists():
        messages.error(request, 'This property already has another active agreement.')
        return redirect('agreement_list')

    old.status = 'RENEWED'
    old.save(update_fields=['status'])
    new = Agreement.objects.create(
        agreement_type='LEAVE_LICENSE',
        property=old.property,
        party_one=old.party_one,
        party_two=old.party_two,
        start_date=old.end_date + timedelta(days=1),
        monthly_rent=old.monthly_rent,
        security_deposit=old.security_deposit,
        status='ACTIVE',
        created_by=request.user,
    )
    refresh_property_status(old.property)
    messages.success(request,
        f'Renewed: new agreement #{new.pk} runs {new.start_date} to {new.end_date}. '
        f'Use Edit to change the rent or upload the signed PDF.')
    return redirect('agreement_list')

XLSX_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def render_pdf(template_name, context, filename):
    html = get_template(template_name).render(context)
    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="{filename}"'
    result = pisa.CreatePDF(html, dest=response)
    if result.err:
        return HttpResponse('Could not generate the PDF.', status=500)
    return response


def _date_param(request, name):
    try:
        return parse_date(request.GET.get(name, ''))
    except ValueError:
        return None


@login_required
def reports_home(request):
    return render(request, 'reports/index.html', {'status_choices': Agreement.STATUS_CHOICES})


@login_required
def export_excel(request, kind):
    if kind != 'all' and kind not in EXPORTS:
        raise Http404
    buffer = build_workbook(kind)
    response = HttpResponse(buffer.getvalue(), content_type=XLSX_TYPE)
    response['Content-Disposition'] = f'attachment; filename="{kind}_{date.today():%Y%m%d}.xlsx"'
    return response


@login_required
def report_agreements_pdf(request):
    agreements = Agreement.objects.select_related('property', 'party_one', 'party_two')
    status = request.GET.get('status', '')
    label = dict(Agreement.STATUS_CHOICES).get(status, 'All')
    if status in dict(Agreement.STATUS_CHOICES):
        agreements = agreements.filter(status=status)
    return render_pdf('reports/agreements_pdf.html',
                      {'agreements': agreements, 'status_label': label, 'generated': date.today()},
                      'agreements_report.pdf')


@login_required
def report_payments_pdf(request):
    payments = Payment.objects.select_related('agreement__property', 'agreement__party_two')
    start, end = _date_param(request, 'from'), _date_param(request, 'to')
    if start:
        payments = payments.filter(payment_date__gte=start)
    if end:
        payments = payments.filter(payment_date__lte=end)
    total = payments.aggregate(t=Sum('amount'))['t'] or 0
    labels = dict(Payment.TYPE_CHOICES)
    by_type = [(labels[row['payment_type']], row['total'])
               for row in payments.values('payment_type')
                                  .annotate(total=Sum('amount')).order_by('payment_type')]
    return render_pdf('reports/payments_pdf.html', {
        'payments': payments, 'total': total, 'by_type': by_type,
        'start': start, 'end': end, 'generated': date.today(),
    }, 'payments_report.pdf')


@login_required
def customer_upload(request):
    form = BulkUploadForm(request.POST or None, request.FILES or None)
    result = None
    if request.method == 'POST' and form.is_valid():
        try:
            result = import_customers(form.cleaned_data['file'], request.user)
            if result['created']:
                messages.success(request, f"{result['created']} customer(s) imported.")
        except ValueError as exc:
            form.add_error('file', str(exc))
        except (BadZipFile, InvalidFileException):
            form.add_error('file', 'This does not look like a valid .xlsx file.')
    return render(request, 'customers/upload.html', {'form': form, 'result': result})


@login_required
def customer_upload_template(request):
    response = HttpResponse(template_workbook().getvalue(), content_type=XLSX_TYPE)
    response['Content-Disposition'] = 'attachment; filename="customer_upload_template.xlsx"'
    return response


User = get_user_model()


def register(request):
    if not getattr(settings, 'ALLOW_REGISTRATION', True):
        raise Http404
    if request.user.is_authenticated:
        return redirect('dashboard')
    form = RegisterForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save(commit=False)
        user.is_active = False            # an admin must approve the account
        user.save()
        messages.success(request, 'Registration received. An administrator must approve your '
                                  'account before you can log in.')
        return redirect('login')
    return render(request, 'register.html', {'form': form})


@admin_required
def user_list(request):
    admin_ids = set(User.objects.filter(Q(is_superuser=True) | Q(groups__name=ADMIN_GROUP))
                    .values_list('pk', flat=True))
    rows = [{'u': u, 'is_admin': u.pk in admin_ids}
            for u in User.objects.order_by('is_active', 'username')]      # pending accounts first
    return render(request, 'users/list.html', {'rows': rows})


@admin_required
@require_POST
def user_action(request, pk, action):
    target = get_object_or_404(User, pk=pk)
    if target == request.user:
        messages.error(request, 'You cannot change your own account here.')
    elif target.is_superuser:
        messages.error(request, 'Superusers are managed in the Django admin.')
    else:
        group, _ = Group.objects.get_or_create(name=ADMIN_GROUP)
        if action == 'approve':
            target.is_active = True
            target.save(update_fields=['is_active'])
        elif action == 'deactivate':
            target.is_active = False
            target.save(update_fields=['is_active'])
        elif action == 'make_admin':
            target.groups.add(group)
        elif action == 'make_staff':
            target.groups.remove(group)
        else:
            raise Http404
        messages.success(request, f'{target.username}: {action.replace("_", " ")} done.')
    return redirect('user_list')
