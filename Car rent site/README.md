# Car Rental Website

A simple website for renting out cars (with a driver) in Bangladesh.

**What it does**

- Customers browse cars, see which dates are free, and get an instant price quote.
- They create an account (login is by email), pick start and end times, and pay an
  **advance** (default 30%) online through SSLCommerz (bKash, Nagad, cards and so on).
  The rest is paid to you later.
- A car is held for a few minutes (default 15) while the customer pays. If they do not
  pay, it is released automatically.
- Other customers only ever see "Booked" for times that are taken, never who booked.
- You (the owner) get a **dashboard** at `/dashboard/` to manage bookings, cars,
  blocked dates and settings. Emails are sent to you and the customer on every
  confirmed booking.

Built with Django 6.1 and Python 3.14, Tailwind (via CDN), PostgreSQL in production.

---

## 1. Run it on your own Windows computer

You need [Python 3.14](https://www.python.org/downloads/) installed (tick
"Add python.exe to PATH" in the installer). Open **PowerShell** in the project folder.

```powershell
# 1. Create a private Python environment and switch it on
python -m venv .venv
.venv\Scripts\Activate.ps1

# 2. Install the libraries
pip install -r requirements.txt

# 3. Create your settings file
copy .env.example .env
```

Open `.env` in Notepad and set at least:

```
ADMIN_EMAIL=you@example.com
ADMIN_PASSWORD=choose-a-strong-password
```

Then:

```powershell
# 4. Create the database tables
python manage.py migrate

# 5. Add the two demo cars and your owner login
python manage.py seed_demo

# 6. Start the site
python manage.py runserver
```

Open <http://localhost:8000>. Log in at <http://localhost:8000/accounts/login/> with
`ADMIN_EMAIL` and `ADMIN_PASSWORD`, then go to <http://localhost:8000/dashboard/>.

`seed_demo` is safe to run again: it never creates duplicates. Emails are printed in
the PowerShell window instead of being sent (until you set `EMAIL_HOST`, see below).

If PowerShell refuses to run `Activate.ps1`, run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once and try again.

### Run the automatic tests

```powershell
python -m pytest
```

All tests should pass. The tests never contact SSLCommerz.

---

## 2. Try a test payment (sandbox)

The site starts in **sandbox mode** with SSLCommerz's public test shop
(Store ID `testbox`, password `qwerty`). No real money moves.

1. Run the site locally (section 1) and create a customer account.
2. Open a car, choose dates, and press the book button.
3. You are sent to the SSLCommerz **sandbox** payment page. Pick any payment method
   there. The sandbox page shows its own test card and mobile-wallet details, so use
   those exactly as shown on that page.
4. After paying you return to the site and the booking becomes **Confirmed**.
5. Check it in `/dashboard/`.

Payment is only marked as paid after our server asks SSLCommerz to confirm it, so
a customer cannot fake a payment by editing the web address.

Note: SSLCommerz can only send its background notification (the IPN) to a site that
is on the internet. On your own computer the customer's return to the site still
confirms the booking, which is enough for testing.

---

## 3. Put it on the internet with Render

