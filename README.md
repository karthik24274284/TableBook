# TableBook - Restaurant & Dhaba Table Booking Platform

TableBook is a full-stack table reservation web application for restaurants and dhabas.
It has three separate role-based dashboards: **Customer**, **Restaurant / Dhaba Owner** and **Admin**.

- Backend: Python Django (MVT architecture, Django Authentication)
- Frontend: HTML5, CSS3, vanilla JavaScript, Bootstrap 5, Font Awesome, Chart.js
- Database: SQLite for local development, PostgreSQL for production
- Email: console backend by default, SMTP configurable with `.env`

No card details are collected or stored. Payment happens at the restaurant.

---

## 1. Architecture (Phase 1)

### Request flow

```
Browser -> Django URLconf -> View (permission decorator) -> Form / Service -> Model (ORM) -> Database
                                                              |
                                                       Template (MVT) or JSON
```

All reservation rules live in **one service module** (`bookings/services.py`). The web views,
the JSON availability API and the tests call the same functions, so availability logic is
never duplicated and never hardcoded in templates.

### Apps and their purpose

| App | Purpose | Important files |
|-----|---------|-----------------|
| `tablebook` | Project configuration | `settings.py` (env-driven config), `urls.py` (root routes) |
| `accounts` | Users, roles, profiles, owner verification | `models.py` (`User`, `CustomerProfile`, `RestaurantOwner`), `decorators.py` (`role_required`, `approved_owner_required`), `forms.py`, `views.py`, `validators.py` (image validation) |
| `restaurants` | Restaurants, dhabas, menu, tables, hours, blocks, favourites, public search and owner management | `models.py`, `views.py` (public list/detail/booking page/availability API), `views_owner.py` (owner dashboard CRUD), `forms.py`, `urls.py`, `urls_owner.py` |
| `bookings` | Booking model, reservation engine, customer bookings, owner booking actions | `models.py` (`Booking`), `services.py` (**the booking engine**), `views.py`, `views_owner.py`, `management/commands/complete_bookings.py` |
| `reviews` | Reviews after completed visits, complaints and support | `models.py` (`Review`, `Complaint`), `forms.py`, `views.py` |
| `notifications` | In-app notifications and email helpers | `models.py` (`Notification`), `services.py` (`notify`, `notify_admins`, `send_email`), `emails.py` (booking emails), `context_processors.py` (navbar bell) |
| `core` | Home page, custom admin panel, shared helpers, demo data | `views.py` (home), `views_admin.py` (admin dashboard), `urls_admin.py`, `forms_utils.py`, `templatetags/query.py` (keeps filters while paging), `test_utils.py`, `management/commands/seed_demo.py`, `management/commands/make_demo_images.py` |

### Folder structure

```
food project/
├── manage.py
├── requirements.txt
├── .env.example
├── .gitignore
├── README.md
├── tablebook/                 # project settings, root urls, wsgi/asgi
├── accounts/                  # users, profiles, owner verification, auth views
│   ├── migrations/
│   ├── tests.py
│   ├── admin.py  decorators.py  forms.py  models.py  urls.py  validators.py  views.py
├── restaurants/               # venues, menu, tables, hours, blocks, favourites
│   ├── migrations/
│   ├── tests.py
│   ├── admin.py  forms.py  models.py  urls.py  urls_owner.py  views.py  views_owner.py
├── bookings/                  # reservations
│   ├── management/commands/complete_bookings.py
│   ├── migrations/
│   ├── tests.py
│   ├── admin.py  models.py  services.py  urls.py  urls_owner.py  views.py  views_owner.py
├── reviews/                   # reviews and complaints
│   ├── migrations/
│   ├── tests.py
│   ├── admin.py  forms.py  models.py  urls.py  views.py
├── notifications/             # notifications and emails
│   ├── migrations/
│   ├── admin.py  context_processors.py  emails.py  models.py  services.py  urls.py  views.py
├── core/                      # home page, admin panel, seed commands
│   ├── management/commands/make_demo_images.py, seed_demo.py
│   ├── templatetags/query.py
│   ├── tests.py  test_utils.py
│   ├── forms_utils.py  urls.py  urls_admin.py  views.py  views_admin.py
├── templates/
│   ├── base.html, dash_base.html
│   ├── partials/              # restaurant card, pagination
│   ├── core/home.html
│   ├── accounts/              # login, register, register_owner, profile, password_change
│   ├── restaurants/           # list, detail, book
│   ├── customer/dashboard.html
│   ├── bookings/              # list, detail, print
│   ├── reviews/               # review_form, complaints, complaint_form
│   ├── notifications/list.html
│   ├── owner/                 # dashboard, pending, restaurants, menu, tables, hours, blocks, bookings, reviews, profile
│   └── adminpanel/            # dashboard, owners, restaurants, customers, bookings, reviews, complaints, analytics
├── static/
│   ├── css/style.css          # the design system (colors, cards, dashboards, print)
│   ├── js/main.js             # booking widget (slots from API), confirm dialogs
│   └── img/demo/              # generated placeholder covers for demo data
└── media/                     # user uploads (covers, gallery, menu photos, avatars, ID docs)
```

