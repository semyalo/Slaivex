"""
SLAIVX HUB — Flask storefront and administration.
Development: SQLite on persistent local disk.
Production: use a persistent server/VPS disk, HTTPS reverse proxy, strong secrets and backups.
"""
import os, re, hmac, secrets, sqlite3, logging, uuid, sys
from contextlib import contextmanager
from pathlib import Path
from functools import wraps
from urllib.parse import urlparse
from datetime import timedelta
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort, send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from werkzeug.middleware.proxy_fix import ProxyFix
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from PIL import Image, UnidentifiedImageError
from dotenv import load_dotenv

BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
load_dotenv(BASE / ".env")
INSTANCE = Path(os.environ.get("INSTANCE_PATH", BASE / "instance"))
UPLOAD = Path(os.environ.get("UPLOAD_PATH", BASE / "static" / "uploads"))
DB_PATH = Path(os.environ.get("DATABASE_PATH", INSTANCE / "slaivx.db"))
INSTANCE.mkdir(parents=True, exist_ok=True)
UPLOAD.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
secret = os.environ.get("SECRET_KEY")
if os.environ.get("APP_ENV") == "production" and not secret:
    raise RuntimeError("Set SECRET_KEY in the production environment before starting SLAIVX HUB.")
app.config.update(
    SECRET_KEY=secret or secrets.token_urlsafe(48),
    MAX_CONTENT_LENGTH=8 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("APP_ENV") == "production",
    PERMANENT_SESSION_LIFETIME=timedelta(days=7),
)
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
# Trust one reverse proxy only (e.g. Nginx) for HTTPS forwarding headers.
if os.environ.get("TRUST_PROXY") == "1":
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
limiter = Limiter(get_remote_address, app=app, default_limits=[],
                  storage_uri=os.environ.get("RATELIMIT_STORAGE_URI", "memory://"))
CATEGORIES = ["Phones", "Laptops", "Audio", "Wearables", "Gaming", "Accessories"]
ORDER_STATUSES = ["Pending", "Confirmed", "Processing", "Shipped", "Completed", "Cancelled"]
SEED_PRODUCTS = [
    ("SLAIVX Smartphone X", "Phones", "A premium smartphone for work, photos and entertainment.", 1850000, 8, "", "Best Seller"),
    ("SLAIVX Pro Laptop", "Laptops", "A powerful everyday laptop for study, work and creativity.", 2950000, 5, "", "Hot Deal"),
    ("Wireless Pro Headphones", "Audio", "Comfortable wireless headphones with rich sound.", 680000, 12, "", "New"),
    ("SLAIVX Smart Watch", "Wearables", "A smart watch for notifications and everyday activity.", 950000, 10, "", "Popular"),
    ("Portable Bluetooth Speaker", "Audio", "Portable sound for home, travel and gatherings.", 420000, 14, "", "New"),
    ("Gaming Console", "Gaming", "A home gaming console for immersive entertainment.", 3500000, 4, "", "Hot Deal"),
    ("USB-C Fast Charger", "Accessories", "Compact charging accessory. Check device compatibility.", 85000, 25, "", "SLAIVX Pick"),
    ("Wireless Mouse", "Accessories", "A practical wireless mouse for laptop and desktop use.", 65000, 20, "", "SLAIVX Pick"),
]
ALLOWED_FORMATS = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}

def connect_db():
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=20000")
    return conn

@contextmanager
def db_conn():
    conn = connect_db()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def ensure_column(conn, table, column, definition):
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

