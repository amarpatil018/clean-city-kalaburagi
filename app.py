
from flask import (
    Flask, render_template, request,
    redirect, url_for, flash, session, Response
)
import sqlite3
import os
import uuid
import csv
from io import StringIO

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)
from werkzeug.utils import secure_filename


# ==================================================
# FLASK CONFIGURATION
# ==================================================

app = Flask(__name__)

app.secret_key = os.environ.get(
    "SECRET_KEY",
    "clean-city-kalaburagi-dev-secret-key"
)

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024  # 8 MB

# Admin credentials
# Default login:
# Username: admin
# Password: admin123
#
# You can change these using environment variables later.
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin").strip()
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")

# Use absolute paths so Flask always uses the database and
# uploads folder inside this project, even if launched elsewhere.
BASE_DIR = os.path.abspath(os.path.dirname(__file__))

DATABASE = os.path.join(BASE_DIR, "database.db")
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

os.makedirs(UPLOAD_FOLDER, exist_ok=True)


# ==================================================
# DATABASE CONNECTION
# ==================================================

def get_db_connection():
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


# ==================================================
# CREATE DATABASE TABLES
# ==================================================

def create_database():
    connection = get_db_connection()

    connection.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS complaints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            category TEXT NOT NULL,
            description TEXT NOT NULL,
            photo TEXT NOT NULL,
            location TEXT NOT NULL,
            status TEXT DEFAULT 'Pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    connection.commit()
    connection.close()


# ==================================================
# CONSTANTS AND HELPER FUNCTIONS
# ==================================================

ISSUE_CATEGORIES = {
    "Pothole",
    "Streetlight",
    "Garbage",
    "Water Leakage",
    "Damaged Road",
    "Waterlogging"
}

COMPLAINT_STATUSES = {
    "Pending",
    "In Progress",
    "Resolved"
}