---

## 2. Database design (Phase 2)

| Model | Key fields | Relationships |
|-------|-----------|---------------|
| `User` (custom) | `role` (customer / owner / admin), `phone` | Django auth user |
| `CustomerProfile` | city, area, avatar | OneToOne `User` |
| `RestaurantOwner` | business_name, contact, address, `status` (pending / approved / rejected), admin_note, reviewed_at | OneToOne `User` |
| `Restaurant` | name, slug, `restaurant_type` (restaurant / dhaba), address (area, city), phone, facilities, avg_cost_for_two, cover_image, `status` (pending / approved / rejected / suspended), slot_interval_minutes, booking_duration_minutes, advance_booking_days | FK `RestaurantOwner`; M2M `Cuisine` |
| `Cuisine` | name, slug | M2M with `Restaurant` |
| `RestaurantImage` | image, caption | FK `Restaurant` |
| `MenuCategory` | name, description, display_order | FK `Restaurant`; unique per restaurant |
| `MenuItem` | name, description, price, image, is_veg, is_available | FK `MenuCategory` |
| `DiningTable` | name, capacity, location, is_active | FK `Restaurant`; unique name per restaurant |
| `BusinessHours` | day_of_week (0-6), open_time, close_time, is_closed | FK `Restaurant`; unique per day |
| `TableBlock` | date, start_time, end_time, reason; `table` empty = whole restaurant blocked | FK `Restaurant`, FK `DiningTable` (nullable) |
| `Favourite` | created_at | FK `User`, FK `Restaurant`; unique per pair |
| `Booking` | `booking_id` (unique, e.g. TB-261229-K7M2QX), date, start_time, end_time, guests, `status` (pending / confirmed / rejected / cancelled / completed), special_request, cancelled_by, cancellation_reason; `estimated_cost` property = `avg_cost_for_two * guests / 2` (shown on booking pages, print sheet, owner view and emails as an approximate bill) | FK `User` (customer), FK `Restaurant`, FK `DiningTable` (PROTECT) |
| `Review` | rating 1-5, comment, is_hidden | OneToOne `Booking`, FK `User`, FK `Restaurant` |
| `Complaint` | subject, message, `status` (open / in_review / resolved / rejected), admin_response | FK `User`, FK `Restaurant` (nullable), FK `Booking` (nullable) |
| `Notification` | title, message, link, is_read | FK `User` |

Indexes exist on status/city/type lookups, booking `(table, date, status)`, `(restaurant, date)`,
`(customer, date)`, and review `(restaurant, is_hidden)`. Check constraints prevent
`guests < 1` and `end_time <= start_time`. Reviews are limited to 1-5 stars.

---

## 3. Booking engine (Phase 6)

Workflow: customer picks date, time slot and guests on the restaurant page -> the page calls
`GET /restaurants/<slug>/availability/?date=&time=&guests=` (JSON) -> the booking page lists free
tables -> the customer selects a table and confirms -> the server checks everything again.

Rules enforced in `bookings/services.py`:

1. Restaurant must be **approved** (not pending, rejected or suspended).
2. Date cannot be in the past and cannot be more than `advance_booking_days` ahead.
3. The day must have `BusinessHours` and must not be closed.
4. The time must be one of the **generated slots**: start times every `slot_interval_minutes`
   from opening time, and the booking (`booking_duration_minutes`) must end by closing time.
   Slots that already passed today are not offered and are rejected on the server.
