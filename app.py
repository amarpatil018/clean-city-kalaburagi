from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, session, Response, jsonify
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from functools import wraps
from pathlib import Path
from io import StringIO
import sqlite3
import os
import uuid
import csv


# --------------------------------------------------
# PROJECT CONFIGURATION
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "database.db"

UPLOAD_FOLDER = BASE_DIR / "static" / "uploads"
UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}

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

ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin").strip()
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")


# --------------------------------------------------
# FLASK APP
# --------------------------------------------------

app = Flask(__name__)

app.secret_key = os.environ.get(
    "SECRET_KEY",
    "replace-this-secret-before-deployment"
)

app.config.update(
    UPLOAD_FOLDER=str(UPLOAD_FOLDER),
    MAX_CONTENT_LENGTH=8 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax"
)


# --------------------------------------------------
# DATABASE CONNECTION
# --------------------------------------------------

def get_db_connection():
    db = sqlite3.connect(str(DATABASE))
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


# --------------------------------------------------
# DATABASE INITIALIZATION
# --------------------------------------------------

def create_database():
    """Create missing tables and add missing optional columns."""

    db = get_db_connection()

    try:
        db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL
            )
        """)

        db.execute("""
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

        columns = {
            row["name"]
            for row in db.execute(
                "PRAGMA table_info(complaints)"
            ).fetchall()
        }

        if "status" not in columns:
            db.execute("""
                ALTER TABLE complaints
                ADD COLUMN status TEXT DEFAULT 'Pending'
            """)

        if "created_at" not in columns:
            db.execute("""
                ALTER TABLE complaints
                ADD COLUMN created_at TIMESTAMP
            """)

            db.execute("""
                UPDATE complaints
                SET created_at = CURRENT_TIMESTAMP
                WHERE created_at IS NULL
            """)

        db.commit()

    finally:
        db.close()


# --------------------------------------------------
# LOGIN PROTECTION
# --------------------------------------------------

def citizen_required(function):

    @wraps(function)
    def wrapper(*args, **kwargs):

        if not session.get("user_id"):
            flash(
                "Please log in as a citizen to continue.",
                "error"
            )

            return redirect(
                url_for("account", role="citizen")
            )

        return function(*args, **kwargs)

    return wrapper


def admin_required(function):

    @wraps(function)
    def wrapper(*args, **kwargs):

        if not session.get("is_admin"):
            flash(
                "Please log in as an administrator.",
                "error"
            )

            return redirect(
                url_for("account", role="admin")
            )

        return function(*args, **kwargs)

    return wrapper


def account_redirect(role="citizen", mode="login"):

    return redirect(
        url_for(
            "account",
            role=role,
            mode=mode
        )
    )


# --------------------------------------------------
# DASHBOARD STATISTICS
# --------------------------------------------------

def get_statistics(db):

    return {
        "total": db.execute(
            "SELECT COUNT(*) FROM complaints"
        ).fetchone()[0],

        "pending": db.execute(
            "SELECT COUNT(*) FROM complaints WHERE status='Pending'"
        ).fetchone()[0],

        "progress": db.execute(
            "SELECT COUNT(*) FROM complaints WHERE status='In Progress'"
        ).fetchone()[0],

        "resolved": db.execute(
            "SELECT COUNT(*) FROM complaints WHERE status='Resolved'"
        ).fetchone()[0],

        "categories": db.execute("""
            SELECT category, COUNT(*) AS count
            FROM complaints
            GROUP BY category
            ORDER BY count DESC
        """).fetchall()
    }


# --------------------------------------------------
# HOME PAGE
# --------------------------------------------------

@app.route("/")
def home():

    return render_template("index.html")


# --------------------------------------------------
# COMMON CITIZEN AND ADMIN ACCOUNT PAGE
# --------------------------------------------------

