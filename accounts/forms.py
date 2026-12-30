"""Forms for signup, login and profile editing."""
from django import forms
from django.contrib.auth import authenticate, password_validation
from django.contrib.auth.forms import AuthenticationForm, SetPasswordForm, UserCreationForm

from core.forms_utils import style_form

from . import supabase_auth
from .models import CustomerProfile, RestaurantOwner, User
from .validators import validate_image


class BaseSignupForm(UserCreationForm):
    """Shared account fields, placeholders and Bootstrap styling for signup forms."""

    email = forms.EmailField(required=True)
    first_name = forms.CharField(max_length=60, required=False)
    last_name = forms.CharField(max_length=60, required=False)

    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "email", "phone"]

    # Set by owner signup when the email already has a customer account.
    upgrade_user = None

    def __init__(self, *args, upgrade_user=None, **kwargs):
        self.upgrade_user = upgrade_user
        # A logged-in customer already proved who they are, so no password check is needed.
        self.session_upgrade = upgrade_user is not None
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Username"
        self.fields["username"].help_text = "Letters, digits and @/./+/-/_ only."
        self.fields["username"].widget.attrs.update({
            "placeholder": "Choose a username", "autocomplete": "username", "autofocus": True,
        })
        self.fields["first_name"].widget.attrs.update({"placeholder": "e.g. Priya", "autocomplete": "given-name"})
        self.fields["last_name"].widget.attrs.update({"placeholder": "e.g. Sharma", "autocomplete": "family-name"})
        self.fields["email"].widget.attrs.update({"placeholder": "you@example.com", "autocomplete": "email"})
        self.fields["phone"].widget.attrs.update({"placeholder": "+91 98765 43210", "autocomplete": "tel", "inputmode": "tel"})
        self.fields["password1"].label = "Password"
        self.fields["password1"].help_text = "At least 8 characters. Use letters and at least one number or symbol."
        self.fields["password1"].widget.attrs.update({"placeholder": "Create a password", "autocomplete": "new-password"})
        self.fields["password2"].label = "Confirm password"
        self.fields["password2"].help_text = ""
        self.fields["password2"].widget.attrs.update({"placeholder": "Repeat your password", "autocomplete": "new-password"})
        if self.session_upgrade:
            self.initial.setdefault("username", upgrade_user.username)
            self.initial.setdefault("email", upgrade_user.email)
            self.initial.setdefault("first_name", upgrade_user.first_name)
            self.initial.setdefault("last_name", upgrade_user.last_name)
            self.initial.setdefault("phone", upgrade_user.phone)
            self.fields["email"].widget.attrs["readonly"] = "readonly"
            self.fields.pop("password1", None)
            self.fields.pop("password2", None)
        style_form(self)
        self.supabase_session = True

    def save(self, commit=True):
        if self.upgrade_user is not None:
            return self._save_upgrade(commit)
        if supabase_auth.is_enabled():
            return self._save_with_supabase(commit)
        return super().save(commit)

    def _save_upgrade(self, commit):
        """Add owner access to an existing customer account. The password must match."""
        user = self.upgrade_user
        email = self.cleaned_data["email"]
        if not self.session_upgrade:
            self._check_upgrade_password(user, email)
        user.username = self.cleaned_data["username"]
        user.email = email
        if self.cleaned_data.get("first_name"):
            user.first_name = self.cleaned_data["first_name"]
        if self.cleaned_data.get("last_name"):
            user.last_name = self.cleaned_data["last_name"]
        if self.cleaned_data.get("phone"):
            user.phone = self.cleaned_data["phone"]
        if commit:
            user.save()
        return user

    def _check_upgrade_password(self, user, email):
        password = self.cleaned_data["password1"]
        wrong_password = supabase_auth.SupabaseAuthError(
            "The password is not correct for this email. Enter the password of your customer account. "
            "If you created the customer account with Google, use Forgot password on the customer "
            "login page to set a password first."
        )
        if supabase_auth.is_enabled():
            try:
                session = supabase_auth.sign_in(email, password)
            except supabase_auth.SupabaseAuthError as exc:
                code = (exc.code or "").lower()
                if code in ("invalid_credentials", "invalid_grant") or "not correct" in str(exc).lower():
                    raise wrong_password from None
                # Rate limit, network and confirmation errors are shown as they are.
                raise
            auth_user = session.get("user") if isinstance(session.get("user"), dict) else {}
            uid = auth_user.get("id")
            if not uid or (user.supabase_uid and str(user.supabase_uid) != str(uid)):
                raise wrong_password
            user.supabase_uid = str(uid)
            self.supabase_session = bool(session.get("access_token"))
        else:
            if not user.check_password(password):
                raise wrong_password
            user.set_password(password)

    def _save_with_supabase(self, commit):
        """Create the Supabase Auth user, then a local user row without a local password."""
        result = supabase_auth.sign_up(
            self.cleaned_data["email"],
            self.cleaned_data["password1"],
            data={"username": self.cleaned_data["username"]},
        )
        auth_user = result.get("user") if isinstance(result.get("user"), dict) else {}
        uid = auth_user.get("id")
        if not uid:
            raise supabase_auth.SupabaseAuthError("Could not create the account. Try again.")
        user = User(
            username=self.cleaned_data["username"],
            email=self.cleaned_data["email"],
            first_name=self.cleaned_data.get("first_name", ""),
            last_name=self.cleaned_data.get("last_name", ""),
            phone=self.cleaned_data.get("phone", ""),
            role=User.Roles.CUSTOMER,
            supabase_uid=str(uid),
        )
        user.set_unusable_password()
        # No access token means Supabase wants the email confirmed first.
        self.supabase_session = bool(result.get("access_token"))
        if commit:
            user.save()
        return user

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email