5. Guests must be >= 1 and the table must seat all guests (`capacity >= guests`).
6. The table must be active, must belong to this restaurant, and must not be blocked
   (table block or whole-restaurant block, full day or overlapping time range).
7. A table cannot have overlapping **pending or confirmed** bookings. Two bookings may touch
   exactly (one ends at 20:30, the next starts at 20:30).
8. **Simultaneous requests:** `create_booking`, `confirm_booking`, `reject_booking`,
   `cancel_booking` and `complete_booking` run inside `transaction.atomic()` and lock the
   row with `SELECT ... FOR UPDATE`. On PostgreSQL, a second request for the same table waits
   for the first one to commit, then sees its booking and fails with a clear message.
   (SQLite ignores `FOR UPDATE` but serialises writes, which is fine for local development.)
9. Status changes: pending -> confirmed / rejected; pending or confirmed -> cancelled;
   confirmed -> completed (only after the start time). Invalid changes raise `BookingError`.
   Rejected and cancelled bookings free the table.
10. Cancellation policy: a customer can cancel a pending booking until it starts. A confirmed
    booking can be cancelled online only up to `BOOKING_CANCELLATION_CUTOFF_HOURS` (default 2)
    before the start. Owners and admins can cancel before the start without the cutoff.
11. `python manage.py complete_bookings` marks past confirmed bookings as completed
    (run it on a schedule, for example every hour) so customers can review them.

Every error message from `BookingError` is written for customers and shown in the UI.

---

## 4. Roles and pages (Phases 3-8)

| Area | URLs |
|------|------|
| Home | `/` |
| Info pages | `/about/`, `/contact/`, `/terms/`, `/privacy/` (linked in the footer) |
| Auth (customer) | `/accounts/login/` (customer login only), `/accounts/register/`, `/accounts/profile/`, `/accounts/password/change/` |
| Forgot password | `/accounts/password-reset/` (works for customers, owners and admins; link on both login pages) |
| Auth (hotel management) | `/owner/login/` (restaurant/dhaba owners and administrators), `/accounts/register/owner/` |
| Discover | `/restaurants/` (search, filters, sorting, availability filter), `/restaurants/<slug>/`, `/restaurants/<slug>/availability/` (JSON), `/restaurants/<slug>/book/` |
| Customer | `/bookings/dashboard/`, `/bookings/`, `/bookings/<booking_id>/`, `/bookings/<booking_id>/print/`, `/notifications/`, `/reviews/complaints/`, `/reviews/visit/<booking_id>/` |
| Owner | `/owner/` (dashboard), `/owner/restaurants/`, `/owner/restaurants/<slug>/` (overview: edit info, photos, menu, tables, hours, blocked tables), `/owner/bookings/`, `/owner/reviews/`, `/owner/profile/` |
| Admin | `/manage/` (dashboard), `/manage/owners/`, `/manage/restaurants/`, `/manage/customers/`, `/manage/bookings/`, `/manage/reviews/`, `/manage/complaints/`, `/manage/analytics/` |
| Django admin | `/django-admin/` (extra, for superusers) |

**Two separate logins** (like separate user and partner apps): the **Customer login** at
`/accounts/login/` accepts customer accounts only, and the **Hotel Management login** at
`/owner/login/` accepts restaurant/dhaba owners and administrators. An account that uses the
wrong login page gets a clear message and is not logged in. Anonymous visitors who open an
owner or admin page are sent to the Hotel Management login; other pages send them to the
Customer login. The navbar shows "Customer login" and "Hotel login" buttons to visitors.

**Customer**: register/login, search by city/area/cuisine, filter by type, cuisine, rating and
live availability, view photos/menu/facilities/hours, pick date + slot + guests + a specific
free table, get a unique booking ID, upcoming/past bookings, cancel per policy, review a
completed visit, printable confirmation, favourites, notifications, profile.

**Owner**: register business, wait for admin verification, add/edit restaurant or dhaba,
upload cover and gallery photos, menu categories and items, tables with capacity, opening
hours per weekday, block tables or whole days, view and filter bookings (today/week/month),
accept, reject, cancel or complete bookings, read customer details, read reviews, edit
business profile. A rejected application or listing can be corrected and resubmitted.

