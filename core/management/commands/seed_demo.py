"""Seed realistic demo data: users, restaurants, dhabas, menus, tables, hours and bookings.

Usage:
    python manage.py make_demo_images   (once; creates placeholder cover images)
    python manage.py seed_demo          (only works on an empty database)
    python manage.py seed_demo --force  (flushes ALL data, then seeds)

Demo accounts (all passwords are shown at the end of the command output):
    admin / Admin@12345              - administrator
    priya / Customer@123             - customer
    rahul / Customer@123             - customer
    ananya / Customer@123            - customer
    spiceowner / Owner@12345         - approved owner (Saffron House, The Coastal Table, Saffron Express)
    dhabaowner / Owner@12345         - approved owner (Sher-e-Punjab Dhaba, Charpai & Chai Dhaba)
    haveliowner / Owner@12345        - approved owner (Rooftop Tandoor, Village Tandoor Dhaba)
    greenleaf / Owner@12345          - owner waiting for verification
"""
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import BaseCommand

from django.db import transaction
from django.utils import timezone

from core.management.commands.seed_ap_cities import seed_ap_venues

from accounts import supabase_auth
from accounts.models import CustomerProfile, RestaurantOwner, User
from bookings.models import Booking, generate_booking_id
from bookings.services import generate_slots
from notifications.models import Notification
from restaurants.models import (
    BusinessHours,
    Cuisine,
    DiningTable,
    Favourite,
    MenuCategory,
    MenuItem,
    Restaurant,
    RestaurantImage,
    TableBlock,
)
from reviews.models import Complaint, Review

DEMO_DIR = Path(__file__).resolve().parents[3] / "static" / "img" / "demo"

CUISINES = [
    "North Indian", "South Indian", "Punjabi", "Mughlai", "Biryani", "Chinese",
    "Continental", "Seafood", "Street Food", "Rajasthani", "Tandoori", "Desserts",
]

