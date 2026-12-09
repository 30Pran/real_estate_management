import re
from datetime import date
from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.core.files.uploadedfile import UploadedFile
from django.db.models import Q, Sum
from .models import Customer, Property, Agreement, Payment


class CustomerForm(forms.ModelForm):
    class Meta:
        model = Customer
        fields = ['full_name', 'customer_type', 'mobile', 'email',
                  'address', 'aadhaar_number', 'pan_number']
        widgets = {'address': forms.Textarea(attrs={'rows': 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = (
                'form-select' if isinstance(field.widget, forms.Select) else 'form-control'
            )

    def clean_mobile(self):
        mobile = self.cleaned_data['mobile'].strip()
        if not re.fullmatch(r'\d{10}', mobile):
            raise forms.ValidationError('Enter a 10-digit mobile number.')
        return mobile

    def clean_aadhaar_number(self):
        value = self.cleaned_data['aadhaar_number'].strip()
        if value and not re.fullmatch(r'\d{12}', value):
            raise forms.ValidationError('Aadhaar must be 12 digits.')
        return value

    def clean_pan_number(self):
        value = self.cleaned_data['pan_number'].strip().upper()
        if value and not re.fullmatch(r'[A-Z]{5}\d{4}[A-Z]', value):
            raise forms.ValidationError('PAN format should be ABCDE1234F.')
        return value
    
class PropertyForm(forms.ModelForm):
    class Meta:
        model = Property
        fields = ['owner', 'title', 'property_type', 'address', 'city',
                  'area_sqft', 'expected_rent', 'expected_price', 'status']
        widgets = {'address': forms.Textarea(attrs={'rows': 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['owner'].queryset = Customer.objects.filter(
            customer_type__in=['OWNER', 'SELLER'])
        for field in self.fields.values():
            field.widget.attrs['class'] = (
                'form-select' if isinstance(field.widget, forms.Select) else 'form-control'
            )

    def clean(self):
        cleaned = super().clean()
        for name in ('area_sqft', 'expected_rent', 'expected_price'):
            value = cleaned.get(name)
            if value is not None and value < 0:
                self.add_error(name, 'Value cannot be negative.')
        return cleaned

class AgreementForm(forms.ModelForm):
    class Meta:
        model = Agreement
        fields = ['agreement_type', 'property', 'party_one', 'party_two',
                  'start_date', 'end_date', 'monthly_rent', 'security_deposit',
                  'sale_amount', 'brokerage_amount', 'status', 'agreement_file']
        widgets = {
            'start_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'end_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        }
        labels = {
            'party_one': 'Owner / Seller',
            'party_two': 'Tenant / Buyer',
            'agreement_file': 'Signed agreement (PDF)',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        approved = Q(kyc_status='APPROVED')
        keep_p1 = Q(pk=self.instance.party_one_id) if self.instance.pk else Q(pk__in=[])
        keep_p2 = Q(pk=self.instance.party_two_id) if self.instance.pk else Q(pk__in=[])
        self.fields['party_one'].queryset = Customer.objects.filter(
            (approved & Q(customer_type__in=['OWNER', 'SELLER'])) | keep_p1)
        self.fields['party_two'].queryset = Customer.objects.filter(
            (approved & Q(customer_type__in=['TENANT', 'BUYER'])) | keep_p2)
        self.fields['end_date'].required = False
        self.fields['end_date'].help_text = 'Auto-filled as start + 11 months - 1 day for Leave & License.'
        for field in self.fields.values():
            field.widget.attrs['class'] = (
                'form-select' if isinstance(field.widget, forms.Select) else 'form-control'
            )

    def clean_agreement_file(self):
        f = self.cleaned_data.get('agreement_file')
        if isinstance(f, UploadedFile):          # only validate a new upload
            if not f.name.lower().endswith('.pdf'):
                raise forms.ValidationError('Only PDF files are allowed.')
            if f.size > 5 * 1024 * 1024:
                raise forms.ValidationError('File must be under 5 MB.')
        return f

    def clean(self):
        cleaned = super().clean()
        atype = cleaned.get('agreement_type')
        prop = cleaned.get('property')
        p1 = cleaned.get('party_one')
        start = cleaned.get('start_date')
        end = cleaned.get('end_date')

        if atype == 'LEAVE_LICENSE' and not cleaned.get('monthly_rent'):
            self.add_error('monthly_rent', 'Monthly rent is required for Leave & License.')
        if atype == 'SALE' and not cleaned.get('sale_amount'):
            self.add_error('sale_amount', 'Sale amount is required for a Sale agreement.')
        if start and end and end < start:
            self.add_error('end_date', 'End date cannot be before the start date.')
        if prop and p1 and prop.owner_id != p1.pk:
            self.add_error('party_one', 'This person is not the owner of the selected property.')
        if prop and cleaned.get('status') == 'ACTIVE':
            clash = Agreement.objects.filter(property=prop, status='ACTIVE').exclude(pk=self.instance.pk)
            if clash.exists():
                self.add_error('property', 'This property already has an active agreement.')
        return cleaned

class PaymentForm(forms.ModelForm):
    class Meta:
        model = Payment
        fields = ['agreement', 'payment_type', 'amount', 'payment_date',
                  'mode', 'reference_no', 'remarks']
        widgets = {
            'payment_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['agreement'].queryset = Agreement.objects.select_related('property')
        self.fields['payment_date'].initial = date.today()
        for field in self.fields.values():
            field.widget.attrs['class'] = (
                'form-select' if isinstance(field.widget, forms.Select) else 'form-control'
            )

    def clean(self):
        cleaned = super().clean()
        agreement = cleaned.get('agreement')
        ptype = cleaned.get('payment_type')
        amount = cleaned.get('amount')

        if amount is not None and amount <= 0:
            self.add_error('amount', 'Amount must be greater than zero.')

        if agreement and ptype:
            if ptype in ('RENT', 'DEPOSIT') and agreement.agreement_type != 'LEAVE_LICENSE':
                self.add_error('payment_type', 'Rent and deposit apply only to Leave & License agreements.')
            if ptype == 'SALE' and agreement.agreement_type != 'SALE':
                self.add_error('payment_type', 'Sale installments apply only to Sale agreements.')
            if ptype == 'BROKERAGE' and amount and agreement.brokerage_amount:
                already = (agreement.payments
                           .filter(payment_type='BROKERAGE')
                           .exclude(pk=self.instance.pk)
                           .aggregate(t=Sum('amount'))['t'] or 0)
                if already + amount > agreement.brokerage_amount:
                    self.add_error('amount',
                        f'Brokerage total would exceed the agreed ₹{agreement.brokerage_amount} '
                        f'(already paid ₹{already}).')
        return cleaned

class BulkUploadForm(forms.Form):
    file = forms.FileField(label='Excel file (.xlsx)')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['file'].widget.attrs['class'] = 'form-control'
        self.fields['file'].widget.attrs['accept'] = '.xlsx'

    def clean_file(self):
        f = self.cleaned_data['file']
        if not f.name.lower().endswith('.xlsx'):
            raise forms.ValidationError('Please upload an .xlsx file.')
        if f.size > 2 * 1024 * 1024:
            raise forms.ValidationError('File must be under 2 MB.')
        return f

class RegisterForm(UserCreationForm):
    first_name = forms.CharField(max_length=150, label='First name')
    last_name = forms.CharField(max_length=150, label='Last name')
    email = forms.EmailField()

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ('username', 'first_name', 'last_name', 'email')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'

    def clean_email(self):
        email = self.cleaned_data['email'].strip()
        if get_user_model().objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email