class CustomerSignupForm(BaseSignupForm):
    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Roles.CUSTOMER
        user.email = self.cleaned_data["email"]
        if commit:
            user.save()
            CustomerProfile.objects.create(user=user)
        return user


class OwnerSignupForm(BaseSignupForm):
    def clean_email(self):
        if self.session_upgrade:
            # The logged-in email is fixed, so it always matches the Supabase Auth user.
            return self.upgrade_user.email
        email = self.cleaned_data["email"].strip().lower()
        existing = User.objects.filter(email__iexact=email).first()
        if existing is not None:
            if existing.role != User.Roles.CUSTOMER:
                raise forms.ValidationError(
                    "An account with this email already has owner or admin access. Log in instead."
                )
            # Same email as a customer account: add owner access after the password check.
            self.upgrade_user = existing
        return email

    def clean_username(self):
        username = self.cleaned_data["username"]
        clash = User.objects.filter(username__iexact=username).first()
        if clash is not None:
            email = (self.data.get("email") or "").strip().lower()
            can_take = self.upgrade_user is not None and clash.pk == self.upgrade_user.pk
            can_take = can_take or (
                clash.role == User.Roles.CUSTOMER and clash.email.lower() == email
            )
            if not can_take:
                raise forms.ValidationError("A user with that username already exists.")
        return username

    def validate_unique(self):
        # On upgrade the row already exists, so the usual "username exists" check would
        # clash with the account itself. clean_username already checks other accounts.
        if self.upgrade_user is not None:
            return
        super().validate_unique()

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Roles.OWNER
        user.email = self.cleaned_data["email"]
        if commit:
            user.save()
            # Owners can also book tables as customers, so they need a customer profile.
            CustomerProfile.objects.get_or_create(user=user)
        return user


class OwnerSignupWithBusinessForm(OwnerSignupForm):
    """Owner signup that also collects the business details in one step."""

    business_name = forms.CharField(max_length=150, label="Business name")
    contact_person = forms.CharField(max_length=120, label="Contact person")
    address = forms.CharField(max_length=255, label="Business address")
    city = forms.CharField(max_length=80)
    state = forms.CharField(max_length=80)
    pincode = forms.CharField(max_length=10, label="PIN code")

    def __init__(self, *args, upgrade_user=None, **kwargs):
        super().__init__(*args, upgrade_user=upgrade_user, **kwargs)
        self.fields["phone"].required = True
        self.fields["email"].widget.attrs.update({"placeholder": "you@email.com"})
        self.fields["business_name"].widget.attrs.update({"placeholder": "e.g. Spice Route Hospitality", "autocomplete": "organization"})
        self.fields["contact_person"].widget.attrs.update({"placeholder": "Owner or manager full name"})
        self.fields["address"].widget.attrs.update({"placeholder": "Street, building, landmark", "autocomplete": "street-address"})
        self.fields["city"].widget.attrs.update({"placeholder": "e.g. Jaipur", "autocomplete": "address-level2"})
        self.fields["state"].widget.attrs.update({"placeholder": "e.g. Rajasthan", "autocomplete": "address-level1"})
        self.fields["pincode"].widget.attrs.update({"placeholder": "e.g. 302001", "autocomplete": "postal-code", "inputmode": "numeric"})
        style_form(self)

    def save(self, commit=True):
        user = super().save(commit=commit)
        if commit:
            RestaurantOwner.objects.create(
                user=user,
                business_name=self.cleaned_data["business_name"],
                contact_person=self.cleaned_data["contact_person"],
                phone=user.phone or "0000000000",
                address=self.cleaned_data["address"],
                city=self.cleaned_data["city"],
                state=self.cleaned_data["state"],
                pincode=self.cleaned_data["pincode"],
            )
        return user


