"""Small client for the Supabase Auth (GoTrue) REST API.

Used for login, signup, password change and password reset when SUPABASE_URL
and SUPABASE_ANON_KEY are set in .env. Uses only the standard library.
"""
import json
from urllib import error, parse, request

from django.conf import settings

TIMEOUT_SECONDS = 15


class SupabaseAuthError(Exception):
    """A Supabase Auth call failed. The message is safe to show to users."""

    def __init__(self, message, code=""):
        super().__init__(message)
        self.code = code


def is_enabled():
    return bool(getattr(settings, "SUPABASE_AUTH_ENABLED", False))


def _friendly_message(status, code, raw):
    code = (code or "").lower()
    text = (raw or "").strip()
    low = text.lower()
    if "invalid_credentials" in code or "invalid login credentials" in low:
        return "The username/email or password is not correct."
    if "email_not_confirmed" in code or "email not confirmed" in low:
        return "Confirm your email address first. Check your inbox for the confirmation link."
    if "user_already_exists" in code or "already registered" in low:
        return "An account with this email already exists. Try logging in."
    if "weak_password" in code:
        return text or "Choose a stronger password."
    if "over_request_rate_limit" in code or "over_email_send_rate_limit" in code or status == 429:
        return "Too many attempts. Wait a few minutes and try again."
    if "otp_expired" in code or "invalid_grant" in code or status == 401:
        return "This link is not valid or it has expired. Request a new reset link."
    if status == 0:
        return "Could not reach the login service. Check your internet connection and try again."
    return text or "The login service returned an error. Try again."


def _url(path, query=None):
    url = f"{settings.SUPABASE_URL}/auth/v1{path}"
    if query:
        url = f"{url}?{parse.urlencode(query)}"
    return url


def _call(method, path, payload=None, access_token=None, query=None):
    base = getattr(settings, "SUPABASE_URL", "")
    api_key = getattr(settings, "SUPABASE_ANON_KEY", "")
    if not base or not api_key:
        raise SupabaseAuthError("Supabase Auth is not configured.")

    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"apikey": api_key, "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"

    req = request.Request(_url(path, query), data=data, headers=headers, method=method)
    try:
        with request.urlopen(req, timeout=TIMEOUT_SECONDS) as response:
            body = response.read().decode("utf-8", errors="replace")
    except error.HTTPError as exc:
        try:
            body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            body = ""
        try:
            info = json.loads(body) if body else {}
        except ValueError:
            info = {}
        if not isinstance(info, dict):
            info = {}
        code = str(info.get("error_code") or info.get("code") or info.get("error") or "")
        raw = str(info.get("msg") or info.get("error_description") or info.get("message") or "")
        raise SupabaseAuthError(_friendly_message(exc.code, code, raw), code=code) from None
    except error.URLError:
        raise SupabaseAuthError(_friendly_message(0, "", "")) from None
    except (TimeoutError, OSError):
        raise SupabaseAuthError(_friendly_message(0, "", "")) from None

    if not body:
        return {}
    try:
        result = json.loads(body)
    except ValueError:
        return {}
    return result if isinstance(result, dict) else {}


def sign_in(email, password):
    """Check an email and password. Returns tokens and the user object."""
    return _call("POST", "/token", {"email": email, "password": password}, query={"grant_type": "password"})


def get_user(access_token):
    """Read the Supabase Auth user for the given access token."""
    return _call("GET", "/user", access_token=access_token)


def oauth_authorize_url(provider, redirect_to):
    """Build the Supabase URL that starts an OAuth (e.g. Google) sign-in."""
    base = getattr(settings, "SUPABASE_URL", "")
    api_key = getattr(settings, "SUPABASE_ANON_KEY", "")
    if not base or not api_key:
        raise SupabaseAuthError("Supabase Auth is not configured.")
    query = parse.urlencode({"provider": provider, "redirect_to": redirect_to})
    return f"{base}/auth/v1/authorize?{query}"


def sign_up(email, password, data=None):
    """Create a user. When email confirmation is off the result has an access_token."""
    payload = {"email": email, "password": password}
    if data:
        payload["data"] = data
    return _call("POST", "/signup", payload)


def request_password_reset(email, redirect_to):
    """Ask Supabase to email a password reset link that leads back to this site."""
    return _call("POST", "/recover", {"email": email}, query={"redirect_to": redirect_to})


def update_password(access_token, new_password):
    """Set a new password using the user's access token (from login or a reset link)."""
    return _call("PUT", "/user", {"password": new_password}, access_token=access_token)


def ensure_user(email, password, data=None):
    """Create a Supabase Auth user, or sign in if it exists. Returns (uid, has_session)."""
    try:
        result = sign_up(email, password, data)
    except SupabaseAuthError as exc:
        if "already exists" in str(exc).lower():
            result = sign_in(email, password)
        else:
            raise
    user = result.get("user") if isinstance(result.get("user"), dict) else {}
    uid = user.get("id") or result.get("id")
    if not uid:
        raise SupabaseAuthError("Could not create the Supabase Auth user.")
    return str(uid), bool(result.get("access_token"))
