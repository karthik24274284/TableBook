"""Add one demo restaurant or dhaba for every city in Andhra Pradesh.

Usage:
    python manage.py seed_ap_cities

The command is safe to run again: a venue is only added when its name does not
exist yet. It creates (or reuses) the approved demo owner "apowner"
(password Owner@12345). Fresh setups get these venues from `seed_demo`, which
calls the same function.
"""
from decimal import Decimal
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import RestaurantOwner, User
from restaurants.models import (
    BusinessHours,
    Cuisine,
    DiningTable,
    MenuCategory,
    MenuItem,
    Restaurant,
    RestaurantImage,
)

DEMO_DIR = Path(__file__).resolve().parents[3] / "static" / "img" / "demo"

# (city, area, pincode, venue name, type, cover image)
AP_VENUES = [
    ("Visakhapatnam", "MVP Colony", "530017", "Coastal Spice Restaurant", "restaurant", "rest-1.jpg"),
    ("Vijayawada", "Benz Circle", "520010", "Krishna Ruchulu", "restaurant", "rest-2.jpg"),
    ("Guntur", "Brodipet", "522002", "Guntur Mirchi Kitchen", "restaurant", "rest-3.jpg"),
    ("Nellore", "Trunk Road", "524001", "Nellore Ruchulu Dhaba", "dhaba", "dhaba-1.jpg"),
    ("Kurnool", "Raj Vihar Centre", "518001", "Rayalaseema Spice", "restaurant", "rest-1.jpg"),
    ("Rajahmundry", "Danavaipeta", "533101", "Godavari Ruchulu", "restaurant", "rest-2.jpg"),
    ("Tirupati", "Renigunta Road", "517501", "Tirupati Tiffins & Meals", "restaurant", "rest-3.jpg"),
    ("Kadapa", "Madras Road", "516001", "Kadapa Spice Route", "restaurant", "rest-1.jpg"),
    ("Anantapur", "Kamala Nagar", "515001", "Anantapur Tiffin House", "dhaba", "dhaba-2.jpg"),
    ("Chittoor", "Bangalore Road", "517001", "Chittoor Ruchulu", "restaurant", "rest-2.jpg"),
    ("Eluru", "RR Peta", "534002", "Eluru Ruchulu", "restaurant", "rest-3.jpg"),
    ("Ongole", "Trunk Road", "523001", "Ongole Ruchulu Dhaba", "dhaba", "dhaba-3.jpg"),
    ("Machilipatnam", "Robertson Road", "521001", "Bandar Seafood Grill", "restaurant", "rest-1.jpg"),
    ("Srikakulam", "GNT Road", "532001", "Srikakulam Spice", "restaurant", "rest-2.jpg"),
    ("Vizianagaram", "MG Road", "535002", "Vizianagaram Tiffin Centre", "dhaba", "dhaba-1.jpg"),
    ("Kakinada", "Bhanugudi Junction", "533001", "Kakinada Spice Kitchen", "restaurant", "rest-3.jpg"),
    ("Bhimavaram", "Juvvalapalem Road", "534201", "Bhimavaram Ruchulu", "restaurant", "rest-1.jpg"),
    ("Amaravati", "Secretariat Road", "522020", "Amaravati Kitchen", "restaurant", "rest-2.jpg"),
    ("Puttaparthi", "Main Road, Prasanthi Nilayam", "515134", "Puttaparthi Pure Veg Tiffins", "restaurant", "rest-3.jpg"),
    ("Nandyal", "Srinivasa Nagar", "518501", "Nandyal Spice Dhaba", "dhaba", "dhaba-2.jpg"),
    ("Narasaraopet", "Bank Road", "522601", "Palnadu Ruchulu", "restaurant", "rest-1.jpg"),
    ("Bapatla", "GBC Road", "522101", "Bapatla Ruchulu", "dhaba", "dhaba-3.jpg"),
    ("Amalapuram", "College Road", "533201", "Konaseema Ruchulu", "restaurant", "rest-2.jpg"),
    ("Rayachoti", "Madras Road", "516269", "Annamayya Ruchulu", "dhaba", "dhaba-1.jpg"),
    ("Paderu", "Main Road", "531024", "Araku Ghat Dhaba", "dhaba", "dhaba-2.jpg"),
    ("Parvathipuram", "Main Road", "535501", "Parvathipuram Ruchulu", "restaurant", "rest-3.jpg"),
    ("Anakapalli", "Main Road", "531001", "Anakapalli Ruchulu", "restaurant", "rest-1.jpg"),
    ("Tenali", "Ganganamma Tank Road", "522201", "Tenali Ruchulu", "restaurant", "rest-2.jpg"),
    ("Mangalagiri", "Guntur Road", "522503", "Mangalagiri Tiffins", "dhaba", "dhaba-1.jpg"),
    ("Proddatur", "Mydukur Road", "516360", "Proddatur Ruchulu", "restaurant", "rest-3.jpg"),
    ("Hindupur", "Bangalore Road", "515201", "Hindupur Highway Dhaba", "dhaba", "dhaba-2.jpg"),
    ("Tadepalligudem", "Main Road", "534101", "Tadepalligudem Ruchulu", "restaurant", "rest-1.jpg"),
    ("Gudivada", "Vijayawada Road", "521301", "Gudivada Ruchulu", "dhaba", "dhaba-3.jpg"),
    ("Chirala", "Ramakrishnapuram", "523157", "Chirala Ruchulu", "restaurant", "rest-2.jpg"),
    ("Kavali", "Trunk Road", "524201", "Kavali Highway Dhaba", "dhaba", "dhaba-1.jpg"),
    ("Adoni", "RS Road", "518301", "Adoni Ruchulu", "restaurant", "rest-3.jpg"),
    ("Tadipatri", "Bellary Road", "515411", "Tadipatri Dhaba", "dhaba", "dhaba-2.jpg"),
    ("Dharmavaram", "Bangalore Road", "515671", "Dharmavaram Ruchulu", "restaurant", "rest-1.jpg"),
    ("Madanapalle", "Bangalore Road", "517325", "Madanapalle Ruchulu", "restaurant", "rest-2.jpg"),
    ("Srikalahasti", "Panagal Road", "517644", "Srikalahasti Tiffins", "restaurant", "rest-3.jpg"),
    ("Palakollu", "Main Road", "534260", "Palakollu Ruchulu", "dhaba", "dhaba-3.jpg"),
    ("Tanuku", "Velpur Road", "534211", "Tanuku Ruchulu", "restaurant", "rest-1.jpg"),
    ("Markapur", "Prakasam Road", "523316", "Markapur Dhaba", "dhaba", "dhaba-2.jpg"),
    ("Jammalamadugu", "Main Road", "516434", "Jammalamadugu Ruchulu", "restaurant", "rest-3.jpg"),
    ("Pulivendula", "Kadapa Road", "516390", "Pulivendula Ruchulu", "restaurant", "rest-2.jpg"),
]

