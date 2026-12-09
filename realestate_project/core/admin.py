from django.contrib import admin
from .models import Customer, Property, Agreement, Payment


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ('full_name', 'customer_type', 'mobile', 'kyc_status', 'created_at')
    list_filter = ('customer_type', 'kyc_status')
    search_fields = ('full_name', 'mobile', 'email')


@admin.register(Property)
class PropertyAdmin(admin.ModelAdmin):
    list_display = ('title', 'property_type', 'city', 'owner', 'status')
    list_filter = ('property_type', 'status', 'city')
    search_fields = ('title', 'address')


@admin.register(Agreement)
class AgreementAdmin(admin.ModelAdmin):
    list_display = ('id', 'property', 'agreement_type', 'party_one', 'party_two',
                    'start_date', 'end_date', 'status')
    list_filter = ('agreement_type', 'status')


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ('agreement', 'payment_type', 'amount', 'payment_date', 'mode')
    list_filter = ('payment_type', 'mode')