def allowed_file(filename):
    return (
        bool(filename)
        and "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


def is_admin_authenticated():
    return bool(session.get("is_admin"))


def is_citizen_authenticated():
    return bool(session.get("user_id"))


def account_redirect(role="citizen", mode="login"):
    return redirect(
        url_for("account", role=role, mode=mode)
    )


def get_complaint_statistics(connection):
    total = connection.execute(
        "SELECT COUNT(*) FROM complaints"
    ).fetchone()[0]

    pending = connection.execute(
        "SELECT COUNT(*) FROM complaints WHERE status = 'Pending'"
    ).fetchone()[0]

    progress = connection.execute(
        "SELECT COUNT(*) FROM complaints WHERE status = 'In Progress'"
    ).fetchone()[0]

    resolved = connection.execute(
        "SELECT COUNT(*) FROM complaints WHERE status = 'Resolved'"
    ).fetchone()[0]

    categories = connection.execute("""
        SELECT category, COUNT(*) AS count
        FROM complaints
        GROUP BY category
        ORDER BY count DESC, category ASC
    """).fetchall()

    return {
        "total": total,
        "pending": pending,
        "progress": progress,
        "resolved": resolved,
        "categories": categories
    }


# ==================================================
# HOME PAGE
# ==================================================

@app.route("/")
def home():
    return render_template("index.html")


# ==================================================
# ONE COMMON ACCOUNT PAGE
# CITIZEN LOGIN + CITIZEN REGISTER + ADMIN LOGIN
# ==================================================

@app.route("/account", methods=["GET", "POST"])
def account():

    selected_role = request.args.get("role", "citizen").lower()
    selected_mode = request.args.get("mode", "login").lower()

    if selected_role not in {"citizen", "admin"}:
        selected_role = "citizen"

    if selected_mode not in {"login", "register"}:
        selected_mode = "login"

    # Already logged-in users should not see the login page.
    if is_admin_authenticated():
        return redirect(url_for("admin_dashboard"))

    if is_citizen_authenticated():
        return redirect(url_for("home"))

    if request.method == "POST":

        role = request.form.get("role", "citizen").strip().lower()
        action = request.form.get("action", "login").strip().lower()

        if role not in {"citizen", "admin"}:
            flash("Invalid account type.", "error")
            return account_redirect()

        # ------------------------------------------
        # ADMIN LOGIN
        # ------------------------------------------

        if role == "admin":

            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")

            if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
                session.clear()
                session["is_admin"] = True
                session["admin_username"] = username

                flash("Welcome to the Admin Dashboard!", "success")
                return redirect(url_for("admin_dashboard"))

            flash("Invalid admin username or password.", "error")
            return account_redirect(role="admin")

        # ------------------------------------------
        # CITIZEN REGISTRATION
        # ------------------------------------------

        if action == "register":

            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")

            if not name or not email or not password:
                flash("Please complete all registration fields.", "error")
                return account_redirect(mode="register")

            if len(name) > 100:
                flash("Name must be 100 characters or fewer.", "error")
                return account_redirect(mode="register")

            if len(password) < 8:
                flash("Password must contain at least 8 characters.", "error")
                return account_redirect(mode="register")

            hashed_password = generate_password_hash(password)

            connection = get_db_connection()

            try:
                connection.execute("""
                    INSERT INTO users (name, email, password)
                    VALUES (?, ?, ?)
                """, (name, email, hashed_password))

                connection.commit()

                flash(
                    "Your account has been created successfully. Please log in.",
                    "success"
                )
                return account_redirect(mode="login")

            except sqlite3.IntegrityError:
                flash("This email address is already registered.", "error")
                return account_redirect(mode="register")

            finally:
                connection.close()

        # ------------------------------------------
        # CITIZEN LOGIN
        # ------------------------------------------

        if action == "login":

            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")

            connection = get_db_connection()

            try:
                user = connection.execute(
                    "SELECT * FROM users WHERE email = ?",
                    (email,)
                ).fetchone()
            finally:
                connection.close()

            if user and check_password_hash(user["password"], password):

                session.clear()
                session["user_id"] = user["id"]
                session["user_name"] = user["name"]

                flash("Welcome back!", "success")
                return redirect(url_for("home"))

            flash("Invalid email or password.", "error")
            return account_redirect(role="citizen", mode="login")

        flash("Invalid account action.", "error")
        return account_redirect()

    return render_template(
        "account.html",
        selected_role=selected_role,
        selected_mode=selected_mode
    )


# ==================================================
# OLD LOGIN URLS - REDIRECT TO COMMON ACCOUNT PAGE
# ==================================================

@app.route("/register")
def register():
    return account_redirect(role="citizen", mode="register")


@app.route("/login")
def login():
    return account_redirect(role="citizen", mode="login")


@app.route("/admin-login")
def admin_login():
    if is_admin_authenticated():
        return redirect(url_for("admin_dashboard"))

    return account_redirect(role="admin", mode="login")


# ==================================================
# CITIZEN LOGOUT
# ==================================================

@app.route("/logout")
def logout():

    if is_admin_authenticated():
        return redirect(url_for("admin_logout"))

    session.clear()
    flash("You have been logged out.", "success")

    return redirect(url_for("home"))


# ==================================================
# ADMIN LOGOUT
# ==================================================

@app.route("/admin-logout")
def admin_logout():

    session.clear()
    flash("Admin session ended.", "success")

    return account_redirect(role="admin", mode="login")


# ==================================================
# REPORT A CIVIC ISSUE
# ==================================================

@app.route("/report", methods=["GET", "POST"])
def report():

    if not is_citizen_authenticated():
        flash("Please log in as a citizen before reporting an issue.", "error")
        return account_redirect(role="citizen", mode="login")

    if request.method == "POST":

        category = request.form.get("category", "").strip()
        description = request.form.get("description", "").strip()
        location = request.form.get("location", "").strip()
        photo = request.files.get("photo")

        if not category or not description or not location:
            flash("Please complete all complaint fields.", "error")
            return redirect(url_for("report"))

        if category not in ISSUE_CATEGORIES:
            flash("Please select a valid issue category.", "error")
            return redirect(url_for("report"))

        if not photo or not photo.filename:
            flash("Please upload a photograph.", "error")
            return redirect(url_for("report"))

        if not allowed_file(photo.filename):
            flash("Please upload a PNG, JPG, JPEG, GIF or WEBP image.", "error")
            return redirect(url_for("report"))

        safe_filename = secure_filename(photo.filename)

        if not safe_filename:
            flash("Invalid image filename.", "error")
            return redirect(url_for("report"))

        unique_filename = f"{uuid.uuid4().hex}_{safe_filename}"
        photo_path = os.path.join(UPLOAD_FOLDER, unique_filename)

        try:
            photo.save(photo_path)

            connection = get_db_connection()

            connection.execute("""
                INSERT INTO complaints
                (user_id, category, description, photo, location)
                VALUES (?, ?, ?, ?, ?)
            """, (
                session["user_id"],
                category,
                description,
                unique_filename,
                location
            ))

            connection.commit()
            connection.close()

        except Exception:
            if os.path.exists(photo_path):
                os.remove(photo_path)

            app.logger.exception("Could not save complaint")
            flash("Something went wrong while submitting your complaint.", "error")
            return redirect(url_for("report"))

        flash("Your complaint has been submitted successfully!", "success")
        return redirect(url_for("my_complaints"))

    return render_template("report.html")


# ==================================================
# CITIZEN - MY COMPLAINTS
# ==================================================

@app.route("/my-complaints")
def my_complaints():

    if not is_citizen_authenticated():
        flash("Please log in to view your complaints.", "error")
        return account_redirect(role="citizen", mode="login")

    connection = get_db_connection()

    try:
        complaints = connection.execute("""
            SELECT *
            FROM complaints
            WHERE user_id = ?
            ORDER BY created_at DESC
        """, (session["user_id"],)).fetchall()
    finally:
        connection.close()

    return render_template(
        "my_complaints.html",
        complaints=complaints,
        user_name=session.get("user_name", "Citizen")
    )


# ==================================================
# ADMIN DASHBOARD
# ==================================================

@app.route("/admin")
def admin_dashboard():

    if not is_admin_authenticated():
        flash("Please log in as an administrator.", "error")
        return account_redirect(role="admin", mode="login")

    connection = get_db_connection()

    try:
        complaints = connection.execute("""
            SELECT
                complaints.*,
                users.name AS user_name,
                users.email AS user_email
            FROM complaints
            JOIN users ON complaints.user_id = users.id
            ORDER BY complaints.created_at DESC
        """).fetchall()

        stats = get_complaint_statistics(connection)

    finally:
        connection.close()

    complaints_json = [dict(row) for row in complaints]

    return render_template(
        "admin.html",
        complaints=complaints,
        complaints_json=complaints_json,
        total_complaints=stats["total"],
        pending_complaints=stats["pending"],
        progress_complaints=stats["progress"],
        resolved_complaints=stats["resolved"],
        category_stats=stats["categories"],
        admin_username=session.get("admin_username", ADMIN_USERNAME)
    )


# ==================================================
# UPDATE COMPLAINT STATUS
# ==================================================

@app.route("/update-status/<int:complaint_id>", methods=["POST"])
def update_status(complaint_id):

    if not is_admin_authenticated():
        flash("Please log in as an administrator.", "error")
        return account_redirect(role="admin")

    status = request.form.get("status", "").strip()

    if status not in COMPLAINT_STATUSES:
        flash("Invalid complaint status.", "error")
        return redirect(url_for("admin_dashboard"))

    connection = get_db_connection()

    try:
        cursor = connection.execute("""
            UPDATE complaints
            SET status = ?
            WHERE id = ?
        """, (status, complaint_id))

        connection.commit()
        updated = cursor.rowcount

    finally:
        connection.close()

    if updated:
        flash(
            f"Complaint #{complaint_id} status updated to {status}.",
            "success"
        )
    else:
        flash(f"Complaint #{complaint_id} was not found.", "error")

    return redirect(url_for("admin_dashboard"))


# ==================================================
# EXPORT COMPLAINTS AS CSV
# ==================================================

@app.route("/admin/export.csv")
def export_complaints_csv():

    if not is_admin_authenticated():
        flash("Please log in as an administrator.", "error")
        return account_redirect(role="admin")

    connection = get_db_connection()

    try:
        rows = connection.execute("""
            SELECT
                complaints.id,
                complaints.category,
                complaints.description,
                complaints.location,
                complaints.status,
                complaints.created_at,
                users.name AS user_name,
                users.email AS user_email
            FROM complaints
            JOIN users ON complaints.user_id = users.id
            ORDER BY complaints.created_at DESC
        """).fetchall()
    finally:
        connection.close()

    output = StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "ID",
        "Category",
        "Description",
        "Location",
        "Status",
        "Created At",
        "Citizen Name",
        "Citizen Email"
    ])

    for row in rows:
        writer.writerow([
            row["id"],
            row["category"],
            row["description"],
            row["location"],
            row["status"],
            row["created_at"],
            row["user_name"],
            row["user_email"]
        ])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition":
                "attachment; filename=kalaburagi_complaints.csv"
        }
    )


