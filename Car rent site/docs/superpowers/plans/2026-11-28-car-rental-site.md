# Car Rental Website Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A deployable Django site where customers see two (or more) rental cars, check availability, see a full cost breakdown, and book by paying an advance through SSLCommerz (sandbox), with a separate staff-only dashboard for the owner.

**Architecture:** One Django project, server-rendered templates styled with Tailwind (CDN). Business rules live in plain Python modules (`bookings/pricing.py`, `bookings/availability.py`, `payments/sslcommerz.py`) so they are unit-testable without HTTP. Staff dashboard is a normal Django app gated by `is_staff`.

**Tech Stack:** Python 3.14, Django (latest stable supporting 3.14), SQLite/PostgreSQL, requests, whitenoise, gunicorn, dj-database-url, python-dotenv, Pillow, django-cloudinary-storage (optional), pytest + pytest-django, FullCalendar 6 (CDN), Tailwind Play CDN.

**Spec:** `docs/superpowers/specs/2026-11-28-car-rental-site-design.md`

## Global Constraints

- `TIME_ZONE = "Asia/Dhaka"`, `USE_TZ = True`; all user-entered datetimes are Dhaka local.
- Currency shown as `৳` with thousands separators; amounts stored as `DecimalField(max_digits=10, decimal_places=2)`, advance rounded **up** to whole taka.
- UI language English.
- Defaults in SiteSettings: advance 30%, min hours 3, buffer hours 1, hold minutes 15, driver food ৳500/day, sandbox on, store id `testbox`, store password `qwerty`.
- Booking statuses: `pending_payment`, `confirmed`, `completed`, `cancelled`, `expired`, `needs_refund`.
- Payment statuses: `initiated`, `paid`, `failed`, `cancelled`.
- Secrets from environment (`SECRET_KEY`, `DATABASE_URL`, `CLOUDINARY_URL`, `EMAIL_*`, `DEBUG`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `SITE_URL`).
- Customers only ever see "Booked" for other people's bookings.
- Payment state changes only after server-side SSLCommerz validation.

## Review Focus

1. End before start, start in the past, or shorter than min hours → form error, no booking created.
2. Two customers starting payment for overlapping slots at the same moment → only the first gets a hold; second sees "no longer available".
3. Success callback and IPN both arrive (or success arrives twice) → booking confirmed once, one email, no error.
4. Payment success arrives after hold expired and slot was taken by someone else → booking `needs_refund`, visible in dashboard.
5. Admin cancels a confirmed booking or adds a blocked period → calendar and availability reflect it immediately.

---

## File Structure

```
manage.py
requirements.txt, pytest.ini, .env.example, build.sh, render.yaml, Procfile, README.md
config/          settings.py, urls.py, wsgi.py
core/            models.py (SiteSettings), context_processors.py, views.py (home), admin.py
cars/            models.py (Car, CarImage, BlockedPeriod), views.py (detail, busy_json), admin.py
bookings/        models.py (Booking), pricing.py, availability.py, forms.py, views.py (quote, create, my_bookings, detail), emails.py
payments/        models.py (Payment), sslcommerz.py, views.py (start, success, fail, cancel, ipn)
accounts/        forms.py (SignupForm), views.py (signup), models.py (Profile with phone)
dashboard/       views.py, forms.py, urls.py (staff only)
core/management/commands/seed_demo.py
templates/       base.html, home.html, cars/, bookings/, payments/, accounts/, dashboard/
tests/           test_pricing.py, test_availability.py, test_booking_views.py, test_payments.py, test_dashboard.py, test_accounts.py
```

---

### Task 1: Project scaffold, settings, SiteSettings

**Files:** Create `requirements.txt`, `pytest.ini`, `.env.example`, `.gitignore`, `config/*`, `core/*`, `templates/base.html`, `templates/home.html`, `tests/test_core.py`

**Interfaces:**
- Produces: `core.models.SiteSettings.load() -> SiteSettings` (get-or-create pk=1); fields `business_name, phone, whatsapp, email, address, about, advance_percent (int), driver_food_per_day (Decimal), min_hours (int), buffer_hours (int), hold_minutes (int), ssl_store_id, ssl_store_password, ssl_sandbox (bool)`. Context processor `core.context_processors.site` → `{"site": SiteSettings.load()}`. URL name `home`.

