from django.core.management.base import BaseCommand
from core.services import mark_expired_agreements, send_renewal_reminders


class Command(BaseCommand):
    help = 'Marks ended agreements as Expired and emails renewal reminders (default: 30 days before end).'

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=30,
                            help='Remind this many days before the end date (default 30).')

    def handle(self, *args, **options):
        expired = mark_expired_agreements()
        r = send_renewal_reminders(options['days'])
        self.stdout.write(self.style.SUCCESS(
            f"{expired} agreement(s) marked expired. "
            f"{r['agreements']} agreement(s) reminded ({r['sent']} email(s)). "
            f"{r['no_email']} skipped (no email on file), {r['failed']} failed."
        ))