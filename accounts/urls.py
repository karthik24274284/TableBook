from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from . import views
from .forms import StyledSetPasswordForm

app_name = "accounts"

urlpatterns = [
    path("register/", views.register_customer, name="register"),
    path("register/owner/", views.register_owner, name="register_owner"),
    path("login/", views.CustomerLoginView.as_view(), name="login"),
    path("oauth/google/login/", views.google_login, name="google_login"),
    path("oauth/google/callback/", views.google_callback, name="google_callback"),
    path("oauth/google/complete/", views.google_complete, name="google_complete"),
    path("logout/", views.UserLogoutView.as_view(), name="logout"),
    path("profile/", views.profile, name="profile"),
    path("password/change/", views.UserPasswordChangeView.as_view(), name="password_change"),
    path("dashboard/", views.dashboard_redirect, name="dashboard"),
    # Forgot password: works for customers, owners and admins (same account model).
    path("password-reset/", views.UserPasswordResetView.as_view(), name="password_reset"),
    path("password-reset/set/", views.password_reset_set, name="password_reset_set"),
    path(
        "password-reset/done/",
        auth_views.PasswordResetDoneView.as_view(template_name="accounts/password_reset_done.html"),
        name="password_reset_done",
    ),
    path(
        "password-reset/confirm/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="accounts/password_reset_confirm.html",
            form_class=StyledSetPasswordForm,
            success_url=reverse_lazy("accounts:password_reset_complete"),
        ),
        name="password_reset_confirm",
    ),
    path(
        "password-reset/complete/",
        auth_views.PasswordResetCompleteView.as_view(template_name="accounts/password_reset_complete.html"),
        name="password_reset_complete",
    ),
]
