from django.urls import path
from . import views

urlpatterns = [
    path('register/', views.register, name='register'),
    path('users/', views.user_list, name='user_list'),
    path('users/<int:pk>/<str:action>/', views.user_action, name='user_action'),
    path('', views.dashboard, name='dashboard'),
    path('customers/', views.customer_list, name='customer_list'),
    path('customers/add/', views.customer_add, name='customer_add'),
    path('customers/<int:pk>/edit/', views.customer_edit, name='customer_edit'),
    path('customers/<int:pk>/delete/', views.customer_delete, name='customer_delete'),
    path('customers/<int:pk>/kyc/<str:status>/', views.customer_kyc, name='customer_kyc'),

    path('properties/', views.property_list, name='property_list'),
    path('properties/add/', views.property_add, name='property_add'),
    path('properties/<int:pk>/edit/', views.property_edit, name='property_edit'),
    path('properties/<int:pk>/delete/', views.property_delete, name='property_delete'),

    path('agreements/', views.agreement_list, name='agreement_list'),
    path('agreements/add/', views.agreement_add, name='agreement_add'),
    path('agreements/<int:pk>/edit/', views.agreement_edit, name='agreement_edit'),
    path('agreements/<int:pk>/delete/', views.agreement_delete, name='agreement_delete'),

    path('payments/', views.payment_list, name='payment_list'),
    path('payments/add/', views.payment_add, name='payment_add'),
    path('payments/<int:pk>/edit/', views.payment_edit, name='payment_edit'),
    path('payments/<int:pk>/delete/', views.payment_delete, name='payment_delete'),
    path('payments/<int:pk>/receipt/', views.payment_receipt, name='payment_receipt'),

    path('reminders/run/', views.run_reminders, name='run_reminders'),
    path('agreements/<int:pk>/renew/', views.agreement_renew, name='agreement_renew'),

    path('customers/upload/', views.customer_upload, name='customer_upload'),
    path('customers/upload/template/', views.customer_upload_template, name='customer_upload_template'),
    path('reports/', views.reports_home, name='reports'),
    path('reports/export/<str:kind>/', views.export_excel, name='export_excel'),
    path('reports/agreements-pdf/', views.report_agreements_pdf, name='report_agreements_pdf'),
    path('reports/payments-pdf/', views.report_payments_pdf, name='report_payments_pdf'),
]