- [ ] **Step 1:** Create venv, `pip install django requests whitenoise gunicorn dj-database-url python-dotenv pillow pytest pytest-django`, `django-admin startproject config .`, `startapp core`; freeze `requirements.txt`.
- [ ] **Step 2: Failing test** `tests/test_core.py`:
  - `test_site_settings_load_creates_defaults`: `s = SiteSettings.load(); assert s.pk == 1 and s.advance_percent == 30 and s.ssl_store_id == "testbox"`; second `load()` returns same pk and `SiteSettings.objects.count() == 1`.
  - `test_home_page_ok`: `client.get(reverse("home")).status_code == 200` and business name in content.
- [ ] **Step 3:** Run `pytest tests/test_core.py -v` → FAIL.
- [ ] **Step 4:** Implement settings (env via dotenv, dj-database-url default sqlite, whitenoise, `TIME_ZONE`, `MEDIA_*`, templates dir, context processor, `LOGIN_URL="login"`), SiteSettings model + admin, `base.html` (Tailwind CDN, nav, footer with contact, messages), `home.html`.
- [ ] **Step 5:** `pytest -v` → PASS; `python manage.py check` clean.
- [ ] **Step 6:** Commit `feat: django scaffold and site settings`.

### Task 2: Cars, photos, blocked periods, public pages

**Files:** Create `cars/*`, `templates/cars/detail.html`, card partial; modify `templates/home.html`; test `tests/test_cars.py`

**Interfaces:**
- Produces: `Car(name, brand, model_year, seats, has_ac, fuel_type, transmission, description, hourly_rate, daily_rate, main_image, is_active, slug)`; `CarImage(car FK related_name="images", image)`; `BlockedPeriod(car FK nullable = all cars, start, end, reason)`. URL names `car_detail` (slug).

- [ ] **Step 1: Failing tests:** `test_home_lists_only_active_cars` (inactive car name absent); `test_car_detail_shows_prices` (contains formatted `৳500` and `৳4,000`); `test_inactive_car_detail_404`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement models (slug auto from name), admin with CarImage inline, home cards, detail page (gallery, specs, price table, placeholders for calendar and booking form). Add template filter `taka` in `core/templatetags/money.py` (`৳` + intcomma, no decimals when whole).
- [ ] **Step 4:** Run → PASS. Commit `feat: cars and public pages`.

### Task 3: Pricing

**Files:** Create `bookings/pricing.py`; test `tests/test_pricing.py`

**Interfaces:**
- Produces: `quote(car, start: datetime, end: datetime, driver_food_by_customer: bool, settings: SiteSettings) -> Quote` where `Quote` is a frozen dataclass `(hours:int, full_days:int, extra_hours:int, rent:Decimal, driver_food:Decimal, food_days:int, total:Decimal, advance:Decimal, due_later:Decimal)`.

Algorithm (not determined by signature):
```
hours = ceil((end - start).total_seconds() / 3600)
full_days, extra_hours = divmod(hours, 24)
rent = full_days*daily + min(extra_hours*hourly, daily)
food_days = number of distinct Dhaka-local dates in [start, end - 1s]
driver_food = food_days * driver_food_per_day if driver_food_by_customer else 0
advance = ceil(total * advance_percent / 100)   # whole taka
```

- [ ] **Step 1: Failing tests** (car hourly 500, daily 4000, food 500, 30%):
  - 12h same day, food yes → rent 4000 (capped: 12×500=6000→4000), food 500, total 4500, advance 1350, due 3150.
  - 5h, food no → rent 2500, food 0, total 2500, advance 750.
  - 26h from 09:00 day1 → rent 4000+1000=5000, food_days 2.
  - 4h30m → hours 5.
  - 21:00 → 03:00 next day (6h) → food_days 2.
  - advance rounding: total 2501 at 30% → 751.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** PASS. **Step 5:** Commit `feat: pricing rules`.

### Task 4: Booking model and availability

**Files:** Create `bookings/models.py`, `bookings/availability.py`; test `tests/test_availability.py`

**Interfaces:**
- Produces: `Booking(customer FK User, car FK, start, end, pickup_location, destination, trip_note, driver_food_by_customer, rent, driver_food, total, advance, status, hold_expires_at, created_at, rest_collected bool)`; `Booking.code` property (e.g. `BK000123`).
- `busy_periods(car, window_start=None, window_end=None) -> list[tuple[datetime, datetime, str]]` (label `"Booked"`/`"Unavailable"`, padded by buffer hours).
- `is_available(car, start, end, exclude_booking_id=None) -> bool`.
- `create_hold(*, customer, car, start, end, form_data: dict, quote: Quote) -> Booking` — inside `transaction.atomic()`, `select_for_update()` on the Car row, re-checks `is_available`, raises `SlotUnavailable` otherwise; status `pending_payment`, `hold_expires_at = now + hold_minutes`.
- `expire_stale_holds() -> int` — marks expired `pending_payment` rows `expired`; called at the start of `is_available` and `busy_periods`.