VENUES = [
    {
        "owner": "spiceowner",
        "name": "Saffron House",
        "type": "restaurant",
        "status": "approved",
        "image": "rest-1.jpg",
        "description": "A modern Indian kitchen with slow-cooked curries, clay-oven kebabs and signature saffron biryani. Warm lighting and attentive service make it a favourite for family dinners and celebrations.",
        "address": "12, 100 Feet Road, HAL 2nd Stage",
        "area": "Indiranagar", "city": "Bengaluru", "state": "Karnataka", "pincode": "560038",
        "latitude": Decimal("12.971900"), "longitude": Decimal("77.641200"),
        "phone": "+91 80 4123 5678", "email": "hello@saffronhouse.example",
        "cuisines": ["North Indian", "Mughlai", "Biryani", "Tandoori", "Desserts"],
        "facilities": ["ac", "parking", "family", "cards", "wifi", "pure_veg"],
        "cost": 1400, "slot": 60, "duration": 90, "advance": 30,
        "open": "11:30", "close": "23:30",
        "tables": [("T1", 2, "indoor"), ("T2", 4, "indoor"), ("T3", 4, "indoor"), ("T4", 6, "indoor"), ("W1", 4, "indoor"), ("P1", 8, "private")],
        "menu": {
            "Starters": [
                ("Paneer Tikka", 360, True, "Cottage cheese marinated in hung curd and charred in the tandoor."),
                ("Murgh Malai Kebab", 420, False, "Creamy chicken kebabs with cardamom and green chilli."),
                ("Dahi Ke Kebab", 310, True, "Crisp yoghurt and cheese patties with mint chutney."),
            ],
            "Main Course": [
                ("Dal Makhani", 340, True, "Black lentils slow cooked overnight with butter and cream."),
                ("Butter Chicken", 480, False, "Tandoori chicken in a velvety tomato and cashew gravy."),
                ("Saffron Biryani", 460, False, "Long-grain basmati layered with saffron, fried onions and your choice of chicken or vegetables."),
                ("Palak Paneer", 350, True, "Fresh spinach curry with soft paneer cubes."),
            ],
            "Breads": [
                ("Garlic Naan", 90, True, "Tandoor-baked naan with roasted garlic and coriander."),
                ("Laccha Paratha", 80, True, "Layered whole wheat paratha."),
            ],
            "Desserts": [
                ("Gulab Jamun with Rabri", 210, True, "Warm milk dumplings with thickened sweet milk."),
            ],
        },
        "reviews": [
            ("priya", 5, "The saffron biryani was outstanding and the staff remembered our anniversary. We will be back."),
            ("rahul", 4, "Great food and quick service. The butter chicken is rich but worth it. Slightly noisy on weekends."),
            ("ananya", 5, "Beautiful ambience, clean tables and the paneer tikka was perfectly smoky."),
        ],
    },
    {
        "owner": "spiceowner",
        "name": "The Coastal Table",
        "type": "restaurant",
        "status": "approved",
        "image": "rest-2.jpg",
        "description": "Fresh seafood and coastal favourites from Kerala, Goa and Mangalore. Bright interiors, sea-breeze style decor and a menu built around the day's catch.",
        "address": "Ground Floor, Turner Road, near Bandra Station",
        "area": "Bandra West", "city": "Mumbai", "state": "Maharashtra", "pincode": "400050",
        "latitude": Decimal("19.059600"), "longitude": Decimal("72.829500"),
        "phone": "+91 22 2640 1122", "email": "bookings@coastaltable.example",
        "cuisines": ["South Indian", "Seafood", "Continental", "Desserts"],
        "facilities": ["ac", "cards", "family", "wifi", "outdoor"],
        "cost": 1600, "slot": 60, "duration": 90, "advance": 45,
        "open": "12:00", "close": "23:00",
        "tables": [("C1", 2, "outdoor"), ("C2", 2, "indoor"), ("C3", 4, "indoor"), ("C4", 4, "outdoor"), ("C5", 6, "indoor")],
        "menu": {
            "Starters": [
                ("Prawn Koliwada", 490, False, "Crisp Mumbai-style prawns with a spicy coating."),
                ("Squid Ring Fry", 450, False, "Tender squid rings with pepper and lime."),
                ("Kerala Fish Fry", 470, False, "Pearl spot marinated with red chilli and curry leaves."),
            ],
            "Mains": [
                ("Goan Fish Curry with Rice", 540, False, "Coconut and kokum curry with the day's catch."),
                ("Malabar Prawn Biryani", 560, False, "Short-grain kaima rice with prawns and aromatic spices."),
                ("Appam with Vegetable Stew", 380, True, "Lacy rice pancakes with mild coconut stew."),
            ],
            "Desserts": [
                ("Tender Coconut Payasam", 220, True, "Chilled milk pudding with coconut and cardamom."),
            ],
        },
        "reviews": [
            ("rahul", 5, "The Goan fish curry tasted like a holiday. Fresh catch, honest flavours."),
            ("ananya", 4, "Lovely outdoor seating and friendly staff. Book the outdoor tables in the evening."),
        ],
    },
    {
        "owner": "haveliowner",
        "name": "Rooftop Tandoor",
        "type": "restaurant",
        "status": "approved",
        "image": "rest-3.jpg",
        "description": "A rooftop grill restaurant with city views, live tandoor counter and candle-lit tables. Perfect for date nights and small celebrations.",
        "address": "5th Floor, MI Road, near Panch Batti",
        "area": "C-Scheme", "city": "Jaipur", "state": "Rajasthan", "pincode": "302001",
        "latitude": Decimal("26.912400"), "longitude": Decimal("75.801200"),
        "phone": "+91 141 400 7788", "email": "reserve@rooftoptandoor.example",
        "cuisines": ["North Indian", "Tandoori", "Rajasthani", "Continental"],
        "facilities": ["rooftop", "outdoor", "ac", "cards", "music", "family"],
        "cost": 1200, "slot": 60, "duration": 90, "advance": 30,
        "open": "17:00", "close": "23:30",
        "tables": [("R1", 2, "rooftop"), ("R2", 2, "rooftop"), ("R3", 4, "rooftop"), ("R4", 4, "rooftop"), ("R5", 6, "rooftop"), ("AC1", 4, "indoor")],
        "menu": {
            "Tandoor Grills": [
                ("Tandoori Chicken (Half)", 430, False, "Classic clay-oven chicken with smoky char."),
                ("Paneer Shashlik", 380, True, "Paneer, peppers and onions with a tangy glaze."),
                ("Mutton Seekh Kebab", 480, False, "Minced mutton kebabs with fresh herbs."),
            ],
            "Main Course": [
                ("Laal Maas", 520, False, "Fiery Rajasthani mutton curry with Mathania chillies."),
                ("Dal Baati Churma", 360, True, "Baked wheat baatis with panchmel dal and sweet churma."),
                ("Jeera Rice", 220, True, "Basmati rice tossed with cumin."),
            ],
            "Beverages": [
                ("Masala Chaach", 120, True, "Spiced buttermilk with roasted cumin."),
                ("Kesar Lassi", 180, True, "Saffron yoghurt drink."),
            ],
        },
        "reviews": [
            ("priya", 5, "Sunset view, warm lights and the laal maas had the right kick. A special evening."),
            ("ananya", 4, "Rooftop is lovely. It got a little breezy, but the staff arranged a heater quickly."),
        ],
    },
    {
        "owner": "dhabaowner",
        "name": "Sher-e-Punjab Dhaba",
        "type": "dhaba",
        "status": "approved",
        "image": "dhaba-1.jpg",
        "description": "A legendary highway dhaba on NH-44. Buttery parathas, sarson da saag, tandoori rotis and thick lassi served on charpai seating under fairy lights.",
        "address": "NH-44, Murthal Service Road",
        "area": "Murthal", "city": "Sonipat", "state": "Haryana", "pincode": "131027",
        "latitude": Decimal("29.013000"), "longitude": Decimal("77.090000"),
        "phone": "+91 98120 44556", "email": "hello@sher-e-punjab.example",
        "cuisines": ["Punjabi", "North Indian", "Tandoori", "Street Food"],
        "facilities": ["parking", "outdoor", "family", "pure_veg", "cards"],
        "cost": 600, "slot": 60, "duration": 120, "advance": 15,
        "open": "07:00", "close": "23:30",
        "tables": [("Charpai 1", 2, "outdoor"), ("Charpai 2", 4, "outdoor"), ("Charpai 3", 4, "outdoor"), ("Family 1", 6, "outdoor"), ("Indoor 1", 4, "indoor")],
        "menu": {
            "Parathas": [
                ("Aloo Pyaz Paratha", 90, True, "Stuffed potato and onion paratha with white butter."),
                ("Paneer Paratha", 120, True, "Spiced paneer stuffed paratha."),
                ("Gobi Paratha", 95, True, "Grated cauliflower stuffed paratha."),
            ],
            "Punjabi Mains": [
                ("Dal Makhani", 220, True, "Creamy black lentils."),
                ("Shahi Paneer", 260, True, "Paneer in rich tomato-cashew gravy."),
                ("Sarson da Saag with Makki Roti", 240, True, "Winter favourite served with jaggery and butter."),
            ],
            "Tandoor": [
                ("Tandoori Roti", 25, True, "Fresh clay-oven roti."),
                ("Amritsari Kulcha", 90, True, "Crisp stuffed kulcha with chole."),
            ],
            "Drinks": [
                ("Sweet Lassi", 90, True, "Thick chilled lassi in a steel glass."),
                ("Masala Chai", 40, True, "Kadak chai brewed on the bhatti."),
            ],
        },
        "reviews": [
            ("priya", 5, "Stopped on the way to Chandigarh. Hot aloo parathas with white butter and a full glass of lassi. Perfect."),
            ("rahul", 5, "The charpai seating is so relaxing. Dal makhani tasted home-made."),
            ("ananya", 4, "Fast service even on a busy Sunday. Parking was easy."),
        ],
    },
    {
        "owner": "dhabaowner",
        "name": "Charpai & Chai Dhaba",
        "type": "dhaba",
        "status": "approved",
        "image": "dhaba-2.jpg",
        "description": "A laid-back highway dhaba on the Jaipur-Ajmer road with charpai seating under a neem tree. Famous for masala chai, ker sangri and bajra rotis.",
        "address": "Ajmer Road, near Bagru Toll Plaza",
        "area": "Bagru", "city": "Jaipur", "state": "Rajasthan", "pincode": "303007",
        "latitude": Decimal("26.812000"), "longitude": Decimal("75.553000"),
        "phone": "+91 99280 77123", "email": "chai@charpaidhaba.example",
        "cuisines": ["Rajasthani", "North Indian", "Street Food"],
        "facilities": ["parking", "outdoor", "family", "pure_veg"],
        "cost": 450, "slot": 60, "duration": 120, "advance": 15,
        "open": "08:00", "close": "22:30",
        "tables": [("Neem 1", 2, "outdoor"), ("Neem 2", 4, "outdoor"), ("Neem 3", 4, "outdoor"), ("Courtyard 1", 6, "outdoor")],
        "menu": {
            "Rajasthani Specials": [
                ("Dal Baati Churma", 260, True, "Classic trio with ghee and jaggery churma."),
                ("Ker Sangri", 240, True, "Dry desert berries and beans curry."),
                ("Bajra Roti with Lehsun Chutney", 80, True, "Millet roti with garlic chilli chutney."),
            ],
            "Snacks": [
                ("Mirchi Vada", 60, True, "Large green chilli fritter with potato filling."),
                ("Pyaz Kachori", 55, True, "Crisp kachori with spiced onion filling."),
                ("Poha Jalebi", 80, True, "The classic combo, served hot."),
            ],
            "Chai & More": [
                ("Kadak Masala Chai", 30, True, "Slow brewed tea with ginger and cardamom."),
                ("Buttermilk", 40, True, "Masala chaach in a clay glass."),
            ],
        },
        "reviews": [
            ("rahul", 5, "Best chai on the highway. The mirchi vada is a must."),
            ("priya", 4, "Simple, tasty and very affordable. Loved the charpai under the tree."),
        ],
    },
    {
        "owner": "haveliowner",
        "name": "Village Tandoor Dhaba",
        "type": "dhaba",
        "status": "approved",
        "image": "dhaba-3.jpg",
        "description": "A rustic village-style dhaba with mud plaster walls, a clay tandoor and low wooden seating. Try the tandoori roti with butter chicken or paneer bhurji.",
        "address": "Ferozepur Road, near Village Ladhran",
        "area": "Ferozepur Road", "city": "Ludhiana", "state": "Punjab", "pincode": "141012",
        "latitude": Decimal("30.850000"), "longitude": Decimal("75.780000"),
        "phone": "+91 98760 33221", "email": "village@tandoordhaba.example",
        "cuisines": ["Punjabi", "North Indian", "Tandoori"],
        "facilities": ["parking", "outdoor", "family", "cards"],
        "cost": 550, "slot": 60, "duration": 120, "advance": 15,
        "open": "09:00", "close": "23:00",
        "tables": [("Charpai A", 2, "outdoor"), ("Charpai B", 4, "outdoor"), ("Charpai C", 4, "outdoor"), ("Dera 1", 6, "outdoor"), ("Dera 2", 8, "indoor")],
        "menu": {
            "Tandoor": [
                ("Tandoori Chicken (Full)", 520, False, "Whole chicken marinated overnight and roasted in the clay tandoor."),
                ("Paneer Tikka", 280, True, "Smoked paneer with capsicum and onion."),
                ("Tandoori Roti", 20, True, "Rustic roti straight from the tandoor."),
            ],
            "Curries": [
                ("Butter Chicken", 380, False, "Creamy tomato gravy with tandoori chicken."),
                ("Paneer Bhurji", 260, True, "Scrambled paneer with onion, tomato and green chilli."),
                ("Kadhi Pakora", 200, True, "Gram flour curry with onion fritters."),
            ],
            "Sweet": [
                ("Gajar Halwa", 140, True, "Slow cooked carrot pudding with ghee and khoya."),
            ],
        },
        "reviews": [
            ("ananya", 5, "Real dhaba feel. The tandoori chicken was juicy and smoky. A proper village experience."),
            ("priya", 4, "Rustic and charming. Charpai tables fill up fast in the evening, so book ahead."),
        ],
    },
    {
        "owner": "spiceowner",
        "name": "Saffron Express",
        "type": "restaurant",
        "status": "pending",
        "image": "rest-1.jpg",
        "description": "A quick-service outlet of Saffron House for office lunches and quick dinners. (Demo listing waiting for admin approval.)",
        "address": "Shop 4, Prestige Tech Park Road",
        "area": "Kadubeesanahalli", "city": "Bengaluru", "state": "Karnataka", "pincode": "560103",
        "phone": "+91 80 4000 9900", "email": "express@saffronhouse.example",
        "cuisines": ["North Indian", "Biryani", "Street Food"],
        "facilities": ["ac", "cards", "delivery"],
        "cost": 700, "slot": 30, "duration": 60, "advance": 14,
        "open": "11:00", "close": "22:30",
        "tables": [("E1", 2, "indoor"), ("E2", 4, "indoor"), ("E3", 4, "indoor")],
        "menu": {
            "Combos": [
                ("Dal Makhani Rice Bowl", 260, True, "Dal makhani with jeera rice and salad."),
                ("Chicken Biryani Bowl", 320, False, "Saffron biryani with raita."),
            ],
        },
        "reviews": [],
    },
]