RESTAURANT_MENU = {
    "Andhra Meals": [
        ("Andhra Veg Meals", 200, True, "Unlimited rice, sambar, rasam, two curries, curd and a sweet."),
        ("Gongura Chicken", 320, False, "Chicken cooked with tangy sorrel leaves and green chilli."),
        ("Royyala Iguru", 420, False, "Prawns tossed with onions, curry leaves and Guntur chilli."),
    ],
    "Tiffins": [
        ("Pesarattu with Allam Chutney", 90, True, "Green gram dosa served with ginger chutney."),
        ("Pulihora", 80, True, "Temple-style tamarind rice with peanuts."),
        ("Mysore Bonda", 60, True, "Soft fried dumplings with coconut chutney."),
    ],
    "Biryani": [
        ("Andhra Chicken Biryani", 320, False, "Spicy Vijayawada-style biryani with raita and mirchi ka salan."),
        ("Gongura Mutton Biryani", 420, False, "Mutton biryani layered with gongura paste."),
    ],
}

DHABA_MENU = {
    "Dhaba Specials": [
        ("Kodi Vepudu", 360, False, "Dry-roasted chicken with curry leaves and cracked pepper."),
        ("Natukodi Pulusu", 420, False, "Country chicken in a tangy tamarind gravy."),
        ("Ragi Sangati with Natu Kodi", 280, False, "Finger millet balls with spicy country chicken curry."),
    ],
    "Tiffins & Chai": [
        ("Pesarattu", 80, True, "Crisp green gram dosa with allam chutney."),
        ("Idli Sambar", 60, True, "Steamed rice cakes with hot sambar."),
        ("Filter Coffee", 40, True, "South Indian style filter kaapi."),
    ],
}

REQUIRED_CUISINES = ["Andhra", "South Indian", "Biryani", "Street Food", "Tiffins", "Desserts"]


