# Real Estate Agreement & Client Management System

Mobile-responsive web app for real estate brokers and legal document writers: client directory
(Owners, Tenants, Buyers, Sellers) with KYC approval, property inventory, 11-month Leave & License
and Sale agreements, payment logging with PDF receipts, 30-day renewal email reminders, and
Excel/PDF reports. MCA-I mini project, SIOM Pune (SPPU).

## Tech stack
- Frontend: HTML5, CSS3, Bootstrap 5 (CDN), JavaScript
- Backend: Python 3.10+, Django 6.1
- Database: SQLite 3
- Libraries: openpyxl (Excel import/export), xhtml2pdf (PDF)

## Setup
```shell
python -m venv venv
venv\Scripts\activate          # Windows  (Mac/Linux: source venv/bin/activate)
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py seed_demo_data   # optional sample data
python manage.py runserver
```
Open http://127.0.0.1:8000/ and log in.

## Features
- Login/logout, dashboard with counts and agreements expiring in 30 days
- Customers: add/edit/delete, KYC approve/reject, instant search, bulk Excel upload, cached list
- Properties: CRUD, status (Available / Rented / Sold) updated automatically from agreements
- Agreements: Leave & License (end date auto = start + 11 months - 1 day) and Sale, PDF upload, renew
- Payments: rent, deposit, brokerage, sale instalments, PDF receipts
- Reports: Excel exports (customers, properties, agreements, payments), PDF reports

## Renewal reminders
```shell
python manage.py send_renewal_reminders
```
Marks ended agreements as Expired and emails the tenant and owner 30 days before the end date
(once per agreement). Emails print to the console by default; configure SMTP in `MAILERS` in
`realestate_project/settings.py` to send real mail.

## Tests
```shell
python manage.py test
```