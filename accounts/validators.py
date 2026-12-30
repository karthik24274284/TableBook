"""Shared upload validators for images and documents."""
import os

from django.core.exceptions import ValidationError
from PIL import Image

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
MAX_IMAGE_SIZE = 3 * 1024 * 1024  # 3 MB


def validate_image(file):
    """Accept only real image files (checked with Pillow) up to 3 MB."""
    if not file:
        return
    name = getattr(file, "name", "") or ""
    ext = os.path.splitext(name)[1].lower()
    if ext not in IMAGE_EXTENSIONS:
        raise ValidationError("Unsupported image type. Use JPG, PNG, WEBP or GIF.")
    if file.size > MAX_IMAGE_SIZE:
        raise ValidationError("Image is too large. The maximum size is 3 MB.")
    try:
        image = Image.open(file)
        image.verify()
    except Exception as exc:  # Pillow raises many different errors
        raise ValidationError("This file is not a valid image.") from exc
    finally:
        try:
            file.seek(0)
        except Exception:
            pass
