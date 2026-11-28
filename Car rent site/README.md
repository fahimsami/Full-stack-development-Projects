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

**Step 1: get the project onto GitHub.** Render needs `requirements.txt`, `build.sh`
and `render.yaml` at the top of the repository. Choose one path.

**(a) Recommended: give the project its own GitHub repository.**

1. Create an empty repository on GitHub (no README), for example `car-rental`.
2. Copy the `Car rent site` folder somewhere else, open PowerShell inside the copy, and run
   (replace the address with your repository's):

   ```powershell
   git init
   git add .
   git commit -m "Car rental site"
   git branch -M main
   git remote add origin https://github.com/YOUR-NAME/car-rental.git
   git push -u origin main
   ```

3. In Render choose **New + > Blueprint**, pick that repository. Render reads
   `render.yaml` and creates the web service and the free database for you.
4. When asked, fill in `ADMIN_EMAIL` and `ADMIN_PASSWORD` (your owner login) and
   and the photo storage variables from **Car photos storage** below (required).
5. Press **Apply**.

**(b) Alternative: keep the project inside your existing repository.**

1. In Render create a PostgreSQL database first (**New + > PostgreSQL**, free plan) and
   copy its **Internal Database URL**.
2. Choose **New + > Web Service**, pick your repository, and set:
   - Root Directory: `Car rent site`
   - Runtime: Python 3
   - Build Command: `bash build.sh`
   - Start Command: `gunicorn config.wsgi:application --workers 2 --threads 4 --timeout 60`
3. Add these environment variables:

   | Variable | Value |
   | --- | --- |
   | `PYTHON_VERSION` | `3.14.0` |
   | `DATABASE_URL` | the Internal Database URL from step 1 |
   | `SECRET_KEY` | a long random text (50+ characters) |
   | `DEBUG` | `False` |
   | `ALLOWED_HOSTS` | `.onrender.com` |
   | `ADMIN_EMAIL` | your owner login email |
   | `ADMIN_PASSWORD` | your owner login password |

4. Press **Create Web Service**.

**Step 2: after the first build** (a few minutes). It installs everything, runs
migrations, and adds the demo cars and your owner login automatically (`build.sh`).
The demo cars are only added when there are no cars at all, so cars you delete or
rename will not come back.

1. Open the Render address, log in, and go to `/dashboard/`.
2. In **Dashboard > Settings**, enter your phone, WhatsApp, email and address. In
   **Dashboard > Cars**, edit the demo cars or add your own.

Using your own domain: in Render open the service > Settings > Custom Domains. Then add
your domain to the `ALLOWED_HOSTS` environment variable (comma separated, for example
`.onrender.com,www.yourdomain.com`), add `https://www.yourdomain.com` to
`CSRF_TRUSTED_ORIGINS`.

Notes on the free plan: the site sleeps after 15 minutes without visitors (the first
visit then takes about a minute), and free Render databases expire after 30 days
unless you upgrade. Upgrade the database before you take real bookings.

### Sending emails (recommended)

Without email settings, confirmation emails are only written to the Render log. Add
these environment variables in Render to send real emails (any SMTP provider, for
example Gmail with an "app password", Brevo, or Mailgun):

`EMAIL_HOST`, `EMAIL_PORT` (587), `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`,
`EMAIL_USE_TLS` (True), `DEFAULT_FROM_EMAIL`.

### Car photos storage (required before you upload photos)

Render's disk is wiped on every deploy and the site does not serve files from it, so
**without a storage bucket, uploaded photos will not show on the live site** (the
dashboard shows a yellow warning until it is set up). Set up a free S3-compatible
bucket such as **Cloudflare R2** before you upload any photos:

1. In Cloudflare open **R2 > Create bucket** and give it a name.
2. Open the bucket's **Settings** and enable the **Public Development URL**
   (`pub-xxxx.r2.dev`), or attach a custom domain. Note this public host.
3. In **R2 > Manage API tokens** create an API token with **Object Read & Write**
   permission for that bucket. Copy the Access Key ID and Secret Access Key.
4. Note your account's S3 endpoint: `https://<account-id>.r2.cloudflarestorage.com`.
5. In Render open the service > **Environment** and add:

   | Variable | Value |
   | --- | --- |
   | `AWS_STORAGE_BUCKET_NAME` | your bucket name |
   | `AWS_ACCESS_KEY_ID` | the token's access key |
   | `AWS_SECRET_ACCESS_KEY` | the token's secret |
   | `AWS_S3_ENDPOINT_URL` | `https://<account-id>.r2.cloudflarestorage.com` |
   | `AWS_S3_CUSTOM_DOMAIN` | the public host from step 2, for example `pub-xxxx.r2.dev` |

6. Save (Render redeploys), then upload your photos in **Dashboard > Cars**. On your
   own computer you can leave `AWS_STORAGE_BUCKET_NAME` empty to keep photos on disk.

The site uses `django-storages` (S3 / Cloudflare R2) for photo storage.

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
  then cancel the booking here. If a booking is paid twice, the dashboard home shows a
  **Paid twice** alert: refund one of the payments.
- **Cancelling a pending booking**: if you cancel a booking that is still waiting for
  payment and the customer's payment then succeeds, the booking becomes **Confirmed**
  again when the time slot is still free (the customer has paid). If the slot has been
  taken by someone else in the meantime, it shows as **Needs refund** on the dashboard.
- **Cars**: add cars, change prices, upload photos, hide a car.
- **Blocked dates**: block a car (or all cars) for servicing, personal use or holidays.
- **Settings**: phone, WhatsApp, advance percentage, driver food charge, minimum
  hours, buffer between bookings, payment hold time and the SSLCommerz store details.

The Django admin at `/admin/` is also available for advanced edits.

---

## Environment variables

See `.env.example` for the full list with comments. Key ones: `SECRET_KEY` (required
when `DEBUG=False`; Render generates it), `DEBUG`, `ALLOWED_HOSTS`, `DATABASE_URL`,
`ADMIN_EMAIL`, `ADMIN_PASSWORD`.