def pick_slot(restaurant, date, target_hour):
    slots = generate_slots(restaurant, date)
    if not slots:
        return None
    for slot in slots:
        if slot.hour >= target_hour:
            return slot
    return slots[-1]


class Command(BaseCommand):
    help = "Load sample users, restaurants, dhabas, menus, tables, hours, bookings and reviews."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Flush ALL existing data before seeding.")

    @transaction.atomic
    def handle(self, *args, **options):
        if User.objects.exists():
            if not options["force"]:
                self.stdout.write(self.style.WARNING("Database already has data. Use --force to flush and reseed."))
                return
            call_command("flush", interactive=False)
            self.stdout.write("Database flushed.")

        media_dir = Path(__file__).resolve().parents[3] / "media"
        today = timezone.localdate()
        now = timezone.localtime()

        # ---------------- Admin ----------------
        admin = User.objects.create_superuser(
            username="admin", email="admin@tablebook.local", password="Admin@12345",
            first_name="Platform", last_name="Admin", role=User.Roles.ADMIN,
        )

        # ---------------- Customers ----------------
        customer_rows = [
            ("priya", "Priya", "Sharma", "priya@example.com", "+91 98111 22233", "Delhi", "Rajouri Garden"),
            ("rahul", "Rahul", "Verma", "rahul@example.com", "+91 98222 33344", "Mumbai", "Andheri West"),
            ("ananya", "Ananya", "Iyer", "ananya@example.com", "+91 98333 44455", "Bengaluru", "Koramangala"),
        ]
        customers = {}
        for username, first, last, email, phone, city, area in customer_rows:
            user = User.objects.create_user(
                username=username, email=email, password="Customer@123",
                first_name=first, last_name=last, phone=phone, role=User.Roles.CUSTOMER,
            )
            CustomerProfile.objects.create(user=user, city=city, area=area)
            customers[username] = user

        # ---------------- Owners ----------------
        owner_rows = [
            ("spiceowner", "spice@tablebook.example", "Karan", "Mehta", "Spice Route Hospitality",
             "Karan Mehta", "+91 99000 11111", "22, Residency Road", "Bengaluru", "Karnataka", "560025", "approved"),
            ("dhabaowner", "dhaba@tablebook.example", "Gurpreet", "Singh", "Dhaba Diaries",
             "Gurpreet Singh", "+91 99000 22222", "Murthal Service Road", "Sonipat", "Haryana", "131027", "approved"),
            ("haveliowner", "haveli@tablebook.example", "Meera", "Rathore", "Heritage Haveli Foods",
             "Meera Rathore", "+91 99000 33333", "MI Road", "Jaipur", "Rajasthan", "302001", "approved"),
            ("greenleaf", "greenleaf@tablebook.example", "Suresh", "Nair", "Green Leaf Kitchens",
             "Suresh Nair", "+91 99000 44444", "MG Road", "Kochi", "Kerala", "682016", "pending"),
        ]
        owners = {}
        for username, email, first, last, business, contact, phone, address, city, state, pincode, status in owner_rows:
            user = User.objects.create_user(
                username=username, email=email, password="Owner@12345",
                first_name=first, last_name=last, phone=phone, role=User.Roles.OWNER,
            )
            profile = RestaurantOwner.objects.create(
                user=user, business_name=business, contact_person=contact, phone=phone,
                address=address, city=city, state=state, pincode=pincode, status=status,
                reviewed_at=timezone.now() if status == "approved" else None,
            )
            owners[username] = profile

        # ---------------- Cuisines ----------------
        cuisines = {name: Cuisine.objects.create(name=name) for name in CUISINES}

        # ---------------- Venues ----------------
        venue_objs = {}
        for spec in VENUES:
            owner = owners[spec["owner"]]
            restaurant = Restaurant.objects.create(
                owner=owner, name=spec["name"], restaurant_type=spec["type"],
                description=spec["description"], address=spec["address"], area=spec["area"],
                city=spec["city"], state=spec["state"], pincode=spec["pincode"],
                latitude=spec.get("latitude"), longitude=spec.get("longitude"),
                phone=spec["phone"], email=spec["email"], facilities=spec["facilities"],
                avg_cost_for_two=Decimal(spec["cost"]),
                status=spec["status"],
                slot_interval_minutes=spec["slot"], booking_duration_minutes=spec["duration"],
                advance_booking_days=spec["advance"],
            )
            restaurant.cuisines.set([cuisines[c] for c in spec["cuisines"]])

            # Cover + gallery image from static/img/demo/
            image_path = DEMO_DIR / spec["image"]
            if image_path.exists():
                data = image_path.read_bytes()
                restaurant.cover_image.save(spec["image"], ContentFile(data), save=True)
                # Reuse the cover file as one gallery photo so the gallery section is not empty.
                RestaurantImage.objects.create(
                    restaurant=restaurant, image=restaurant.cover_image.name,
                    caption="Dining area and ambience",
                )
            else:
                self.stdout.write(self.style.WARNING(f"Missing {image_path}. Run: python manage.py make_demo_images"))

            # Opening hours: every day
            open_h, open_m = map(int, spec["open"].split(":"))
            close_h, close_m = map(int, spec["close"].split(":"))
            for day in range(7):
                BusinessHours.objects.create(
                    restaurant=restaurant, day_of_week=day,
                    open_time=f"{open_h:02d}:{open_m:02d}", close_time=f"{close_h:02d}:{close_m:02d}",
                    is_closed=False,
                )

            # Tables
            tables = []
            for name, capacity, location in spec["tables"]:
                tables.append(DiningTable.objects.create(restaurant=restaurant, name=name, capacity=capacity, location=location))

            # Menu
            for order, (category_name, items) in enumerate(spec["menu"].items()):
                category = MenuCategory.objects.create(restaurant=restaurant, name=category_name, display_order=order)
                for item_name, price, is_veg, desc in items:
                    MenuItem.objects.create(category=category, name=item_name, price=Decimal(price), is_veg=is_veg, description=desc)

            venue_objs[spec["name"]] = (restaurant, tables)

        # ---------------- Reviews from past completed visits ----------------
        for spec in VENUES:
            restaurant, tables = venue_objs[spec["name"]]
            for index, (username, rating, comment) in enumerate(spec["reviews"]):
                customer = customers[username]
                days_ago = 3 + index * 2
                visit_date = today - timedelta(days=days_ago)
                slot = pick_slot(restaurant, visit_date, 13) or pick_slot(restaurant, visit_date, 9)
                if slot is None:
                    continue
                start_naive = datetime.combine(visit_date, slot)
                end_time = (start_naive + timedelta(minutes=restaurant.booking_duration_minutes)).time()
                table = tables[index % len(tables)]
                booking = Booking.objects.create(
                    booking_id=generate_booking_id(), customer=customer, restaurant=restaurant, table=table,
                    date=visit_date, start_time=slot, end_time=end_time, guests=min(table.capacity, 2 + index),
                    status=Booking.Status.COMPLETED, created_at=timezone.now() - timedelta(days=days_ago + 1),
                )
                Booking.objects.filter(pk=booking.pk).update(created_at=timezone.now() - timedelta(days=days_ago + 1))
                Review.objects.create(booking=booking, customer=customer, restaurant=restaurant, rating=rating, comment=comment)

        # ---------------- Upcoming demo bookings ----------------
        def add_booking(restaurant, table, customer, date, start_time, guests, status, note=""):
            end_time = (datetime.combine(date, start_time) + timedelta(minutes=restaurant.booking_duration_minutes)).time()
            return Booking.objects.create(
                booking_id=generate_booking_id(), customer=customer, restaurant=restaurant, table=table,
                date=date, start_time=start_time, end_time=end_time, guests=guests,
                status=status, special_request=note,
            )

        tomorrow = today + timedelta(days=1)
        day_after = today + timedelta(days=2)

        saffron, saffron_tables = venue_objs["Saffron House"]
        add_booking(saffron, saffron_tables[1], customers["priya"], tomorrow, pick_slot(saffron, tomorrow, 19), 3, Booking.Status.CONFIRMED, "Window side if possible.")
        add_booking(saffron, saffron_tables[2], customers["rahul"], tomorrow, pick_slot(saffron, tomorrow, 20), 4, Booking.Status.PENDING, "Birthday cake at the end of the meal.")
        add_booking(saffron, saffron_tables[4], customers["ananya"], day_after, pick_slot(saffron, day_after, 13), 2, Booking.Status.PENDING, "")

        coastal, coastal_tables = venue_objs["The Coastal Table"]
        add_booking(coastal, coastal_tables[0], customers["rahul"], tomorrow, pick_slot(coastal, tomorrow, 19), 2, Booking.Status.CONFIRMED, "")
        add_booking(coastal, coastal_tables[3], customers["priya"], day_after, pick_slot(coastal, day_after, 20), 4, Booking.Status.PENDING, "Outdoor table please.")

        rooftop, rooftop_tables = venue_objs["Rooftop Tandoor"]
        add_booking(rooftop, rooftop_tables[2], customers["ananya"], tomorrow, pick_slot(rooftop, tomorrow, 20), 4, Booking.Status.CONFIRMED, "Anniversary dinner.")

        dhaba, dhaba_tables = venue_objs["Sher-e-Punjab Dhaba"]
        add_booking(dhaba, dhaba_tables[1], customers["priya"], tomorrow, pick_slot(dhaba, tomorrow, 13), 4, Booking.Status.PENDING, "")
        add_booking(dhaba, dhaba_tables[3], customers["rahul"], day_after, pick_slot(dhaba, day_after, 20), 6, Booking.Status.CONFIRMED, "")

        # A cancelled booking for history
        add_booking(saffron, saffron_tables[0], customers["rahul"], tomorrow, pick_slot(saffron, tomorrow, 13), 2, Booking.Status.CANCELLED, "")
        Booking.objects.filter(customer=customers["rahul"], status=Booking.Status.CANCELLED, restaurant=saffron).update(
            cancelled_by=Booking.CancelledBy.CUSTOMER, cancellation_reason="Plans changed."
        )

        # ---------------- Favourites, complaint, notifications ----------------
        Favourite.objects.create(user=customers["priya"], restaurant=saffron)
        Favourite.objects.create(user=customers["priya"], restaurant=dhaba)
        Favourite.objects.create(user=customers["rahul"], restaurant=coastal)

        # Table block example: one table blocked for maintenance two days later.
        charpai, charpai_tables = venue_objs["Charpai & Chai Dhaba"]
        TableBlock.objects.create(
            restaurant=charpai, table=charpai_tables[0], date=today + timedelta(days=3),
            reason="Charpai repair work",
        )

        complaint = Complaint.objects.create(
            user=customers["ananya"], restaurant=coastal,
            subject="Charged for water bottle we did not order",
            message="We visited on a Sunday evening and the bill included two water bottles that we did not order. Please check with the restaurant.",
        )
        Complaint.objects.create(
            user=customers["rahul"], restaurant=dhaba,
            subject="Parking was full during peak hours",
            message="The dhaba was great, but the parking area was full and cars were parked on the road. Please add more parking space.",
            status=Complaint.Status.RESOLVED,
            admin_response="Thank you for the feedback. The owner was informed and valet parking is now available on weekends.",
        )

        # One demo venue for every Andhra Pradesh city (45 more cities).
        added, skipped = seed_ap_venues()
        self.stdout.write(f"Andhra Pradesh venues: {added} added, {skipped} skipped.")

        if supabase_auth.is_enabled():
            call_command("sync_demo_auth")

        # Mark demo accounts' first notifications
        Notification.objects.create(user=customers["priya"], title="Welcome to TableBook", message="Your demo account is ready. Explore restaurants and book a table.", link="/restaurants/")
        Notification.objects.create(user=owners["spiceowner"].user, title="Business account approved", message="Your business is verified. You can now publish restaurants.")
        Notification.objects.create(user=admin, title="Demo data loaded", message="Sample restaurants, dhabas, customers and bookings are available.")

        self.stdout.write(self.style.SUCCESS("\nDemo data loaded."))
        self.stdout.write(
            "\nDemo accounts\n"
            "-------------\n"
            "Admin    : admin / Admin@12345\n"
            "Customer : priya / Customer@123   (also rahul, ananya)\n"
            "Owner    : spiceowner / Owner@12345   (Saffron House, The Coastal Table, Saffron Express)\n"
            "Owner    : dhabaowner / Owner@12345   (Sher-e-Punjab Dhaba, Charpai & Chai Dhaba)\n"
            "Owner    : haveliowner / Owner@12345  (Rooftop Tandoor, Village Tandoor Dhaba)\n"
            "Owner    : greenleaf / Owner@12345    (waiting for verification)\n"
            "Owner    : apowner / Owner@12345      (Andhra Pradesh venues across 45 AP cities)\n"
        )
