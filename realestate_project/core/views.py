from datetime import date, timedelta
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Sum, ProtectedError
from django.http import HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.template.loader import get_template
from django.views.decorators.http import require_POST
from xhtml2pdf import pisa

from .forms import CustomerForm, PropertyForm, AgreementForm, PaymentForm
from .models import Customer, Property, Agreement, Payment
from .services import refresh_property_status, mark_expired_agreements, send_renewal_reminders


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
    customers = Customer.objects.all()
    ctype = request.GET.get('type', '')
    if ctype in dict(Customer.TYPE_CHOICES):
        customers = customers.filter(customer_type=ctype)
    return render(request, 'customers/list.html', {
        'customers': customers,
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


@login_required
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


@login_required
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


@login_required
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


@login_required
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


@login_required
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