class StyledSetPasswordForm(SetPasswordForm):
    """Form used on the password-reset link page."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["new_password1"].label = "New password"
        self.fields["new_password1"].help_text = ""
        self.fields["new_password1"].widget.attrs.update({"placeholder": "New password", "autocomplete": "new-password", "autofocus": True})
        self.fields["new_password2"].label = "Confirm new password"
        self.fields["new_password2"].widget.attrs.update({"placeholder": "Repeat new password", "autocomplete": "new-password"})
        style_form(self)


class StyledAuthForm(AuthenticationForm):
    """Login form that accepts username or email address."""

    username = forms.CharField(label="Username or email", widget=forms.TextInput(attrs={"autofocus": True}))

    def clean_username(self):
        value = self.cleaned_data["username"].strip()
        if "@" in value:
            match = User.objects.filter(email__iexact=value).first()
            if match:
                return match.username
        return value

    def clean(self):
        username = self.cleaned_data.get("username")
        password = self.cleaned_data.get("password")
        if username is not None and password:
            self.user_cache = authenticate(self.request, username=username, password=password)
            if self.user_cache is None:
                # Supabase (or the backend) may have a clearer reason than the generic error.
                message = getattr(self.request, "_supabase_auth_error", "")
                if message:
                    raise forms.ValidationError(message, code="invalid_login")
                raise forms.ValidationError(
                    self.error_messages["invalid_login"],
                    code="invalid_login",
                    params={"username": self.username_field.verbose_name},
                )
            if not self.user_cache.is_active:
                raise forms.ValidationError(self.error_messages["inactive"], code="inactive")
        return self.cleaned_data


class ProfileForm(forms.ModelForm):
    """Customer profile: account details + profile details."""

    first_name = forms.CharField(max_length=60, required=False)
    last_name = forms.CharField(max_length=60, required=False)
    email = forms.EmailField(required=True)
    phone = forms.CharField(max_length=20, required=False, validators=[User._meta.get_field("phone").validators[0]])
    avatar = forms.ImageField(required=False, validators=[validate_image])

    class Meta:
        model = CustomerProfile
        fields = ["city", "area"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        user = self.instance.user
        self.fields["first_name"].initial = user.first_name
        self.fields["last_name"].initial = user.last_name
        self.fields["email"].initial = user.email
        self.fields["phone"].initial = user.phone
        self.fields["first_name"].widget.attrs.update({"placeholder": "e.g. Priya", "autocomplete": "given-name"})
        self.fields["last_name"].widget.attrs.update({"placeholder": "e.g. Sharma", "autocomplete": "family-name"})
        self.fields["email"].widget.attrs.update({"placeholder": "you@example.com", "autocomplete": "email"})
        self.fields["phone"].widget.attrs.update({"placeholder": "+91 98765 43210", "autocomplete": "tel", "inputmode": "tel"})
        self.fields["city"].widget.attrs.update({"placeholder": "e.g. Hyderabad", "autocomplete": "address-level2"})
        self.fields["area"].widget.attrs.update({"placeholder": "e.g. Banjara Hills", "autocomplete": "address-line2"})
        self.fields["avatar"].widget.attrs.update({"accept": "image/*"})
        style_form(self)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.user_id).exists():
            raise forms.ValidationError("This email is already used by another account.")
        return email

    def save(self, commit=True):
        profile = super().save(commit=False)
        user = profile.user
        user.first_name = self.cleaned_data["first_name"]
        user.last_name = self.cleaned_data["last_name"]
        user.email = self.cleaned_data["email"]
        user.phone = self.cleaned_data["phone"]
        if commit:
            user.save()
            profile.save()
        return profile


class OwnerProfileForm(forms.ModelForm):
    """Owner business details. Resubmitting after a rejection re-enters review."""

    first_name = forms.CharField(max_length=60, required=False)
    last_name = forms.CharField(max_length=60, required=False)
    email = forms.EmailField(required=True)

    class Meta:
        model = RestaurantOwner
        fields = [
            "business_name", "contact_person", "phone", "address", "city", "state",
            "pincode", "id_document",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        user = self.instance.user
        self.fields["first_name"].initial = user.first_name
        self.fields["last_name"].initial = user.last_name
        self.fields["email"].initial = user.email
        self.fields["first_name"].widget.attrs.update({"placeholder": "e.g. Priya", "autocomplete": "given-name"})
        self.fields["last_name"].widget.attrs.update({"placeholder": "e.g. Sharma", "autocomplete": "family-name"})
        self.fields["email"].widget.attrs.update({"placeholder": "you@example.com", "autocomplete": "email"})
        self.fields["phone"].widget.attrs.update({"placeholder": "+91 98765 43210", "autocomplete": "tel", "inputmode": "tel"})
        self.fields["pincode"].widget.attrs.update({"placeholder": "e.g. 500034", "autocomplete": "postal-code", "inputmode": "numeric"})
        self.fields["address"].widget.attrs.update({"placeholder": "Street, building, landmark", "autocomplete": "street-address"})
        self.fields["city"].widget.attrs.update({"placeholder": "e.g. Hyderabad", "autocomplete": "address-level2"})
        self.fields["state"].widget.attrs.update({"placeholder": "e.g. Telangana", "autocomplete": "address-level1"})
        self.fields["business_name"].widget.attrs.update({"placeholder": "e.g. Spice Route Hospitality", "autocomplete": "organization"})
        self.fields["contact_person"].widget.attrs.update({"placeholder": "Owner or manager full name"})
        self.fields["id_document"].widget.attrs.update({"accept": "image/*"})
        style_form(self)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.user_id).exists():
            raise forms.ValidationError("This email is already used by another account.")
        return email

    def save(self, commit=True):
        profile = super().save(commit=False)
        user = profile.user
        user.first_name = self.cleaned_data["first_name"]
        user.last_name = self.cleaned_data["last_name"]
        user.email = self.cleaned_data["email"]
        if profile.status == RestaurantOwner.Status.REJECTED:
            profile.status = RestaurantOwner.Status.PENDING
            profile.admin_note = ""
            profile.reviewed_at = None
        if commit:
            user.save()
            profile.save()
        return profile


class SupabasePasswordChangeForm(forms.Form):
    """Change password when Supabase Auth owns the password."""

    old_password = forms.CharField(
        label="Current password",
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password", "autofocus": True}),
    )
    new_password1 = forms.CharField(
        label="New password",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    new_password2 = forms.CharField(
        label="Confirm new password",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, user, *args, **kwargs):
        self.user = user
        self._access_token = ""
        super().__init__(*args, **kwargs)
        style_form(self)

    def clean(self):
        cleaned = super().clean()
        old_password = cleaned.get("old_password")
        password1 = cleaned.get("new_password1")
        password2 = cleaned.get("new_password2")
        new_password_ok = False
        if password1 and password2:
            if password1 != password2:
                self.add_error("new_password2", "The two new passwords do not match.")
            else:
                try:
                    password_validation.validate_password(password1, self.user)
                except forms.ValidationError as exc:
                    self.add_error("new_password1", exc)
                else:
                    new_password_ok = True
        if old_password and new_password_ok:
            if not self.user.email:
                self.add_error("old_password", "Your account has no email address.")
                return cleaned
            try:
                session = supabase_auth.sign_in(self.user.email, old_password)
            except supabase_auth.SupabaseAuthError as exc:
                if exc.code == "invalid_credentials":
                    self.add_error(
                        "old_password",
                        "Your current password is not correct. If you signed in with Google, "
                        "your account has no password yet. Use the link below to set one by email.",
                    )
                else:
                    self.add_error("old_password", str(exc))
                return cleaned
            token = session.get("access_token")
            if not token:
                self.add_error("old_password", "Could not verify your current password. Try again.")
                return cleaned
            self._access_token = token
        return cleaned

    def save(self):
        supabase_auth.update_password(self._access_token, self.cleaned_data["new_password1"])
        return self.user


class SupabaseSetPasswordForm(forms.Form):
    """Set a new password after opening the Supabase reset email link."""

    new_password1 = forms.CharField(
        label="New password",
        widget=forms.PasswordInput(
            attrs={"placeholder": "New password", "autocomplete": "new-password", "autofocus": True}
        ),
    )
    new_password2 = forms.CharField(
        label="Confirm new password",
        widget=forms.PasswordInput(
            attrs={"placeholder": "Repeat new password", "autocomplete": "new-password"}
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_form(self)

    def clean(self):
        cleaned = super().clean()
        password1 = cleaned.get("new_password1")
        password2 = cleaned.get("new_password2")
        if password1 and password2:
            if password1 != password2:
                self.add_error("new_password2", "The two passwords do not match.")
            else:
                try:
                    password_validation.validate_password(password1)
                except forms.ValidationError as exc:
                    self.add_error("new_password1", exc)
        return cleaned
