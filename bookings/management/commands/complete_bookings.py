"""Auto-complete confirmed bookings whose end time has passed.

Run it from cron / Task Scheduler, for example every hour:
    python manage.py complete_bookings
"""
from django.core.management.base import BaseCommand

from bookings.services import auto_complete_past_bookings


class Command(BaseCommand):
    help = "Mark past confirmed bookings as completed so customers can review them."

    def handle(self, *args, **options):
        count = auto_complete_past_bookings()
        self.stdout.write(self.style.SUCCESS(f"Completed {count} past booking(s)."))
