# Car Rental Website — Design

Date: 2026-11-28
Status: Draft, waiting for owner approval

## 1. Intent (why)

The owner has two cars that they rent out as a business. Right now customers
have to ask by phone/message which days are free and what it will cost. The
owner wants a website where customers can, on their own and without
confusion:

- see the cars with photos,
- see which days/times each car is booked or free,
- see clearly what a trip will cost (per hour, full day, driver's food),
- say where they want to go,
- book and pay an advance online.

The owner, as admin, needs a separate area to add cars, manage bookings and
change settings. The site must be fully deployable.

**Success:** a customer on a phone can go from "landing on the site" to
"confirmed booking with advance paid" in a few minutes, without calling the
owner, and the owner never gets a double booking.

## 2. Goals, non-goals, anti-goals

**Goals**
- Public car list with photos, price summary, and a booking page per car.
- Availability calendar per car (booked / free).
- Clear cost breakdown before payment.
- Online advance payment through SSLCommerz (sandbox now, live later by
  changing settings only).
- Customer accounts (sign up / log in, "My bookings" page).
- Admin-only dashboard: cars, bookings, blocked dates, settings.
- Ready to deploy (Render or Railway) with a README.

**Non-goals (for now)**
- Native mobile app.
- Automatic refunds through the gateway (owner refunds manually).
- SMS notifications.
- Multi-owner / marketplace features.
- Bangla interface (English UI, prices in ৳ BDT; easy to add later).

**Anti-goals (would be a failure even if it "works")**
- Two customers able to pay for the same car at the same time.
- A customer surprised by the final price (every charge must be visible
  before paying).
- An admin page that needs technical knowledge to use.
- Uploaded car photos disappearing after a redeploy.

## 3. Constraints

- Language: Python. Framework: Django (owner chose option 1).
- Payment: SSLCommerz sandbox (`testbox` / `qwerty` public sandbox
  credentials) until the owner has a merchant account.
- Must work well on mobile phones.
- Hosting: free/cheap PaaS. Render's free disk is wiped on redeploy, so
  uploaded images need persistent storage (see §6.6).
- Local machine: Windows, Python 3.14.

## 4. Approaches considered

| Approach | Trade-off | Decision |
|---|---|---|
| **Django, server-rendered pages** | One project, built-in admin/auth/forms, simplest to deploy and maintain | **Chosen** by owner |
| Django/FastAPI API + React frontend | App-like feel, but two projects, two deploys, more cost and work | Rejected — overkill for 2 cars |
| Flask | Light, but auth, admin, forms all hand-built | Rejected — more work for same result |

## 5. Decisions made with the owner

- Online payment, with an **advance** paid at booking time.
- Sandbox/test mode for now; going live = change keys in Settings.
- Paying the advance **auto-confirms** the booking (no waiting for admin).
  Admin can still cancel; refunds are done manually.
- Advance percentage is set by admin in Settings (default 30%).

## 6. Design

### 6.1 Tech stack
- Django (latest stable that supports Python 3.14), SQLite locally,
  PostgreSQL in production via `DATABASE_URL`.
- Tailwind CSS (CDN build) for a clean, mobile-first look; a little vanilla
  JS; FullCalendar (CDN) for the availability calendar.
- `requests` for SSLCommerz API calls, `whitenoise` for static files,
  `gunicorn` server, `dj-database-url`, `python-dotenv`.
- Optional Cloudinary storage for uploaded images in production.
- Tests with `pytest` + `pytest-django`.

### 6.2 Data model

- **Car**: name, brand/model, year, seats, AC (yes/no), fuel type,
  transmission, description, `hourly_rate`, `daily_rate`, `is_active`,
  main photo.
- **CarImage**: extra photos for a car (gallery).
- **Booking**: customer, car, `start`, `end`, pickup location, destination
  (where the car will be used), trip note, `driver_food_by_customer`
  (yes/no), price breakdown fields (rent, driver food, total), advance
  amount, status, `hold_expires_at`, created time.
  Status: `pending_payment` → `confirmed` → `completed`, or `cancelled` /
  `expired`.
- **Payment**: booking, `tran_id`, amount, status (initiated / paid /
  failed / cancelled), gateway `val_id`, raw gateway response, time.
- **BlockedPeriod**: car (or all cars), start, end, reason — for servicing
  or personal use.
- **SiteSettings** (single row, edited by admin): business name, phone,
  WhatsApp, email, address, about text, advance %, driver food charge per
  day, minimum hours for hourly rent, buffer hours between bookings, payment
  hold minutes, SSLCommerz store ID / password / sandbox on-off.

### 6.3 Pricing rule (shown to customer before paying)
- Customer picks start and end date-time.
- Duration split into **full days (24h)** and **remaining hours**.
- Rent = full days × daily rate + remaining hours × hourly rate, but the
  remaining-hours part is capped at one daily rate (so 20 hours never costs
  more than a full day).
- Minimum booking = "minimum hours" setting (default 3h).
- Driver food: if customer chooses to pay it, add
  `driver food per day × number of calendar days touched`; if not, show
  "You will arrange the driver's food yourself."
- Advance = total × advance % (rounded up to whole taka). Remaining is
  paid on the day.
- The breakdown updates live on the booking page and is recalculated on
  the server (server is the source of truth).

### 6.4 Availability & no double booking
- A car is busy for a period if it overlaps a `confirmed` booking, a
  `pending_payment` booking whose hold has not expired, or a
  BlockedPeriod — each padded by the buffer hours setting.
- When a customer clicks "Pay advance", the booking is created as
  `pending_payment` with a hold (default 15 min) inside a database
  transaction that re-checks overlap. Others then see that slot as busy.
- Expired holds are ignored by the check and marked `expired` lazily (on
  next check), so no background worker is needed.
- Calendar: JSON endpoint per car returns busy periods; FullCalendar shows
  them in red, free time is blank. Customers never see other customers'
  details — only "Booked".

### 6.5 Payment flow (SSLCommerz)
1. Booking created (pending) → server calls SSLCommerz session API with
   amount = advance, unique `tran_id`, customer info, and success / fail /
   cancel / IPN URLs.
2. Customer is redirected to the SSLCommerz page (bKash, Nagad, card, etc.
   in sandbox).
3. On success callback **and** IPN, the server calls SSLCommerz's
   validation API with `val_id`, checks amount and `tran_id`, then marks
   Payment `paid` and Booking `confirmed`. Idempotent — safe if both
   callbacks arrive.
4. Fail / cancel → Payment failed, booking released (`cancelled`), customer
   sees a clear message and can try again.
5. If a payment succeeds after the hold expired and the slot is now taken,
   the booking is marked for admin attention ("paid but conflicting —
   refund needed") instead of being silently lost.

### 6.6 Images in production
- Locally: saved in `media/`.
- Production: if `CLOUDINARY_URL` is set, images go to Cloudinary (free
  tier) so they survive redeploys. README explains both options (Cloudinary
  or a paid Render disk).

### 6.7 Pages

**Customer**
- Home: hero, business info, the cars as cards (photo, name, seats, AC,
  "৳X/hour · ৳Y/day"), "How it works" in 3 steps, contact/WhatsApp button.
- Car detail: photo gallery, specs, price table, availability calendar,
  booking form (start, end, pickup, destination, trip note, driver food
  yes/no) with live cost breakdown → "Pay advance ৳N".
- Login / Sign up (name, phone, email, password).
- My bookings: list with status, amounts paid and due, payment receipt
  page.
- Payment result pages: success / failed / cancelled.

**Admin (staff users only, separate `/dashboard/` area)**
- Overview: today's and upcoming bookings, money received (advance), cars.
- Cars: add / edit / hide, upload photos, set hourly and daily rate.
- Bookings: list with filters (upcoming, pending, cancelled), detail view,
  actions — mark completed, cancel, mark "rest amount collected".
- Blocked periods: add/remove (car servicing, personal use).
- Settings: all SiteSettings fields, including payment keys and sandbox
  switch.
- Django's built-in `/admin/` also stays available as a fallback.

Text sketch, car detail on a phone:

```
[ photo gallery ]
Toyota Noah 2018 · 7 seats · AC
৳500 / hour   ৳4,000 / day

[ Calendar: Nov 2026 — red = booked ]

Start  [29 Nov, 09:00]   End [29 Nov, 21:00]
Pickup [Mirpur 10      ]
Where  [Cox's Bazar trip]
Driver's food: (•) I'll pay ৳500/day  ( ) I'll arrange it

Rent (12h)          ৳4,000
Driver food         ৳500
Total               ৳4,500
Advance (30%)       ৳1,350   ← pay now
Pay on the day      ৳3,150
[  Pay advance ৳1,350  ]
```

### 6.8 Notifications
- Email to owner and customer on confirmed booking (console backend by
  default; real SMTP via environment variables).

### 6.9 Security
- Admin area requires `is_staff`; customers only see their own bookings.
- Payment status changed only after server-side validation with
  SSLCommerz, never from callback data alone.
- Secrets (Django secret key, DB URL, Cloudinary) from environment
  variables; payment keys stored in SiteSettings (admin-only).
- `DEBUG=False`, secure cookies, allowed hosts in production settings.

### 6.10 Deployment
- `requirements.txt`, `Procfile`/`render.yaml`, `build.sh` (install,
  collectstatic, migrate), `.env.example`, README with step-by-step Render
  deploy and "how to go live with SSLCommerz".
- Management command to create the first admin and seed the two cars with
  placeholder data/images.

### 6.11 Testing
- Unit tests: pricing rule, overlap/availability check, hold expiry.
- Payment: success/IPN validation (mocked SSLCommerz), idempotency, fail
  and cancel paths.
- Access: customers cannot see admin pages or others' bookings.
- Manual run in the browser against the SSLCommerz sandbox.

## 7. Builder's calls (made by Claude, owner can override)

- Rent always includes a driver (common in Bangladesh); no self-drive
  option.
- Driver food is charged per calendar day touched, one flat amount.
- Default settings: advance 30%, min 3 hours, 1 hour buffer between
  bookings, 15 min payment hold, driver food ৳500/day — all editable.
- Customers must create an account to book (so "My bookings" works).
- Admin can't edit a confirmed booking's dates in v1 — cancel and rebook.
- English UI, BDT currency, Asia/Dhaka timezone.

## 8. Left to the builder
- Exact visual styling, colors, wording.
- Folder/app structure inside the Django project.