@app.route("/account", methods=["GET", "POST"])
def account():

    role = request.args.get(
        "role", "citizen"
    ).lower()

    mode = request.args.get(
        "mode", "login"
    ).lower()

    if role not in {"citizen", "admin"}:
        role = "citizen"

    if mode not in {"login", "register"}:
        mode = "login"

    if session.get("is_admin"):
        return redirect(url_for("admin_dashboard"))

    if session.get("user_id"):
        return redirect(url_for("home"))

    if request.method == "POST":

        role = request.form.get(
            "role", "citizen"
        ).lower()

        action = request.form.get(
            "action", "login"
        ).lower()

        # ADMIN LOGIN
        if role == "admin":

            username = request.form.get(
                "username", ""
            ).strip()

            password = request.form.get(
                "password", ""
            )

            if (
                username == ADMIN_USERNAME
                and password == ADMIN_PASSWORD
            ):

                session.clear()

                session["is_admin"] = True
                session["admin_username"] = username

                flash(
                    "Welcome to the Admin Dashboard.",
                    "success"
                )

                return redirect(
                    url_for("admin_dashboard")
                )

            flash(
                "Invalid admin username or password.",
                "error"
            )

            return account_redirect("admin")

        # CITIZEN ACCOUNT
        if role != "citizen":

            flash(
                "Invalid account type.",
                "error"
            )

            return account_redirect()

        # CITIZEN REGISTRATION
        if action == "register":

            name = request.form.get(
                "name", ""
            ).strip()

            email = request.form.get(
                "email", ""
            ).strip().lower()

            password = request.form.get(
                "password", ""
            )

            if not name or not email or not password:

                flash(
                    "Complete all registration fields.",
                    "error"
                )

                return account_redirect(
                    mode="register"
                )

            if len(name) > 100 or len(password) < 8:

                flash(
                    "Name must be 100 characters or fewer "
                    "and password must be at least 8 characters.",
                    "error"
                )

                return account_redirect(
                    mode="register"
                )

            db = get_db_connection()

            try:

                db.execute(
                    """
                    INSERT INTO users (name, email, password)
                    VALUES (?, ?, ?)
                    """,
                    (
                        name,
                        email,
                        generate_password_hash(password)
                    )
                )

                db.commit()

                flash(
                    "Account created. Please log in.",
                    "success"
                )

                return account_redirect()

            except sqlite3.IntegrityError:

                flash(
                    "This email is already registered.",
                    "error"
                )

                return account_redirect(
                    mode="register"
                )

            finally:
                db.close()

        # CITIZEN LOGIN
        email = request.form.get(
            "email", ""
        ).strip().lower()

        password = request.form.get(
            "password", ""
        )

        db = get_db_connection()

        try:

            user = db.execute(
                "SELECT * FROM users WHERE email=?",
                (email,)
            ).fetchone()

        finally:
            db.close()

        if user and check_password_hash(
            user["password"], password
        ):

            session.clear()

            session["user_id"] = user["id"]
            session["user_name"] = user["name"]

            flash(
                "Welcome back!",
                "success"
            )

            return redirect(url_for("home"))

        flash(
            "Invalid email or password.",
            "error"
        )

        return account_redirect()

    return render_template(
        "account.html",
        selected_role=role,
        selected_mode=mode
    )


# --------------------------------------------------
# BACKWARD-COMPATIBLE LOGIN URLS
# --------------------------------------------------

@app.route("/login")
def login():

    return account_redirect("citizen")


@app.route("/register")
def register():

    return account_redirect(
        "citizen",
        "register"
    )


@app.route("/admin-login")
def admin_login():

    return account_redirect("admin")


# --------------------------------------------------
# LOGOUT
# --------------------------------------------------

@app.route("/logout")
def logout():

    session.clear()

    flash(
        "You have been logged out.",
        "success"
    )

    return redirect(url_for("home"))


@app.route("/admin-logout")
def admin_logout():

    session.clear()

    flash(
        "Admin session ended.",
        "success"
    )

    return account_redirect("admin")


# --------------------------------------------------
# REPORT A CIVIC ISSUE
# --------------------------------------------------

