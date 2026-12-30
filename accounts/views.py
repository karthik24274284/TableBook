"""Authentication, registration and profile views."""
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView, PasswordChangeView, PasswordResetView
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme

from notifications.services import notify, notify_admins

from . import supabase_auth
from .backends import TableBookAuthBackend
from .decorators import customer_required, owner_required
from .forms import (
    CustomerSignupForm,
    OwnerProfileForm,
    OwnerSignupWithBusinessForm,
    ProfileForm,
    StyledAuthForm,
    SupabasePasswordChangeForm,
    SupabaseSetPasswordForm,
)
from .models import CustomerProfile, User


CUSTOMER_LOGIN_ERROR = (
    "This login page is for customers only. Restaurant and dhaba owners must use the "
    "Hotel Management login."
)
OWNER_LOGIN_ERROR = (
    "This login page is for restaurant owners and administrators only. "
    "Customers must use the Customer login."
)


class CustomerLoginView(LoginView):
    """Customer login (username or email). Owners and admins are sent to the hotel login."""

    template_name = "accounts/login.html"
    authentication_form = StyledAuthForm
    redirect_authenticated_user = False

    def form_valid(self, form):
        user = form.get_user()
        if not user.is_customer:
            form.add_error(None, CUSTOMER_LOGIN_ERROR)
            return self.form_invalid(form)
        return super().form_valid(form)

    def get_success_url(self):
        url = self.get_redirect_url()
        # Owners can also log in here as customers, so go to the customer dashboard.
        return url or reverse("bookings:customer_dashboard")


class PartnerLoginView(LoginView):
    """Hotel management login for restaurant/dhaba owners and administrators."""

    template_name = "accounts/login_owner.html"
    authentication_form = StyledAuthForm
    redirect_authenticated_user = False

    def form_valid(self, form):
        user = form.get_user()
        if not (user.is_owner or user.is_admin_role):
            form.add_error(None, OWNER_LOGIN_ERROR)
            return self.form_invalid(form)
        return super().form_valid(form)

    def get_success_url(self):
        url = self.get_redirect_url()
        return url or self.request.user.dashboard_url()


class UserLogoutView(LogoutView):
    next_page = reverse_lazy("core:home")


class UserPasswordChangeView(PasswordChangeView):
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("accounts:dashboard")

    def get_form_class(self):
        if supabase_auth.is_enabled():
            return SupabasePasswordChangeForm
        return super().get_form_class()

    def form_valid(self, form):
        try:
            response = super().form_valid(form)
        except supabase_auth.SupabaseAuthError as exc:
            form.add_error(None, str(exc))
            return self.form_invalid(form)
        messages.success(self.request, "Your password was updated.")
        return response


class UserPasswordResetView(PasswordResetView):
    template_name = "accounts/password_reset_form.html"
    email_template_name = "accounts/password_reset_email.txt"
    subject_template_name = "accounts/password_reset_subject.txt"
    success_url = reverse_lazy("accounts:password_reset_done")
    service_error = "We could not send the reset email right now. Wait a few minutes and try again."

    def get_initial(self):
        initial = super().get_initial()
        user = self.request.user
        if user.is_authenticated and user.email:
            initial["email"] = user.email
        return initial

    def form_valid(self, form):
        if supabase_auth.is_enabled():
            email = form.cleaned_data["email"].strip().lower()
            if User.objects.filter(email__iexact=email).exists():
                redirect_to = self.request.build_absolute_uri(reverse("accounts:password_reset_set"))
                try:
                    supabase_auth.request_password_reset(email, redirect_to)
                except supabase_auth.SupabaseAuthError:
                    # The message is the same for every account, so it does not reveal which emails exist.
                    form.add_error(None, self.service_error)
                    return self.form_invalid(form)
            return redirect("accounts:password_reset_done")
        return super().form_valid(form)


def password_reset_set(request):
    """Page behind the Supabase reset email link. The token arrives in the URL hash."""
    if not supabase_auth.is_enabled():
        return redirect("accounts:password_reset")
    token = (request.POST.get("access_token") or "").strip()
    error = ""
    form = SupabaseSetPasswordForm(request.POST or None)
    if request.method == "POST":
        if not token:
            error = "This reset link is not valid. Request a new link."
        elif form.is_valid():
            try:
                supabase_auth.update_password(token, form.cleaned_data["new_password1"])
            except supabase_auth.SupabaseAuthError as exc:
                error = str(exc)
            else:
                return redirect("accounts:password_reset_complete")
    return render(
        request,
        "accounts/password_reset_set.html",
        {"form": form, "error": error, "access_token": token},
    )


def google_login(request):
    """Start a Google (Supabase OAuth) sign-in."""
    if not supabase_auth.is_enabled():
        messages.error(request, "Google sign-in is not available right now.")
        return redirect("accounts:login")
    redirect_to = request.build_absolute_uri(reverse("accounts:google_callback"))
    next_url = request.GET.get("next")
    if next_url and url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        request.session["google_next"] = next_url
    try:
        url = supabase_auth.oauth_authorize_url("google", redirect_to)
    except supabase_auth.SupabaseAuthError as exc:
        messages.error(request, str(exc))
        return redirect("accounts:login")
    return redirect(url)