- [ ] **Step 1: Failing tests:** overlap with confirmed → unavailable; touching within buffer (ends 10:00, new starts 10:30, buffer 1h) → unavailable; starts 11:00 → available; live hold blocks, expired hold doesn't and gets status `expired`; cancelled doesn't block; BlockedPeriod with `car=None` blocks all cars; `create_hold` twice same slot → second raises `SlotUnavailable`.
- [ ] **Step 2:** FAIL. **Step 3:** Implement + admin registration. **Step 4:** PASS. **Step 5:** Commit `feat: booking model and availability`.

### Task 5: Accounts

**Files:** Create `accounts/*`, `templates/registration/login.html`, `templates/accounts/signup.html`; test `tests/test_accounts.py`

**Interfaces:**
- Produces: `Profile(user O2O related_name="profile", phone)`; URL names `signup`, `login`, `logout` (Django auth views). Signup fields: full name, phone (BD format `01XXXXXXXXX`, 11 digits), email (unique), password1/2; logs user in and redirects to `next` or `home`.

- [ ] **Step 1: Failing tests:** signup creates user + profile phone and logs in; invalid phone `12345` → form error; duplicate email → error; login page renders.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. **Step 5:** Commit `feat: customer accounts`.

### Task 6: Booking flow pages

**Files:** Create `bookings/forms.py`, `bookings/views.py`, `bookings/urls.py`, `templates/bookings/*`; modify `templates/cars/detail.html`; test `tests/test_booking_views.py`

**Interfaces:**
- Consumes: `quote()`, `is_available()`, `create_hold()`.
- Produces: `BookingForm(car)` with `clean()` errors: end ≤ start → "End must be after start"; start < now → "Start time is in the past"; duration < min_hours → "Minimum booking is N hours"; not available → "This car is not available for that time". URLs: `booking_quote` (GET JSON `{ok, errors|quote fields}` used by JS for live breakdown), `booking_create` (POST, login required → on success redirect to `payment_start` with booking id), `my_bookings`, `booking_detail` (owner only, else 404).

- [ ] **Step 1: Failing tests:** anonymous POST → redirect to login; each of the four validation errors → 200 with message and no Booking; valid POST → Booking `pending_payment` with quote amounts and redirect to `/payments/start/<id>/`; quote JSON returns `total` for valid input; another user's booking_detail → 404; my_bookings lists only own.
- [ ] **Step 2:** FAIL. **Step 3:** Implement views + form on detail page with `datetime-local` inputs and small JS that calls `booking_quote` on change and renders the breakdown table (rent, driver food or "You will arrange the driver's food yourself", total, advance, pay later). **Step 4:** PASS. **Step 5:** Commit `feat: booking flow`.

### Task 7: Availability calendar

**Files:** Modify `cars/views.py`, `cars/urls.py`, `templates/cars/detail.html`; test `tests/test_cars.py`

**Interfaces:**
- Produces: URL `car_busy_json` (slug, `?start=&end=` ISO from FullCalendar) → `[{"start", "end", "title": "Booked"|"Unavailable", "color"}]`; no customer data.

- [ ] **Step 1: Failing test:** confirmed booking appears as `"Booked"`, response contains no customer name/phone; blocked period appears `"Unavailable"`.
- [ ] **Step 2:** FAIL. **Step 3:** Implement endpoint + FullCalendar month/week view (mobile-friendly `listWeek` on small screens), legend. **Step 4:** PASS. **Step 5:** Commit `feat: availability calendar`.

### Task 8: SSLCommerz payment

**Files:** Create `payments/*`, `templates/payments/{success,failed,cancelled}.html`; test `tests/test_payments.py`