@app.route("/report", methods=["GET", "POST"])
@citizen_required
def report():

    if request.method == "POST":

        category = request.form.get(
            "category", ""
        ).strip()

        description = request.form.get(
            "description", ""
        ).strip()

        location = request.form.get(
            "location", ""
        ).strip()

        photo = request.files.get("photo")

        if (
            category not in ISSUE_CATEGORIES
            or not description
            or not location
        ):

            flash(
                "Please select a category and provide "
                "a description and map location.",
                "error"
            )

            return redirect(url_for("report"))

        if not photo or not photo.filename:

            flash(
                "Please upload a photograph of the issue.",
                "error"
            )

            return redirect(url_for("report"))

        extension = (
            photo.filename.rsplit(".", 1)[-1].lower()
            if "." in photo.filename
            else ""
        )

        if extension not in ALLOWED_EXTENSIONS:

            flash(
                "Use a PNG, JPG, JPEG, GIF or WEBP image.",
                "error"
            )

            return redirect(url_for("report"))

        safe_name = secure_filename(photo.filename)

        filename = (
            f"{uuid.uuid4().hex}_{safe_name}"
        )

        path = UPLOAD_FOLDER / filename

        db = None

        try:

            photo.save(path)

            db = get_db_connection()

            db.execute(
                """
                INSERT INTO complaints
                (user_id, category, description, photo, location)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    session["user_id"],
                    category,
                    description,
                    filename,
                    location
                )
            )

            db.commit()

        except Exception:

            if path.exists():
                path.unlink()

            app.logger.exception(
                "Complaint submission failed"
            )

            flash(
                "Could not submit the complaint. Please try again.",
                "error"
            )

            return redirect(url_for("report"))

        finally:

            if db:
                db.close()

        flash(
            "Your complaint has been submitted successfully.",
            "success"
        )

        return redirect(
            url_for("my_complaints")
        )

    return render_template("report.html")


# --------------------------------------------------
# CITIZEN COMPLAINT HISTORY
# --------------------------------------------------

@app.route("/my-complaints")
@citizen_required
def my_complaints():

    db = get_db_connection()

    try:

        complaints = db.execute(
            """
            SELECT *
            FROM complaints
            WHERE user_id=?
            ORDER BY created_at DESC, id DESC
            """,
            (session["user_id"],)
        ).fetchall()

    finally:
        db.close()

    return render_template(
        "my_complaints.html",
        complaints=complaints,
        user_name=session.get(
            "user_name",
            "Citizen"
        )
    )


# --------------------------------------------------
# ADMIN DASHBOARD
# --------------------------------------------------

@app.route("/admin")
@admin_required
def admin_dashboard():

    db = get_db_connection()

    try:

        complaints = db.execute(
            """
            SELECT
                c.*,
                u.name AS user_name,
                u.email AS user_email
            FROM complaints c
            JOIN users u ON c.user_id = u.id
            ORDER BY c.created_at DESC, c.id DESC
            """
        ).fetchall()

        stats = get_statistics(db)

    finally:
        db.close()

    return render_template(
        "admin.html",
        complaints=complaints,
        complaints_json=[
            dict(complaint)
            for complaint in complaints
        ],
        total_complaints=stats["total"],
        pending_complaints=stats["pending"],
        progress_complaints=stats["progress"],
        resolved_complaints=stats["resolved"],
        category_stats=stats["categories"],
        admin_username=session.get(
            "admin_username",
            ADMIN_USERNAME
        )
    )


# --------------------------------------------------
# LIVE COMPLAINT DATA FOR ADMIN MAP
# --------------------------------------------------

@app.route("/api/complaints")
@admin_required
def api_complaints():

    db = get_db_connection()

    try:

        complaints = db.execute(
            """
            SELECT
                c.*,
                u.name AS user_name,
                u.email AS user_email
            FROM complaints c
            JOIN users u ON c.user_id = u.id
            ORDER BY c.created_at DESC, c.id DESC
            """
        ).fetchall()

        stats = get_statistics(db)

    finally:
        db.close()

    return jsonify({
        "complaints": [
            dict(complaint)
            for complaint in complaints
        ],

        "categories": [
            dict(category)
            for category in stats["categories"]
        ],

        "stats": {
            key: stats[key]
            for key in (
                "total",
                "pending",
                "progress",
                "resolved"
            )
        }
    })


# --------------------------------------------------
# UPDATE COMPLAINT STATUS
# --------------------------------------------------

@app.route(
    "/update-status/<int:complaint_id>",
    methods=["POST"]
)
@admin_required
def update_status(complaint_id):

    status = request.form.get(
        "status", ""
    )

    if status not in COMPLAINT_STATUSES:

        flash(
            "Invalid complaint status.",
            "error"
        )

        return redirect(
            url_for("admin_dashboard")
        )

    db = get_db_connection()

    try:

        cursor = db.execute(
            """
            UPDATE complaints
            SET status=?
            WHERE id=?
            """,
            (status, complaint_id)
        )

        db.commit()

        changed = cursor.rowcount

    finally:
        db.close()

    if changed:

        flash(
            f"Complaint #{complaint_id} updated.",
            "success"
        )

    else:

        flash(
            "Complaint not found.",
            "error"
        )

    return redirect(
        url_for("admin_dashboard")
    )


# --------------------------------------------------
# DELETE COMPLAINT
# --------------------------------------------------

@app.route(
    "/delete-complaint/<int:complaint_id>",
    methods=["POST"]
)
@admin_required
def delete_complaint(complaint_id):

    db = get_db_connection()

    try:

        complaint = db.execute(
            """
            SELECT photo
            FROM complaints
            WHERE id=?
            """,
            (complaint_id,)
        ).fetchone()

        if not complaint:

            flash(
                "Complaint not found.",
                "error"
            )

            return redirect(
                url_for("admin_dashboard")
            )

        db.execute(
            "DELETE FROM complaints WHERE id=?",
            (complaint_id,)
        )

        db.commit()

    finally:
        db.close()

    if complaint["photo"]:

        filename = secure_filename(
            complaint["photo"]
        )

        photo_path = UPLOAD_FOLDER / filename

        try:

            if photo_path.exists():
                photo_path.unlink()

        except OSError:

            app.logger.warning(
                "Could not remove image %s",
                photo_path
            )

    flash(
        f"Complaint #{complaint_id} deleted.",
        "success"
    )

    return redirect(
        url_for("admin_dashboard")
    )


# --------------------------------------------------
# EXPORT COMPLAINTS AS CSV
# --------------------------------------------------

@app.route("/admin/export.csv")
@admin_required
def export_complaints_csv():

    db = get_db_connection()

    try:

        complaints = db.execute(
            """
            SELECT
                c.id,
                c.category,
                c.description,
                c.location,
                c.status,
                c.created_at,
                u.name AS user_name,
                u.email AS user_email
            FROM complaints c
            JOIN users u ON c.user_id = u.id
            ORDER BY c.created_at DESC
            """
        ).fetchall()

    finally:
        db.close()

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

    for complaint in complaints:

        writer.writerow([
            complaint["id"],
            complaint["category"],
            complaint["description"],
            complaint["location"],
            complaint["status"],
            complaint["created_at"],
            complaint["user_name"],
            complaint["user_email"]
        ])

    return Response(
        "\ufeff" + output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition":
            "attachment; filename=kalaburagi_complaints.csv"
        }
    )


# --------------------------------------------------
# FILE SIZE ERROR
# --------------------------------------------------

@app.errorhandler(413)
def file_too_large(error):

    flash(
        "Image is too large. Please upload an image under 8 MB.",
        "error"
    )

    return redirect(
        url_for("report")
    )


# --------------------------------------------------
# START APPLICATION
# --------------------------------------------------

if __name__ == "__main__":

    create_database()

    print("------------------------------------")
    print("CLEAN CITY - KALABURAGI")
    print("Database ready.")
    print("Open: http://127.0.0.1:5000")
    print("------------------------------------")

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=True
    )