**Admin**: dashboard with counts and charts, verify or reject owners, approve/reject/suspend/
activate restaurants, search customers and deactivate/reactivate accounts, monitor all
bookings and cancel them, hide/show/delete reviews, answer and resolve complaints,
analytics page (bookings per month, status split, ratings, listing types, sign-ups,
top restaurants, active cities).

Notifications are created for booking events, approvals, reviews and complaint replies.
Email copies go to the customer and the owner (console by default, SMTP when configured).

**Contact details go both ways.** The restaurant's name, full address and phone are shown on the
customer's booking page and in every booking email. The customer's name, phone and email are shown
on the owner's booking page (tap to call or email), in the "new booking request" email and in the
"cancelled by customer" email and notification, so the owner can call the customer to refill a
cancelled table. The confirmed booking page tells the customer to call the restaurant for any change.

---

## 5. Security

- Passwords are hashed by Django's password hasher; password validators are enabled.
- Role-based access: `@role_required`, `@customer_required`, `@owner_required`,
  `@admin_required`, `@approved_owner_required`. Wrong role gets 403, anonymous gets login redirect.
- Separate login pages: customer accounts cannot log in at `/owner/login/`, and owner or
  admin accounts cannot log in at `/accounts/login/`.
- Every owner query is limited to `restaurant__owner=request.user.owner_profile`
  (other owners' objects return 404). Customer booking queries are limited to the customer.
- CSRF middleware and `{% csrf_token %}` in every POST form; logout is POST only.
- All input is validated on the server with Django forms and service rules.
- Image uploads are checked with Pillow (`verify()`), limited to JPG/PNG/WEBP/GIF and 3 MB.
- Emails catch SMTP failures and log them; they never break a booking.
- Notification links are checked with `url_has_allowed_host_and_scheme` before redirecting.
- `DEBUG=False` enables secure cookies, HTTPS redirect headers, nosniff and frame denial.

---

## 6. Setup (Phase 10)

Requirements: Python 3.11+ (tested on Python 3.14, Django 6.1).

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
# Windows (Git Bash):
source .venv/Scripts/activate
# macOS / Linux:
# source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Create your environment file
cp .env.example .env        # then edit SECRET_KEY and other values

# 4. Create the database tables
python manage.py migrate

# 5. Generate demo covers and load sample data (empty database only)
python manage.py make_demo_images
python manage.py seed_demo

# 6. Start the server
python manage.py runserver
```

Open http://127.0.0.1:8000/

To create your own admin instead of the demo one:

```bash
python manage.py createsuperuser     # superusers always get the admin role
```

### Demo accounts (after `seed_demo`)

| Role | Login page | Username | Password | Notes |
|------|-----------|----------|----------|-------|
| Admin | `/owner/login/` | `admin` | `Admin@12345` | full admin panel |
| Customer | `/accounts/login/` | `priya` | `Customer@123` | also `rahul`, `ananya` |
| Owner (approved) | `/owner/login/` | `spiceowner` | `Owner@12345` | Saffron House, The Coastal Table, Saffron Express (pending approval) |
| Owner (approved) | `/owner/login/` | `dhabaowner` | `Owner@12345` | Sher-e-Punjab Dhaba, Charpai & Chai Dhaba |
| Owner (approved) | `/owner/login/` | `haveliowner` | `Owner@12345` | Rooftop Tandoor, Village Tandoor Dhaba |
| Owner (pending) | `/owner/login/` | `greenleaf` | `Owner@12345` | waiting for verification |
| Owner (approved) | `/owner/login/` | `apowner` | `Owner@12345` | Andhra Spice Group: one venue in each of 45 Andhra Pradesh cities |

Demo data includes 6 main live venues (3 restaurants, 3 dhabas), one restaurant waiting for
approval, one owner waiting for verification, menus, tables, opening hours, reviews,
upcoming/pending/cancelled bookings, favourites, a table block, a complaint and notifications.
`seed_ap_cities` adds 45 more venues, one for every Andhra Pradesh city (all district
headquarters and major towns), so the city filter covers Andhra Pradesh too. It is called
automatically by `seed_demo` and can also be run on an existing database.

`python manage.py seed_demo --force` flushes ALL data and reloads the demo set.

The demo cover images are drawn by Pillow (branded gradients). Replace them any time from
the owner dashboard (Photos tab).

### Use Supabase (hosted PostgreSQL)

1. Create a free project at [supabase.com](https://supabase.com).
2. Open **Project Settings > Database > Connection string** and copy the **URI**.
   Use the **Session pooler** URI (port `5432`). The app uses table locking
   (`SELECT ... FOR UPDATE`), which needs a session connection.
3. In `.env`:

```
DATABASE_URL=postgresql://postgres.[project-ref]:[password]@aws-0-[region].pooler.supabase.com:5432/postgres
```

The driver is already in `requirements.txt` (`pip install -r requirements.txt`).
Then run `python manage.py migrate` and `python manage.py seed_demo`.

Notes for Supabase:

- Tables, rows and row-level security are managed by Django migrations. Do not turn on RLS
  for the app tables; Django connects as the `postgres` user and checks access itself.
- Uploaded photos still go to the local `media/` folder, not to Supabase Storage.
- If your network needs SSL forced, add `DB_SSLMODE=require` to `.env`.
- To move your local data: `python manage.py dumpdata --exclude contenttypes --exclude auth.permission > data.json`
  (on SQLite), then after `migrate` on Supabase run `python manage.py loaddata data.json`.

### Use Supabase Auth (login, signup, passwords)

When `SUPABASE_URL` and `SUPABASE_ANON_KEY` are set, Supabase Auth checks all
passwords. The local `accounts_user` row keeps the role, profile and links to
the Supabase user id (`supabase_uid`). Without those values the app uses local
Django login.

1. Open your Supabase project: **Project Settings > API**. Copy the **Project URL**
   and the **anon public** (or **publishable**) key.
2. Add them to `.env`:

```
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_ANON_KEY=<anon public / publishable key>
```

3. In Supabase: **Authentication > Sign In / Providers > Email**. Turn **Confirm email**
   OFF for local testing. With it ON, new users must open the confirmation email before
   they can log in.
4. In Supabase: **Authentication > URL Configuration**. Set **Site URL** to
   `http://127.0.0.1:8000` and add
   `http://127.0.0.1:8000/accounts/password-reset/set/` to **Redirect URLs**.
   The password reset email links back to this page.
5. Existing accounts must exist in Supabase Auth too. Passwords cannot be copied
   (Supabase hashes them itself). For the demo accounts run:

```
python manage.py sync_demo_auth
```

That creates the demo users in Supabase Auth and links them. To move your own
users, create them in Supabase Auth with the same email, then let them log in once
(Django finds the local user by email and links it).

Notes:

- New signups create the user in Supabase Auth first, then the local user row.
- The Django admin login (`/django-admin/`) still accepts a local superuser password.
- Password reset emails are sent by Supabase. Set **Authentication > Emails** in
  Supabase to use your own SMTP server for real emails.
- Tests use local Django auth. Supabase tests switch it on with mocked calls.

### Use Google login (optional, via Supabase)

Google sign-in is available when Supabase Auth is enabled. It avoids password reset
emails for Google users.

1. In Google Cloud Console: create an OAuth 2.0 client (Web application). Add this
   redirect URI: `https://<project-ref>.supabase.co/auth/v1/callback`.
2. In Supabase: **Authentication > Sign In / Providers > Google**. Enable it and paste
   the Google client ID and client secret.
3. In Supabase: **Authentication > URL Configuration**. Add
   `http://127.0.0.1:8000/accounts/oauth/google/callback/` to **Redirect URLs**
   (and your production callback URL).
4. The login and register pages now show a "Continue with Google" button. New Google
   users become customer accounts.

### Switch to PostgreSQL (own server)

```bash
pip install "psycopg[binary]"
```

In `.env`:

```
DB_ENGINE=postgres
DB_NAME=tablebook
DB_USER=postgres
DB_PASSWORD=yourpassword
DB_HOST=127.0.0.1
DB_PORT=5432
```

Then run `python manage.py migrate` and `python manage.py seed_demo`.

### SMTP email

In `.env`:

```
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.example.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=you@example.com
EMAIL_HOST_PASSWORD=your-app-password
DEFAULT_FROM_EMAIL=TableBook <no-reply@example.com>
```

With the default console backend, emails are printed in the server log.

---

## 7. Management commands

| Command | What it does |
|---------|--------------|
| `python manage.py make_demo_images` | Draws placeholder covers into `static/img/demo/` |
| `python manage.py seed_demo [--force]` | Loads demo users, venues, menus, bookings, reviews (also runs `seed_ap_cities`) |
| `python manage.py seed_ap_cities` | Adds one demo restaurant or dhaba for every Andhra Pradesh city (45 cities; safe to run again) |
| `python manage.py complete_bookings` | Completes past confirmed bookings (schedule hourly) |
| `python manage.py collectstatic` | Collects static files for production |

---

## 8. Testing (Phase 9)

```bash
python manage.py test
```

All tests pass on SQLite (see the table below for what is covered).

| Test module | Covers |
|-------------|--------|
| `accounts/tests.py` | customer and owner registration, duplicate email, password checks, both login pages, wrong-role login rejection, login by username/email, role redirects, anonymous visitors sent to the matching login page, logout requires POST, forgot-password reset email + link + new password, bad link message, role access control, cross-owner restaurant and booking isolation, profile update |
| `restaurants/tests.py` | public visibility (approved only), search and filters (q, city, area, type, cuisine, rating, sort), availability filter, detail page content, availability API (slots, tables, closed day, invalid date), restaurant creation stays pending, rejected listing resubmission, table/menu/block management, duplicate table validation, table deletion with bookings refused, opening-hours formset validation, image upload validation/cover/delete, owner accept/reject/complete rules, owner pages load |
| `bookings/tests.py` | slot generation from hours and duration, closed days, capacity filter, inactive tables, overlap rejection (same/earlier/later), adjacent bookings allowed, pending holds table, rejected/cancelled free table, outside hours, past/far dates, passed slot today, table from another restaurant, blocked table/date/time-range/whole restaurant, status transitions, completion only after start, cancellation cutoff for customers vs owners, pending cancel inside cutoff, confirm clash re-check, auto-complete, booking page table list, estimated bill on booking page/detail/email, POST creates booking, taken table error message, capacity error message, anonymous/owner blocked, other customer's booking 404, cancel view, print page, dashboard, management command |
| `reviews/tests.py` | review only after completed visit, only the booking's customer, publish + owner notification + public display + rating summary, duplicate review blocked, invalid rating rejected, hidden review excluded, complaint creation and admin notification, linking another customer's booking refused, private complaints, admin reply rules, non-admin blocked |
| `core/tests.py` | home page sections and visibility, public info pages (about/contact/terms/privacy) and footer links, all admin pages load, dashboard counts, owner approve/reject with email and notification, owner resubmission, restaurant approve/suspend/activate/reject, customer deactivate/reactivate blocks login, admin booking cancel, review hide/show/delete, analytics summary, superuser is admin |

The booking page/availability pages were also smoke-checked on the running dev server
(HTTP 200 for public pages, customer dashboard, booking pages, all owner pages and all admin
pages; 403 for wrong-role access; 404 for unknown or unowned records).

Note: the booking UI was verified with automated page loads and tests. It was not checked
visually in a real browser during development, so check the layouts on mobile and desktop
yourself.

---

## 9. Deployment notes

1. Set in `.env`: `DEBUG=False`, a long random `SECRET_KEY`, real `ALLOWED_HOSTS` and
   `CSRF_TRUSTED_ORIGINS`, and PostgreSQL values.
2. `pip install "psycopg[binary]" gunicorn` (or waitress on Windows).
3. `python manage.py migrate && python manage.py collectstatic --noinput`.
4. Serve with gunicorn: `gunicorn tablebook.wsgi:application --bind 127.0.0.1:8000`
   behind Nginx (or use WhiteNoise for static files).
5. Serve `/media/` through Nginx; it is only auto-served when `DEBUG=True`.
6. Use HTTPS so secure cookies work.
7. Schedule `python manage.py complete_bookings` every hour (cron or Task Scheduler).
8. Configure SMTP for real booking emails.
9. Back up the PostgreSQL database and the `media/` folder.

---

## 10. Notes and limits

- Online payment is intentionally not included; no card data is collected.
- Maps: the restaurant page links to OpenStreetMap search, so no API key is needed.
- Demo covers are generated placeholders, not real photos.
- SMS/WhatsApp alerts are not included; notifications are in-app plus email.
