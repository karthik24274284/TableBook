"""Create the demo accounts in Supabase Auth and link them to the local users.

Usage:
    python manage.py sync_demo_auth

Run this once after you enable Supabase Auth. It does not change any bookings,
restaurants or other data.
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from accounts import supabase_auth

DEMO_ACCOUNTS = [
    ("admin@tablebook.local", "Admin@12345"),
    ("priya@example.com", "Customer@123"),
    ("rahul@example.com", "Customer@123"),
    ("ananya@example.com", "Customer@123"),
    ("spice@tablebook.example", "Owner@12345"),
    ("dhaba@tablebook.example", "Owner@12345"),
    ("haveli@tablebook.example", "Owner@12345"),
    ("greenleaf@tablebook.example", "Owner@12345"),
    ("ap@tablebook.example", "Owner@12345"),
]


class Command(BaseCommand):
    help = "Create the demo accounts in Supabase Auth and link them to the local users."

    def handle(self, *args, **options):
        if not supabase_auth.is_enabled():
            self.stdout.write(
                self.style.WARNING(
                    "Supabase Auth is not enabled. Set SUPABASE_URL and SUPABASE_ANON_KEY in .env."
                )
            )
            return

        User = get_user_model()
        linked = 0
        failed = 0
        for email, password in DEMO_ACCOUNTS:
            user = User.objects.filter(email__iexact=email).first()
            if user is None:
                continue
            try:
                uid, has_session = supabase_auth.ensure_user(
                    email, password, {"username": user.username}
                )
            except supabase_auth.SupabaseAuthError as exc:
                failed += 1
                self.stderr.write(f"{email}: {exc}")
                continue
            User.objects.filter(pk=user.pk).update(supabase_uid=uid)
            linked += 1
            if not has_session:
                self.stdout.write(
                    self.style.WARNING(
                        f"{email}: created, but email confirmation is ON. "
                        "Turn it off in Supabase: Authentication > Sign In / Providers > Email."
                    )
                )

        self.stdout.write(
            self.style.SUCCESS(f"Supabase Auth demo accounts: {linked} linked, {failed} failed.")
        )
