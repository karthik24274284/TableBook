"""Authentication backend.

With Supabase Auth enabled (SUPABASE_URL + SUPABASE_ANON_KEY) the password is
checked by Supabase Auth, and the local User row keeps the role and profile.
Without those settings the same backend checks the local Django password.
"""
import re

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db import transaction

from . import supabase_auth
from .models import CustomerProfile, User

DJANGO_ADMIN_PREFIX = "/django-admin/"


def _unique_username(base):
    base = re.sub(r"[^a-zA-Z0-9_.@+-]", "", base or "")[:140] or "user"
    username = base
    counter = 1
    while User.objects.filter(username__iexact=username).exists():
        counter += 1
        username = f"{base}{counter}"
    return username


class TableBookAuthBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get(User.USERNAME_FIELD)
        if not username or password is None:
            return None
        username = str(username).strip()
        if not supabase_auth.is_enabled():
            return self._local_authenticate(username, password)
        return self._supabase_authenticate(request, username, password)

    def _local_authenticate(self, username, password):
        UserModel = get_user_model()
        try:
            user = UserModel._default_manager.get_by_natural_key(username)
        except UserModel.DoesNotExist:
            # Run the default password hasher once to reduce the timing difference.
            UserModel().set_password(password)
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None

    def _find_local(self, username):
        user = User.objects.filter(username__iexact=username).first()
        if user is None:
            user = User.objects.filter(email__iexact=username).first()
        return user

    def _supabase_authenticate(self, request, username, password):
        local = self._find_local(username)

        # A local superuser password is still accepted on the Django admin login page.
        in_django_admin = request is not None and request.path.startswith(DJANGO_ADMIN_PREFIX)
        if (
            local
            and local.is_superuser
            and local.has_usable_password()
            and in_django_admin
            and local.check_password(password)
        ):
            return local if self.user_can_authenticate(local) else None

        email = (local.email if local and local.email else username).strip()
        if "@" not in email:
            self._remember_error(request, "Enter your email address to log in.")
            return None

        try:
            session = supabase_auth.sign_in(email, password)
        except supabase_auth.SupabaseAuthError as exc:
            self._remember_error(request, str(exc))
            return None

        auth_user = session.get("user") if isinstance(session.get("user"), dict) else {}
        uid = auth_user.get("id")
        if not uid:
            self._remember_error(request, "The login service returned an error. Try again.")
            return None

        user = self._link_or_create(local, auth_user, str(uid))
        if user is None or not self.user_can_authenticate(user):
            self._remember_error(request, "This account is disabled. Contact support.")
            return None
        return user

    def _link_or_create(self, local, auth_user, uid):
        user = User.objects.filter(supabase_uid=uid).first()
        if user is not None:
            return user

        email = (auth_user.get("email") or "").strip().lower()
        if local is None and email:
            local = User.objects.filter(email__iexact=email).first()

        if local is None:
            if not email:
                return None
            new_user = User(
                username=_unique_username(email.split("@", 1)[0]),
                email=email,
                role=User.Roles.CUSTOMER,
                supabase_uid=uid,
            )
            new_user.set_unusable_password()
            with transaction.atomic():
                new_user.save()
                CustomerProfile.objects.create(user=new_user)
            return new_user

        if local.supabase_uid and str(local.supabase_uid) != uid:
            return None
        local.supabase_uid = uid
        local.save(update_fields=["supabase_uid"])
        return local

    @staticmethod
    def _remember_error(request, message):
        if request is not None:
            request._supabase_auth_error = message
