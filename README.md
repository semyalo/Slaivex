# SLAIVX HUB — Complete Development Package

## What this package contains
- `app.py`: Flask backend and server-rendered frontend.
- `templates/`, `static/`: responsive storefront, admin/customer screens, CSS/JS, PWA assets.
- `brand-assets/slaivx-hub-logo-circle.png`: supplied SLAIVX logo artwork copied unchanged.
- `android/`: Android Studio WebView wrapper source for a future APK.
- `desktop_launcher.py`, `BUILD_EXE.bat`: Windows desktop wrapper and PyInstaller build instructions.
- `docs/`: deployment, security, and operating guides.
- `presentations/`: PowerPoint and PDF learning guides (APK, EXE, hosting, and system overview).

## Start locally on Windows 11
1. Extract the ZIP to a normal writable folder (not inside the ZIP preview).
2. Install Python 3.11 or 3.12 from python.org. Enable **Add Python to PATH**.
3. Open the extracted folder and double-click `run_windows.bat`.
4. On first launch, the app creates `instance/slaivx.db` and eight sample catalogue entries.
5. Open `http://127.0.0.1:5000` in Chrome or Edge.
6. If `ADMIN_PASSWORD` was left blank, the first administrator password is generated and printed once in the console. Keep it private and change it after sign-in. Admin email: `admin@slaivx.ug`.

Before first real use, edit `.env` and set a unique `ADMIN_PASSWORD` (12+ characters) and a long random `SECRET_KEY`. If the database already exists, changing `ADMIN_PASSWORD` does not reset the existing admin password.

## Main features
- Responsive electronics storefront and category navigation.
- Product search, product details, inventory/stock display.
- Shopping cart add/update/remove.
- Customer registration, sign-in, account and order history.
- Checkout with stock re-check inside a database transaction.
- Admin dashboard: product create/edit/hide, image upload, order list and order status updates.
- Customer/admin in-app notifications.
- PWA manifest and service worker. Static assets are cached; live catalogue, login, account and checkout pages are network-only.
- Android WebView source and Windows desktop wrapper source.

## Important limits — read before taking real orders
- Checkout currently records **Cash on Delivery** orders only. No MTN Mobile Money, Airtel Money, card or bank payment is processed.
- Sample products, prices and stock are demo data. Replace them with real inventory and verify every price.
- There is no Google sign-in, email verification, password reset, SMS/email delivery, refund workflow, courier integration, tax engine or automated delivery-fee calculation.
- Notifications are in-app only.
- SQLite is used on a persistent disk and is suitable for a small single-server launch. It is not a horizontally scaled database. For high traffic/multiple app servers, migrate to PostgreSQL and move images to object storage.
- The PWA is online-first. Only static files and the offline information page are cached; customers cannot place or view live orders offline.
- The Android project is source code, not an APK. It needs the final public HTTPS website URL and Android SDK/Gradle.
- The EXE build is source/build instructions, not a Windows-signed installer. Build it on Windows.
- No production deployment or real payment test has been performed from this package.

## Security included
- CSRF protection for all POST forms.
- Password hashing, 12-character minimum for new accounts, secure session cookie defaults.
- Admin-only routes and validation of order status/product category.
- Image content validation and re-encoding; 8 MB request limit.
- Basic per-process login/register rate limits (configure Redis for multi-worker production).
- Security headers and refusal to start in production without `SECRET_KEY`.
- HTTPS certificate validation in the Android WebView.

For a Linux VPS install, use `requirements-server.txt` (Flask + Gunicorn). For Windows desktop packaging, use `requirements-windows.txt` (adds Waitress, pywebview and PyInstaller). `requirements.txt` contains the core web-app dependencies.\n\nThis is a development-ready, self-hostable starting package, not a claim of a completed independent penetration test or payment certification. Complete the checklist in `docs/PRODUCTION_CHECKLIST.md` before accepting public orders.

## Optional smoke tests
Install `requirements-dev.txt`, then run `pytest -q` from the project folder. These are basic route/flow checks; they do not replace device, concurrency, payment or security testing.
