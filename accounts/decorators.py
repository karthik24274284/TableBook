"""Role-based access decorators.

There are two separate login pages:
* customer login  -> accounts:login   (customers, booking and profile pages)
* hotel management login -> owner:login (restaurant owners and administrators)
Anonymous visitors are sent to the login page that matches the page they opened.
"""
from functools import wraps

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def role_required(*roles, login_url=None):
    """Allow only logged-in users with one of the given roles."""

    def decorator(view_func):
        @login_required(login_url=login_url or settings.LOGIN_URL)
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            user = request.user
            if not (user.is_superuser or user.role in roles):
                raise PermissionDenied("You do not have permission to open this page.")
            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator


# Owners can also use the customer pages, so one account works for both roles.
customer_required = role_required("customer", "owner")
owner_required = role_required("owner", login_url="owner:login")
admin_required = role_required("admin", login_url="owner:login")


def approved_owner_required(view_func):
    """Owner must be logged in AND approved by an admin."""

    @login_required(login_url="owner:login")
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        user = request.user
        if not user.is_owner:
            raise PermissionDenied("Only restaurant owners can open this page.")
        profile = getattr(user, "owner_profile", None)
        if profile is None or not profile.is_approved:
            from django.contrib import messages
            from django.shortcuts import redirect

            messages.warning(request, "Your business account is not approved yet. Complete your profile and wait for admin verification.")
            return redirect("owner:dashboard")
        return view_func(request, *args, **kwargs)

    return wrapper