# ==================================================
# DELETE COMPLAINT
# ==================================================

@app.route("/delete-complaint/<int:complaint_id>", methods=["POST"])
def delete_complaint(complaint_id):

    if not is_admin_authenticated():
        flash("Please log in as an administrator.", "error")
        return account_redirect(role="admin")

    connection = get_db_connection()

    try:
        complaint = connection.execute(
            "SELECT photo FROM complaints WHERE id = ?",
            (complaint_id,)
        ).fetchone()

        if not complaint:
            flash("Complaint not found.", "error")
            return redirect(url_for("admin_dashboard"))

        connection.execute(
            "DELETE FROM complaints WHERE id = ?",
            (complaint_id,)
        )

        connection.commit()

    finally:
        connection.close()

    photo_name = complaint["photo"]

    if photo_name:
        safe_photo = secure_filename(photo_name)
        photo_path = os.path.join(UPLOAD_FOLDER, safe_photo)

        if os.path.exists(photo_path):
            try:
                os.remove(photo_path)
            except OSError:
                app.logger.warning("Could not remove photo: %s", photo_path)

    flash(f"Complaint #{complaint_id} deleted successfully.", "success")

    return redirect(url_for("admin_dashboard"))


# ==================================================
# ADMIN COMPLAINTS API
# USED BY ADMIN MAP AND LIVE DASHBOARD
# ==================================================