def get_ap_owner():
    user = User.objects.filter(username="apowner").first()
    if user is None:
        user = User.objects.create_user(
            username="apowner", email="ap@tablebook.example", password="Owner@12345",
            first_name="Ravi", last_name="Teja", phone="+91 99000 55555", role=User.Roles.OWNER,
        )
    owner, _ = RestaurantOwner.objects.get_or_create(
        user=user,
        defaults=dict(
            business_name="Andhra Spice Group", contact_person="Ravi Teja", phone="+91 99000 55555",
            address="MG Road, Benz Circle", city="Vijayawada", state="Andhra Pradesh", pincode="520010",
            status=RestaurantOwner.Status.APPROVED, reviewed_at=timezone.now(),
        ),
    )
    return owner


def seed_ap_venues():
    """Create the Andhra Pradesh demo venues. Returns (added, skipped)."""
    owner = get_ap_owner()
    cuisines = {name: Cuisine.objects.get_or_create(name=name)[0] for name in REQUIRED_CUISINES}
    added = skipped = 0

    for index, (city, area, pincode, name, vtype, cover) in enumerate(AP_VENUES):
        if Restaurant.objects.filter(name=name).exists():
            skipped += 1
            continue
        is_dhaba = vtype == "dhaba"
        restaurant = Restaurant.objects.create(
            owner=owner, name=name, restaurant_type=vtype,
            description=(
                f"A local favourite in {city} for authentic Andhra flavours, fresh tiffins and hearty meals."
                if not is_dhaba else
                f"A relaxed {city} dhaba for spicy Andhra specials, dosas and filter coffee."
            ),
            address=f"{10 + index % 40}, {area}", area=area, city=city, state="Andhra Pradesh",
            pincode=pincode, phone=f"+91 98{800 + index:03d} {10000 + index * 37:05d}",
            email=f"hello{index + 1}@andhraspice.example",
            facilities=["parking", "outdoor", "family", "cards"] if is_dhaba else ["ac", "family", "cards", "wifi", "parking"],
            avg_cost_for_two=Decimal([450, 500, 550][index % 3] if is_dhaba else [800, 900, 1000][index % 3]),
            status=Restaurant.Status.APPROVED,
            slot_interval_minutes=60,
            booking_duration_minutes=120 if is_dhaba else 90,
            advance_booking_days=15 if is_dhaba else 30,
        )
        restaurant.cuisines.set([
            cuisines[c] for c in (["Andhra", "South Indian", "Street Food", "Tiffins"] if is_dhaba
                                  else ["Andhra", "South Indian", "Biryani", "Desserts"])
        ])

        cover_path = DEMO_DIR / cover
        if cover_path.exists():
            restaurant.cover_image.save(cover, ContentFile(cover_path.read_bytes()), save=True)
            RestaurantImage.objects.create(
                restaurant=restaurant, image=restaurant.cover_image.name, caption="Dining area and ambience",
            )

        open_time, close_time = ("08:00", "22:30") if is_dhaba else ("11:00", "23:00")
        for day in range(7):
            BusinessHours.objects.create(
                restaurant=restaurant, day_of_week=day, open_time=open_time, close_time=close_time, is_closed=False,
            )

        table_rows = (
            [("Charpai 1", 2, "outdoor"), ("Charpai 2", 4, "outdoor"), ("Family 1", 6, "indoor")]
            if is_dhaba else
            [("T1", 2, "indoor"), ("T2", 4, "indoor"), ("T3", 6, "indoor")]
        )
        for table_name, capacity, location in table_rows:
            DiningTable.objects.create(restaurant=restaurant, name=table_name, capacity=capacity, location=location)

        for order, (category_name, items) in enumerate((DHABA_MENU if is_dhaba else RESTAURANT_MENU).items()):
            category = MenuCategory.objects.create(restaurant=restaurant, name=category_name, display_order=order)
            for item_name, price, is_veg, desc in items:
                MenuItem.objects.create(category=category, name=item_name, price=Decimal(price), is_veg=is_veg, description=desc)
        added += 1

    return added, skipped


class Command(BaseCommand):
    help = "Add one demo restaurant or dhaba for every Andhra Pradesh city (safe to run again)."

    @transaction.atomic
    def handle(self, *args, **options):
        added, skipped = seed_ap_venues()
        self.stdout.write(self.style.SUCCESS(f"AP venues: {added} added, {skipped} skipped."))
