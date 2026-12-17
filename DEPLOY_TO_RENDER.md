# Deploy SLAIVX HUB to Render

This project uses Flask + SQLite and stores product uploads on disk. The included `render.yaml` configures a paid Render web service with a persistent 1 GB disk mounted at `/var/data`. Do not deploy this SQLite version on a free Render web service: its filesystem is ephemeral and the database/uploads can be lost.

## 1. Put the project in GitHub
1. Sign in to GitHub and create a **private** repository named `slaivx-hub`.
2. Extract this ZIP on your computer.
3. Upload the *contents* of the `SLAIVX_HUB_COMPLETE` folder into the repository (including `render.yaml`, `app.py`, `templates`, `static`, and `requirements-server.txt`).
4. Do not upload `.env`, database files, backups, passwords, or signing keys. The `.gitignore` already excludes the local `.env` and database.

## 2. Deploy on Render
1. Sign in to Render and connect your GitHub account.
2. Choose **New + → Blueprint** and select the private `slaivx-hub` repository.
3. Render reads `render.yaml`. Review the service before creating it. It uses the Starter paid web-service plan and a 1 GB persistent disk; confirm the current total price in the dashboard before accepting.
4. Create the service and wait for the first deployment to finish.
5. Open the service's **Environment** page. Reveal/copy the generated `ADMIN_PASSWORD` securely. The initial administrator email is `admin@slaivx.ug`. Never share the password in chat or commit it to GitHub.
6. Open the generated `https://...onrender.com` address. Confirm `/health` returns `{"status":"ok","service":"SLAIVX HUB"}` and test registration, login, product browsing and a test Cash-on-Delivery order.
7. Sign in to the admin dashboard and change the initial administrator password immediately.

## 3. Important before accepting real orders
- Replace all sample products, prices and stock with verified inventory.
- Confirm delivery coverage, delivery charges, returns, privacy and contact information.
- This build accepts Cash on Delivery only; MTN MoMo/Airtel Money/card payments are not integrated.
- Set up off-site backups for the SQLite database and uploads. A persistent disk is not a backup.
- Do not switch to multiple Gunicorn workers or multiple service instances with this SQLite setup.

## 4. APK
After the HTTPS website is live and tested, update `android/app/src/main/java/ug/slaivx/hub/MainActivity.java` so `START_URL` is the exact Render HTTPS address. Then build and test the APK using Android Studio and the Android SDK. The APK wrapper alone is not the backend; it loads this hosted website.