def init_db():
    with db_conn() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS users(
          id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
          password_hash TEXT NOT NULL, is_admin INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS products(
          id INTEGER PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL,
          description TEXT NOT NULL DEFAULT '', price INTEGER NOT NULL CHECK(price>=0),
          stock INTEGER NOT NULL DEFAULT 0 CHECK(stock>=0), image TEXT NOT NULL DEFAULT '',
          badge TEXT NOT NULL DEFAULT '', active INTEGER NOT NULL DEFAULT 1,
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS orders(
          id INTEGER PRIMARY KEY, user_id INTEGER, customer_name TEXT NOT NULL,
          email TEXT NOT NULL, phone TEXT NOT NULL, address TEXT NOT NULL,
          notes TEXT NOT NULL DEFAULT '', total INTEGER NOT NULL CHECK(total>=0),
          status TEXT NOT NULL DEFAULT 'Pending', payment_method TEXT NOT NULL DEFAULT 'Cash on delivery',
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          FOREIGN KEY(user_id) REFERENCES users(id));
        CREATE TABLE IF NOT EXISTS order_items(
          id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL, product_id INTEGER,
          product_name TEXT NOT NULL, unit_price INTEGER NOT NULL,
          quantity INTEGER NOT NULL CHECK(quantity>0),
          FOREIGN KEY(order_id) REFERENCES orders(id) ON DELETE CASCADE,
          FOREIGN KEY(product_id) REFERENCES products(id) ON DELETE SET NULL);
        CREATE TABLE IF NOT EXISTS notifications(
          id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, title TEXT NOT NULL,
          message TEXT NOT NULL, seen INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE);
        """)
        # Lightweight migration for the supplied earlier SQLite revisions.
        ensure_column(conn, "orders", "notes", "TEXT NOT NULL DEFAULT ''")
        ensure_column(conn, "orders", "payment_method", "TEXT NOT NULL DEFAULT 'Cash on delivery'")
        if not conn.execute("SELECT 1 FROM users WHERE is_admin=1 LIMIT 1").fetchone():
            admin_pw = os.environ.get("ADMIN_PASSWORD")
            if admin_pw and len(admin_pw) >= 12:
                conn.execute("INSERT INTO users(name,email,password_hash,is_admin) VALUES(?,?,?,1)",
                             ("SLAIVX Administrator", "admin@slaivx.ug", generate_password_hash(admin_pw)))
                logging.warning("Initial admin created: admin@slaivx.ug (password supplied by ADMIN_PASSWORD). Change it after first sign-in.")
            else:
                generated = secrets.token_urlsafe(18)
                conn.execute("INSERT INTO users(name,email,password_hash,is_admin) VALUES(?,?,?,1)",
                             ("SLAIVX Administrator", "admin@slaivx.ug", generate_password_hash(generated)))
                logging.warning("INITIAL ADMIN LOGIN — email: admin@slaivx.ug — temporary password: %s — change it immediately and keep this log private.", generated)
        if not conn.execute("SELECT 1 FROM products LIMIT 1").fetchone():
            conn.executemany(
                "INSERT INTO products(name,category,description,price,stock,image,badge) VALUES(?,?,?,?,?,?,?)",
                SEED_PRODUCTS
            )

init_db()

def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_urlsafe(32)
    return session["_csrf"]

@app.before_request
def csrf_protect():
    if request.method == "POST":
        expected = session.get("_csrf", "")
        supplied = request.form.get("csrf_token", "")
        if not expected or not supplied or not hmac.compare_digest(expected, supplied):
            abort(400, description="Security token missing or expired. Refresh the page and try again.")

@app.after_request
def security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Cache-Control", "no-store")
    if request.is_secure:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response

def get_user():
    uid = session.get("user_id")
    if not uid:
        return None
    with db_conn() as conn:
        return conn.execute("SELECT id,name,email,is_admin FROM users WHERE id=?", (uid,)).fetchone()

@app.context_processor
def inject_globals():
    cart = session.get("cart", {})
    count = sum(int(v) for v in cart.values() if str(v).isdigit())
    if "_csrf" not in session:
        csrf_token()
    uploaded_images = {item.name for item in UPLOAD.iterdir() if item.is_file()}
    return {"current_user": get_user(), "cart_count": count, "csrf_token": session["_csrf"],
            "categories": CATEGORIES, "uploaded_images": uploaded_images}

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please sign in to continue.", "error")
            return redirect(url_for("login", next=request.path))
        return fn(*args, **kwargs)
    return wrapper

def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        u = get_user()
        if not u or not u["is_admin"]:
            abort(403)
        return fn(*args, **kwargs)
    return wrapper

def safe_next(value):
    if not value:
        return url_for("home")
    parsed = urlparse(value)
    if parsed.scheme or parsed.netloc or not value.startswith("/") or value.startswith("//"):
        return url_for("home")
    return value

def valid_email(email):
    return bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email or ""))

def cart_rows(conn=None):
    cart = session.get("cart", {})
    rows, total, clean = [], 0, {}
    own = conn is None
    conn = conn or connect_db()
    try:
        for raw_id, raw_qty in cart.items():
            try:
                pid, qty = int(raw_id), int(raw_qty)
            except (ValueError, TypeError):
                continue
            product = conn.execute("SELECT * FROM products WHERE id=? AND active=1", (pid,)).fetchone()
            if not product or product["stock"] < 1:
                continue
            qty = min(max(qty, 1), product["stock"])
            clean[str(pid)] = qty
            subtotal = qty * product["price"]
            rows.append({"p": product, "qty": qty, "subtotal": subtotal})
            total += subtotal
        session["cart"] = clean
        return rows, total
    finally:
        if own:
            conn.close()

Image.MAX_IMAGE_PIXELS = 20_000_000

def save_uploaded_image(file_storage):
    if not file_storage or not file_storage.filename:
        return ""
    safe_name = secure_filename(file_storage.filename)
    if not safe_name:
        raise ValueError("Choose a valid image file.")
    try:
        image = Image.open(file_storage.stream)
        fmt = image.format
        if fmt not in ALLOWED_FORMATS:
            raise ValueError("Use a PNG, JPG or WEBP image.")
        if image.width * image.height > 20_000_000:
            raise ValueError("Image dimensions are too large. Use an image under 20 megapixels.")
        image.verify()
        file_storage.stream.seek(0)
        image = Image.open(file_storage.stream).convert("RGB")
        image.thumbnail((1800, 1800))
        filename = f"{uuid.uuid4().hex}.{ALLOWED_FORMATS[fmt]}"
        out = UPLOAD / filename
        image.save(out, format={"png":"PNG","jpg":"JPEG","webp":"WEBP"}[ALLOWED_FORMATS[fmt]], quality=88, optimize=True)
        return filename
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ValueError("The uploaded file is not a valid or safely sized image.")

@app.route("/")
def home():
    category = request.args.get("category", "")
    query = request.args.get("q", "").strip()[:80]
    sql = "SELECT * FROM products WHERE active=1"
    args = []
    if category in CATEGORIES:
        sql += " AND category=?"
        args.append(category)
    if query:
        sql += " AND (name LIKE ? OR description LIKE ? OR category LIKE ?)"
        args.extend([f"%{query}%"] * 3)
    with db_conn() as conn:
        products = conn.execute(sql + " ORDER BY id DESC", args).fetchall()
    return render_template("home.html", products=products, category=category, q=query)

@app.route("/product/<int:pid>")
def product(pid):
    with db_conn() as conn:
        product = conn.execute("SELECT * FROM products WHERE id=? AND active=1", (pid,)).fetchone()
    if not product:
        abort(404)
    return render_template("product.html", p=product)

@app.post("/cart/add/<int:pid>")
def add_cart(pid):
    with db_conn() as conn:
        p = conn.execute("SELECT id,stock FROM products WHERE id=? AND active=1", (pid,)).fetchone()
    if not p or p["stock"] < 1:
        flash("This item is currently unavailable.", "error")
    else:
        cart = session.get("cart", {})
        key = str(pid)
        cart[key] = min(int(cart.get(key, 0)) + 1, p["stock"])
        session["cart"] = cart
        flash("Added to your cart.", "success")
    return redirect(url_for("home"))

@app.post("/cart/update")
def update_cart():
    cart = session.get("cart", {})
    with db_conn() as conn:
        for key, value in request.form.items():
            if not key.startswith("qty_"):
                continue
            pid = key[4:]
            try:
                qty = int(value)
            except ValueError:
                qty = 0
            p = conn.execute("SELECT stock FROM products WHERE id=?", (pid,)).fetchone()
            if qty <= 0 or not p:
                cart.pop(pid, None)
            else:
                cart[pid] = min(qty, p["stock"])
    session["cart"] = cart
    flash("Cart updated.", "success")
    return redirect(url_for("cart"))

@app.post("/cart/remove/<int:pid>")
def remove_cart(pid):
    cart = session.get("cart", {})
    cart.pop(str(pid), None)
    session["cart"] = cart
    return redirect(url_for("cart"))

@app.route("/cart")
def cart():
    rows, total = cart_rows()
    return render_template("cart.html", rows=rows, total=total)

@app.route("/checkout", methods=["GET", "POST"])
@login_required
def checkout():
    rows, total = cart_rows()
    if not rows:
        flash("Your cart is empty.", "error")
        return redirect(url_for("home"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()[:100]
        email = request.form.get("email", "").strip().lower()[:254]
        phone = request.form.get("phone", "").strip()[:40]
        address = request.form.get("address", "").strip()[:500]
        notes = request.form.get("notes", "").strip()[:500]
        if not name or not valid_email(email) or not phone or not address:
            flash("Enter your name, a valid email, phone number and delivery address.", "error")
            return redirect(url_for("checkout"))
        conn = connect_db()
        try:
            conn.execute("BEGIN IMMEDIATE")
            rows, total = cart_rows(conn)
            if not rows:
                raise ValueError("Your cart is empty.")
            order_cur = conn.execute(
                "INSERT INTO orders(user_id,customer_name,email,phone,address,notes,total) VALUES(?,?,?,?,?,?,?)",
                (session["user_id"], name, email, phone, address, notes, total)
            )
            order_id = order_cur.lastrowid
            for row in rows:
                p, qty = row["p"], row["qty"]
                cur = conn.execute("UPDATE products SET stock=stock-? WHERE id=? AND active=1 AND stock>=?",
                                   (qty, p["id"], qty))
                if cur.rowcount != 1:
                    raise ValueError(f"Stock changed for {p['name']}. Review your cart and try again.")
                conn.execute(
                    "INSERT INTO order_items(order_id,product_id,product_name,unit_price,quantity) VALUES(?,?,?,?,?)",
                    (order_id, p["id"], p["name"], p["price"], qty)
                )
            admins = conn.execute("SELECT id FROM users WHERE is_admin=1").fetchall()
            for admin in admins:
                conn.execute("INSERT INTO notifications(user_id,title,message) VALUES(?,?,?)",
                             (admin["id"], "New order", f"Order #{order_id} received · UGX {total:,}"))
            conn.commit()
            session["cart"] = {}
            flash(f"Order #{order_id} has been placed. Payment method: Cash on delivery.", "success")
            return redirect(url_for("account"))
        except ValueError as exc:
            conn.rollback()
            flash(str(exc), "error")
            return redirect(url_for("cart"))
        except Exception:
            conn.rollback()
            logging.exception("Checkout failed")
            flash("We could not place your order. Please try again.", "error")
            return redirect(url_for("cart"))
        finally:
            conn.close()
    return render_template("checkout.html", rows=rows, total=total)

@app.route("/register", methods=["GET", "POST"])
@limiter.limit("8 per minute", methods=["POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()[:100]
        email = request.form.get("email", "").strip().lower()[:254]
        password = request.form.get("password", "")
        if not name or not valid_email(email) or len(password) < 12:
            flash("Enter your name, a valid email and a password of at least 12 characters.", "error")
        else:
            try:
                with db_conn() as conn:
                    conn.execute("INSERT INTO users(name,email,password_hash) VALUES(?,?,?)",
                                 (name, email, generate_password_hash(password)))
                flash("Account created. Please sign in.", "success")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("That email already has an account.", "error")
    return render_template("auth.html", mode="register")

@app.route("/login", methods=["GET", "POST"])
@limiter.limit("8 per minute", methods=["POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        with db_conn() as conn:
            u = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if u and u["password_hash"] and check_password_hash(u["password_hash"], password):
            session.clear()
            session.permanent = True
            session["user_id"] = u["id"]
            csrf_token()
            return redirect(safe_next(request.args.get("next")) if request.args.get("next") else
                            (url_for("admin") if u["is_admin"] else url_for("home")))
        flash("Email or password is incorrect.", "error")
    return render_template("auth.html", mode="login")

@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

@app.route("/account/password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        old_password = request.form.get("old_password", "")
        new_password = request.form.get("new_password", "")
        confirm = request.form.get("confirm_password", "")
        with db_conn() as conn:
            record = conn.execute("SELECT password_hash FROM users WHERE id=?", (session["user_id"],)).fetchone()
            if not record or not check_password_hash(record["password_hash"], old_password):
                flash("Current password is incorrect.", "error")
                return redirect(url_for("change_password"))
            if len(new_password) < 12 or new_password != confirm:
                flash("New passwords must match and contain at least 12 characters.", "error")
                return redirect(url_for("change_password"))
            conn.execute("UPDATE users SET password_hash=? WHERE id=?",
                         (generate_password_hash(new_password), session["user_id"]))
        uid = session["user_id"]
        session.clear()
        session.permanent = True
        session["user_id"] = uid
        csrf_token()
        flash("Password changed successfully.", "success")
        return redirect(url_for("account"))
    return render_template("change_password.html")

@app.route("/account")
@login_required
def account():
    with db_conn() as conn:
        orders = conn.execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC", (session["user_id"],)).fetchall()
        order_list = []
        for order in orders:
            item_rows = conn.execute("SELECT product_name,quantity FROM order_items WHERE order_id=? ORDER BY id",
                                     (order["id"],)).fetchall()
            order_list.append({"id": order["id"], "created_at": order["created_at"],
                               "total": order["total"], "status": order["status"], "line_items": item_rows})
        notifications = conn.execute("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 30",
                                      (session["user_id"],)).fetchall()
    return render_template("account.html", orders=order_list, notes=notifications)

@app.route("/admin")
@admin_required
def admin():
    with db_conn() as conn:
        products = conn.execute("SELECT * FROM products ORDER BY id DESC").fetchall()
        orders = conn.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 50").fetchall()
        notes = conn.execute("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 30",
                             (session["user_id"],)).fetchall()
        stats = {
            "products": conn.execute("SELECT COUNT(*) FROM products WHERE active=1").fetchone()[0],
            "orders": conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
            "pending": conn.execute("SELECT COUNT(*) FROM orders WHERE status='Pending'").fetchone()[0],
            "sales": conn.execute("SELECT COALESCE(SUM(total),0) FROM orders WHERE status!='Cancelled'").fetchone()[0],
        }
    return render_template("admin.html", products=products, orders=orders, notes=notes, stats=stats, statuses=ORDER_STATUSES)

@app.route("/admin/product/new", methods=["GET", "POST"])
@app.route("/admin/product/<int:pid>/edit", methods=["GET", "POST"])
@admin_required
def edit_product(pid=None):
    with db_conn() as conn:
        product = conn.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone() if pid else None
    if pid and not product:
        abort(404)
    if request.method == "POST":
        name = request.form.get("name", "").strip()[:120]
        category = request.form.get("category", "")
        description = request.form.get("description", "").strip()[:2000]
        badge = request.form.get("badge", "").strip()[:40]
        try:
            price = int(request.form.get("price", ""))
            stock = int(request.form.get("stock", ""))
        except ValueError:
            price, stock = -1, -1
        if not name or category not in CATEGORIES or price < 0 or stock < 0:
            flash("Check product name, category, price and stock.", "error")
            return redirect(request.url)
        try:
            image = product["image"] if product else ""
            upload = request.files.get("image")
            if upload and upload.filename:
                image = save_uploaded_image(upload)
            values = (name, category, description, price, stock, image, badge)
            with db_conn() as conn:
                if product:
                    conn.execute("UPDATE products SET name=?,category=?,description=?,price=?,stock=?,image=?,badge=? WHERE id=?",
                                 values + (pid,))
                else:
                    conn.execute("INSERT INTO products(name,category,description,price,stock,image,badge) VALUES(?,?,?,?,?,?,?)",
                                 values)
            flash("Product saved.", "success")
            return redirect(url_for("admin"))
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(request.url)
    return render_template("edit_product.html", p=product)

@app.post("/admin/product/<int:pid>/toggle")
@admin_required
def toggle_product(pid):
    with db_conn() as conn:
        conn.execute("UPDATE products SET active=1-active WHERE id=?", (pid,))
    flash("Product visibility updated.", "success")
    return redirect(url_for("admin"))

@app.post("/admin/order/<int:oid>/status")
@admin_required
def set_status(oid):
    status = request.form.get("status")
    if status not in ORDER_STATUSES:
        abort(400)
    try:
        with db_conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            order = conn.execute("SELECT user_id,status FROM orders WHERE id=?", (oid,)).fetchone()
            if not order:
                abort(404)
            if order["status"] != "Cancelled" and status == "Cancelled":
                items = conn.execute("SELECT product_id,quantity FROM order_items WHERE order_id=?", (oid,)).fetchall()
                for item in items:
                    if item["product_id"]:
                        conn.execute("UPDATE products SET stock=stock+? WHERE id=?",
                                     (item["quantity"], item["product_id"]))
            elif order["status"] == "Cancelled" and status != "Cancelled":
                items = conn.execute("SELECT product_id,quantity FROM order_items WHERE order_id=?", (oid,)).fetchall()
                for item in items:
                    if item["product_id"]:
                        cur = conn.execute("UPDATE products SET stock=stock-? WHERE id=? AND stock>=?",
                                           (item["quantity"], item["product_id"], item["quantity"]))
                        if cur.rowcount != 1:
                            raise ValueError("Not enough stock to reopen this cancelled order.")
            conn.execute("UPDATE orders SET status=? WHERE id=?", (status, oid))
            if order["user_id"]:
                conn.execute("INSERT INTO notifications(user_id,title,message) VALUES(?,?,?)",
                             (order["user_id"], "Order update", f"Your order #{oid} is now {status}."))
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("admin"))
    flash("Order status updated.", "success")
    return redirect(url_for("admin"))

@app.route("/offline")
def offline():
    return send_from_directory(BASE / "templates", "offline.html")

@app.route("/media/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(UPLOAD, filename)

@app.route("/manifest.webmanifest")
def manifest():
    return send_from_directory(BASE / "static", "manifest.webmanifest",
                               mimetype="application/manifest+json")

@app.route("/sw.js")
def service_worker():
    response = send_from_directory(BASE / "static", "sw.js", mimetype="application/javascript")
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response

@app.route("/health")
def health():
    return {"status": "ok", "service": "SLAIVX HUB"}

@app.errorhandler(404)
def not_found(error):
    return render_template("404.html"), 404

if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    app.run(host=host, port=port, debug=False)