**Interfaces:**
- Consumes: `Booking`, `SiteSettings`, `is_available`.
- Produces:
  - `sslcommerz.init_session(booking, payment, request) -> str` (GatewayPageURL); POST to `https://sandbox.sslcommerz.com/gwprocess/v4/api.php` or `https://securepay.sslcommerz.com/gwprocess/v4/api.php` with `store_id, store_passwd, total_amount, currency=BDT, tran_id, success_url, fail_url, cancel_url, ipn_url, cus_name, cus_email, cus_phone, cus_add1, cus_city=Dhaka, cus_country=Bangladesh, shipping_method=NO, product_name, product_category=Car Rental, product_profile=general`. Raises `GatewayError` if `status != "SUCCESS"`.
  - `sslcommerz.validate(val_id) -> dict` via `.../validator/api/validationserverAPI.php?val_id=&store_id=&store_passwd=&format=json`.
  - `Payment(booking FK, tran_id unique, amount, status, val_id, raw JSON, created_at, paid_at)`.
  - `confirm_payment(tran_id, val_id) -> Booking` — validates (status `VALID`/`VALIDATED`, `tran_id` and `amount` match), idempotent under `select_for_update`; if booking still pending and hold live or slot still free → `confirmed` and send emails; else → `needs_refund`.
  - Views (csrf_exempt POST for callbacks): `payment_start/<booking_id>` (owner, pending only), `payment_success`, `payment_fail`, `payment_cancel`, `payment_ipn`.

- [ ] **Step 1: Failing tests** (mock `requests.post/get`): start redirects to gateway URL and creates `initiated` Payment; success with valid validation → booking `confirmed`; success called twice → still one confirmation, one email (`len(mail.outbox)` unchanged); amount mismatch in validation → not confirmed, payment `failed`; fail/cancel → booking `cancelled`, payment status set; expired hold with slot taken → `needs_refund`; expired hold but slot free → `confirmed`.
- [ ] **Step 2:** FAIL. **Step 3:** Implement; emails in `bookings/emails.py` `send_confirmation(booking)` to customer and owner. **Step 4:** PASS. **Step 5:** Commit `feat: sslcommerz advance payment`.

### Task 9: Owner dashboard

**Files:** Create `dashboard/*`, `templates/dashboard/*`; test `tests/test_dashboard.py`

**Interfaces:**
- Consumes: all models.
- Produces: URLs under `/dashboard/` (all `staff_member_required`): `dash_home` (today/upcoming bookings, sum of paid advances this month, needs_refund alerts), `dash_cars`, `dash_car_add`, `dash_car_edit` (with extra photo upload/delete), `dash_bookings` (filter `?status=`), `dash_booking_detail` with POST actions `complete`, `cancel`, `rest_collected`, `dash_blocks` (add/delete), `dash_settings`.

- [ ] **Step 1: Failing tests:** customer user GET `/dashboard/` → redirect to login; staff → 200; add car via form creates Car; cancel action sets `cancelled` and `is_available` becomes True for that slot; add BlockedPeriod makes slot unavailable; settings form updates `advance_percent`.
- [ ] **Step 2:** FAIL. **Step 3:** Implement with a sidebar layout (collapses on mobile), "Dashboard" link in nav for staff. **Step 4:** PASS. **Step 5:** Commit `feat: owner dashboard`.

### Task 10: Deploy, seed, docs

**Files:** Create `core/management/commands/seed_demo.py`, `build.sh`, `render.yaml`, `Procfile`, `README.md`, `static/img/placeholder-car*.svg`; modify `config/settings.py`, `requirements.txt` (+ `psycopg[binary]`, `django-cloudinary-storage`, `cloudinary`)

- [ ] **Step 1:** Production settings: `DEBUG` from env, `ALLOWED_HOSTS`/`CSRF_TRUSTED_ORIGINS` from env (plus `RENDER_EXTERNAL_HOSTNAME`), secure cookies + `SECURE_PROXY_SSL_HEADER` when not DEBUG, Cloudinary media storage when `CLOUDINARY_URL` set, SMTP when `EMAIL_HOST` set else console.
- [ ] **Step 2:** `seed_demo`: creates SiteSettings, 2 placeholder cars (Toyota Noah 7 seats ৳500/৳4,000; Toyota Axio 4 seats ৳400/৳3,000), and a staff user from `ADMIN_USERNAME/ADMIN_EMAIL/ADMIN_PASSWORD` env if set. Idempotent.
- [ ] **Step 3:** `build.sh` (pip install, collectstatic, migrate, seed_demo), `render.yaml` (web service + free Postgres), README: local setup, test cards for sandbox, deploy on Render step by step, going live with SSLCommerz.
- [ ] **Step 4:** Verify: `pytest -v` all pass; `DEBUG=False python manage.py check --deploy` no errors besides HSTS notes; run server, click through signup → book → sandbox pay → confirmed → dashboard shows it.
- [ ] **Step 5:** Commit `chore: deployment and docs`.