@app.route("/api/complaints")
def api_complaints():

    if not is_admin_authenticated():
        return {"error": "Unauthorized"}, 401

    connection = get_db_connection()

    try:
        rows = connection.execute("""
            SELECT
                complaints.id,
                complaints.category,
                complaints.description,
                complaints.photo,
                complaints.location,
                complaints.status,
                complaints.created_at,
                users.name AS user_name,
                users.email AS user_email
            FROM complaints
            JOIN users ON complaints.user_id = users.id
            ORDER BY complaints.created_at DESC
        """).fetchall()

        stats = get_complaint_statistics(connection)

    finally:
        connection.close()

    return {
        "complaints": [dict(row) for row in rows],
        "categories": [
            dict(row) for row in stats["categories"]
        ],
        "stats": {
            "total": stats["total"],
            "pending": stats["pending"],
            "progress": stats["progress"],
            "resolved": stats["resolved"]
        }
    }


# ==================================================
# HANDLE LARGE FILE UPLOAD ERROR
# ==================================================

@app.errorhandler(413)
def file_too_large(error):
    flash("The image is too large. Please upload an image under 8 MB.", "error")
    return redirect(url_for("report"))


# ==================================================
# RUN APPLICATION
# ==================================================

if __name__ == "__main__":

    create_database()

    print("------------------------------------")
    print("CLEAN CITY - KALABURAGI")
    print("Database ready.")
    print("Open: http://127.0.0.1:5000")
    print("------------------------------------")

    debug_mode = os.environ.get("FLASK_DEBUG", "1") == "1"

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=debug_mode
    )