def google_callback(request):
    """Landing page for the Supabase OAuth redirect. Reads the token from the URL hash."""
    return render(
        request,
        "accounts/oauth_callback.html",
        {"complete_url": reverse("accounts:google_complete")},
    )


def google_complete(request):
    """Finish Google sign-in using the access token posted from the callback page."""
    if request.method != "POST":
        return redirect("accounts:login")
    token = (request.POST.get("access_token") or "").strip()
    if not token:
        messages.error(request, "Google sign-in did not return a token. Try again.")
        return redirect("accounts:login")
    try:
        auth_user = supabase_auth.get_user(token)
    except supabase_auth.SupabaseAuthError as exc:
        messages.error(request, str(exc))
        return redirect("accounts:login")
    uid = auth_user.get("id")
    email = (auth_user.get("email") or "").strip().lower()
    if not uid or not email:
        messages.error(request, "Could not read your Google account. Try again.")
        return redirect("accounts:login")

    backend = TableBookAuthBackend()
    local = User.objects.filter(email__iexact=email).first()
    is_new = local is None and not User.objects.filter(supabase_uid=uid).exists()
    user = backend._link_or_create(local, auth_user, str(uid))
    if user is None or not backend.user_can_authenticate(user):
        messages.error(request, "This account is disabled. Contact support.")
        return redirect("accounts:login")
    user.backend = "accounts.backends.TableBookAuthBackend"
    login(request, user)
    if is_new:
        try:
            notify(user, "Welcome to TableBook", "Find restaurants and dhabas, and book your table in a few clicks.")
        except Exception:
            pass
    next_url = request.session.pop("google_next", None)
    if next_url and url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(next_url)
    return redirect(user.dashboard_url())


def register_customer(request):
    if request.user.is_authenticated:
        return redirect("accounts:dashboard")
    form = CustomerSignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            user = form.save()
        except supabase_auth.SupabaseAuthError as exc:
            form.add_error(None, str(exc))
        else:
            notify(user, "Welcome to TableBook", "Find restaurants and dhabas, and book your table in a few clicks.")
            if form.supabase_session:
                login(request, user)
                messages.success(request, "Welcome to TableBook! Your customer account is ready.")
                return redirect("bookings:customer_dashboard")
            messages.info(request, "We sent a confirmation link to your email. Open the link, then log in.")
            return redirect("accounts:login")
    return render(request, "accounts/register.html", {"form": form})


def register_owner(request):
    # A logged-in customer can add owner access with this form. No password is asked again.
    session_user = None
    if request.user.is_authenticated:
        if request.user.role != User.Roles.CUSTOMER:
            return redirect("accounts:dashboard")
        session_user = request.user
    form = OwnerSignupWithBusinessForm(request.POST or None, upgrade_user=session_user)
    if request.method == "POST" and form.is_valid():
        try:
            user = form.save()
        except supabase_auth.SupabaseAuthError as exc:
            form.add_error(None, str(exc))
        else:
            notify(
                user,
                "Business account submitted for verification",
                "An administrator will review your business details. You can add your restaurant after approval.",
            )
            notify_admins(
                "New owner application",
                f"{user.owner_profile.business_name} ({user.email}) is waiting for verification.",
                link=reverse_lazy("adminpanel:owners").__str__(),
            )
            if form.supabase_session:
                login(request, user)
                if session_user is not None:
                    messages.success(
                        request,
                        "Owner access was added to your account. Your business is now waiting for admin verification.",
                    )
                else:
                    messages.success(request, "Your business account was created. It is now waiting for admin verification.")
                return redirect("owner:dashboard")
            messages.info(request, "We sent a confirmation link to your email. Open the link, then log in.")
            return redirect("accounts:login")
    return render(request, "accounts/register_owner.html", {"form": form})


@login_required
def dashboard_redirect(request):
    return redirect(request.user.dashboard_url())


@customer_required
def profile(request):
    profile_obj, _ = CustomerProfile.objects.get_or_create(user=request.user)
    form = ProfileForm(request.POST or None, request.FILES or None, instance=profile_obj)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your profile was updated.")
        return redirect("accounts:profile")
    return render(request, "accounts/profile.html", {"form": form})


@owner_required
def owner_business_profile(request):
    """Owner edits business details. Rejected applications return to review."""
    owner = getattr(request.user, "owner_profile", None)
    if owner is None:
        raise PermissionDenied("Only restaurant owners can open this page.")
    form = OwnerProfileForm(request.POST or None, request.FILES or None, instance=owner)
    if request.method == "POST" and form.is_valid():
        owner = form.save()
        if owner.status == owner.Status.PENDING:
            messages.success(request, "Business details saved and submitted for verification.")
        else:
            messages.success(request, "Business details updated.")
        return redirect("owner:profile")
    return render(request, "owner/profile.html", {"form": form, "owner": owner})
