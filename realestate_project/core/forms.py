import re
from django import forms
from .models import Customer, Property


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