[Render](https://render.com) hosts the site and a free PostgreSQL database.

1. Put this project on GitHub (the `Car rent site` folder must be the repository root,
   or set Render's "Root Directory" to it).
2. In Render choose **New + > Blueprint** and connect your GitHub repo. Render reads
   `render.yaml` and creates the web service and the database for you.
3. When asked, fill in:
   - `ADMIN_EMAIL` and `ADMIN_PASSWORD`: your owner login.
   - `SITE_URL`: the site address, for example `https://car-rental.onrender.com`
     (use your own domain later).
4. Press **Apply**. The first build takes a few minutes. It installs everything, runs
   migrations, and adds the demo cars and your owner login automatically
   (`build.sh`).
5. Open the Render address, log in, and go to `/dashboard/`.
6. In **Dashboard > Settings**, enter your phone, WhatsApp, email and address. In
   **Dashboard > Cars**, edit the demo cars or add your own.

Using your own domain: in Render open the service > Settings > Custom Domains. Then add
your domain to the `ALLOWED_HOSTS` environment variable (comma separated, for example
`.onrender.com,www.yourdomain.com`), add `https://www.yourdomain.com` to
`CSRF_TRUSTED_ORIGINS`, and update `SITE_URL`.

Notes on the free plan: the site sleeps after 15 minutes without visitors (the first
visit then takes about a minute), and free Render databases expire after 30 days
unless you upgrade. Upgrade the database before you take real bookings.

### Sending emails (recommended)

Without email settings, confirmation emails are only written to the Render log. Add
these environment variables in Render to send real emails (any SMTP provider, for
example Gmail with an "app password", Brevo, or Mailgun):

`EMAIL_HOST`, `EMAIL_PORT` (587), `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`,
`EMAIL_USE_TLS` (True), `DEFAULT_FROM_EMAIL`.

### Car photos storage

Render's disk is wiped on every deploy, so photos uploaded in the dashboard would
disappear. Use a free S3-compatible bucket such as **Cloudflare R2**:

1. Create an R2 bucket, make it public (or attach a custom domain), and create an API
   token with read and write access.
2. Add these environment variables in Render:

   | Variable | Value |
   | --- | --- |
   | `AWS_STORAGE_BUCKET_NAME` | your bucket name |
   | `AWS_ACCESS_KEY_ID` | the token's access key |
   | `AWS_SECRET_ACCESS_KEY` | the token's secret |
   | `AWS_S3_ENDPOINT_URL` | `https://<account-id>.r2.cloudflarestorage.com` |
   | `AWS_S3_CUSTOM_DOMAIN` | the public host of the bucket, for example `pub-xxxx.r2.dev` |

3. Redeploy. New uploads now go to the bucket. If `AWS_STORAGE_BUCKET_NAME` is empty,
   photos are stored on local disk (fine for your own computer).

(Cloudinary was not used because its Django package is old and unmaintained, and is
not made for Django 6.)

### HTTPS

When `DEBUG=False` the site redirects to https and uses secure cookies. HSTS is off by
default (`SECURE_HSTS_SECONDS=0`). Once everything works over https you may set it to
`31536000`.

---

## 4. Going live with SSLCommerz (real money)

1. Apply for a **merchant account** at [sslcommerz.com](https://www.sslcommerz.com) and
   complete their verification. They will give you a live **Store ID** and
   **Store Password**.
2. In your site open **Dashboard > Settings**, paste the live Store ID and password, and
   **turn off "Sandbox"**. Save.
3. In the SSLCommerz merchant panel register the IPN (payment notification) URL:
   `https://<your-domain>/payments/ipn/`
4. Make one small real booking yourself to check that it ends as Confirmed.

If anything fails, switch Sandbox back on in Settings and the site returns to test mode
immediately.

---

## 5. Daily use (for the owner)

Log in, then open `/dashboard/`:

- **Home**: today's overview, including any booking that **needs a refund**.
- **Bookings**: new, confirmed and cancelled bookings, customer phone, payment status
  and the amount still due. Mark a booking completed, mark the rest amount as
  collected, or cancel it. If a customer paid after their hold expired, the booking
  shows as **needs refund**: refund the customer from the SSLCommerz merchant panel,
  then cancel the booking here.
- **Cars**: add cars, change prices, upload photos, hide a car.
- **Blocked dates**: block a car (or all cars) for servicing, personal use or holidays.
- **Settings**: phone, WhatsApp, advance percentage, driver food charge, minimum
  hours, buffer between bookings, payment hold time and the SSLCommerz store details.

The Django admin at `/admin/` is also available for advanced edits.

---

## Environment variables

See `.env.example` for the full list with comments. Key ones: `SECRET_KEY` (required
when `DEBUG=False`; Render generates it), `DEBUG`, `ALLOWED_HOSTS`, `DATABASE_URL`,
`SITE_URL`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`.
