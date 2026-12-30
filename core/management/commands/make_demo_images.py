"""Draw branded placeholder cover images for the demo data (no internet needed).

Usage: python manage.py make_demo_images
The images are written to static/img/demo/ and then copied into MEDIA_ROOT
by `python manage.py seed_demo`.
"""
from pathlib import Path

from django.core.management.base import BaseCommand
from PIL import Image, ImageDraw, ImageFont

OUT_DIR = Path(__file__).resolve().parents[3] / "static" / "img" / "demo"

IMAGES = [
    # filename, size, top colour, bottom colour, title, subtitle
    ("hero.jpg", (1600, 900), (28, 25, 23), (154, 52, 18), "TableBook", "Find your table. Skip the wait."),
    ("rest-1.jpg", (1200, 800), (124, 45, 18), (234, 88, 12), "Saffron House", "Modern Indian dining"),
    ("rest-2.jpg", (1200, 800), (12, 74, 110), (14, 165, 233), "The Coastal Table", "Seafood & coastal flavours"),
    ("rest-3.jpg", (1200, 800), (76, 29, 149), (217, 119, 6), "Rooftop Tandoor", "Dinner under the stars"),
    ("dhaba-1.jpg", (1200, 800), (120, 53, 15), (245, 158, 11), "Sher-e-Punjab Dhaba", "Highway ke swaad"),
    ("dhaba-2.jpg", (1200, 800), (22, 101, 52), (250, 204, 21), "Charpai & Chai Dhaba", "Charpai, chai and thali"),
    ("dhaba-3.jpg", (1200, 800), (87, 83, 78), (180, 83, 9), "Village Tandoor Dhaba", "Rustic tandoor kitchen"),
]

FONT_CANDIDATES = {
    "title": [
        "C:/Windows/Fonts/georgiab.ttf", "C:/Windows/Fonts/arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
    ],
    "subtitle": [
        "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
    ],
}


def load_font(kind, size):
    for path in FONT_CANDIDATES[kind]:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def draw_image(filename, size, top, bottom, title, subtitle):
    width, height = size
    base = Image.new("RGB", size, top)
    draw = ImageDraw.Draw(base)
    for y in range(height):
        ratio = y / max(height - 1, 1)
        colour = tuple(int(top[i] + (bottom[i] - top[i]) * ratio) for i in range(3))
        draw.line([(0, y), (width, y)], fill=colour)

    # Soft decorative circles.
    overlay = Image.new("RGBA", size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    odraw.ellipse([width * 0.62, -height * 0.25, width * 1.15, height * 0.62], fill=(255, 255, 255, 22))
    odraw.ellipse([-width * 0.18, height * 0.55, width * 0.42, height * 1.3], fill=(0, 0, 0, 28))
    odraw.ellipse([width * 0.72, height * 0.55, width * 0.98, height * 0.98], fill=(255, 255, 255, 16))
    base = Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(base)

    # Plate + cutlery style ring.
    ring_r = int(min(width, height) * 0.17)
    cx, cy = int(width * 0.84), int(height * 0.32)
    for step in range(3):
        r = ring_r - step * 14
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 255, 255, 70), width=3)

    title_font = load_font("title", max(34, width // 18))
    sub_font = load_font("subtitle", max(16, width // 44))
    text_x = int(width * 0.08)
    text_y = int(height * 0.56)
    draw.text((text_x + 3, text_y + 3), title, font=title_font, fill=(0, 0, 0))
    draw.text((text_x, text_y), title, font=title_font, fill=(255, 255, 255))
    draw.text((text_x + 2, text_y + title_font.size + 18), subtitle, font=sub_font, fill=(255, 235, 215))
    draw.text((text_x + 2, int(height * 0.08)), "TABLEBOOK  ·  DEMO COVER", font=sub_font, fill=(255, 255, 255))

    # Subtle dark strip at the bottom for readability.
    shade = Image.new("RGBA", size, (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shade)
    sdraw.rectangle([0, int(height * 0.5), width, height], fill=(0, 0, 0, 70))
    base = Image.alpha_composite(base.convert("RGBA"), shade).convert("RGB")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    base.save(OUT_DIR / filename, "JPEG", quality=86)
    return OUT_DIR / filename


class Command(BaseCommand):
    help = "Create placeholder cover images in static/img/demo/ for the demo data."

    def handle(self, *args, **options):
        for spec in IMAGES:
            path = draw_image(*spec)
            self.stdout.write(f"Created {path}")
        self.stdout.write(self.style.SUCCESS(f"{len(IMAGES)} demo images are ready."))
