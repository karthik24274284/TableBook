"""Notification and email helpers used by all apps."""
import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db.models import Q

from .models import Notification

logger = logging.getLogger(__name__)


def notify(user, title, message="", link=""):
    if user is None:
        return None
    return Notification.objects.create(user=user, title=title, message=message, link=link)


def notify_admins(title, message="", link=""):
    from accounts.models import User

    admins = User.objects.filter(Q(role=User.Roles.ADMIN) | Q(is_superuser=True)).distinct()
    return [notify(admin, title, message, link) for admin in admins]


def send_email(subject, body, to_email):
    """Send a plain-text email. Errors are logged, never shown to the user."""
    if not to_email:
        return False
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [to_email], fail_silently=False)
        return True
    except Exception:  # SMTP down, bad credentials, etc.
        logger.exception("Email failed: %s", subject)
        return False
