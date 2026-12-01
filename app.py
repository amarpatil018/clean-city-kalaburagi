
from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, session, Response, jsonify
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


# =========================================
# FLASK CONFIGURATION
# =========================================

app = Flask(__name__)

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

app.secret_key = os.environ.get(
    "SECRET_KEY",
    "change-this-development-secret-key"
)

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024

ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")

DATABASE = os.path.join(BASE_DIR, "database.db")

UPLOAD_FOLDER = os.path.join(
    BASE_DIR, "static", "uploads"
)

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

ALLOWED_EXTENSIONS = {
    "png", "jpg", "jpeg", "gif", "webp"
}

os.makedirs(UPLOAD_FOLDER, exist_ok=True)


# =========================================
# DATABASE CONNECTION
# =========================================

def get_db_connection():
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    return connection


# =========================================
# CREATE DATABASE
# =========================================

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


# =========================================
# IMAGE VALIDATION
# =========================================

def allowed_file(filename):

    return (
        filename
        and "." in filename
        and filename.rsplit(".", 1)[1].lower()
        in ALLOWED_EXTENSIONS
    )


# =========================================
# HOME PAGE
# =========================================

@app.route("/")
def home():
    return render_template("index.html")


# =========================================
# CITIZEN REGISTRATION
# =========================================

@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not name or not email or not password:
            flash("Please fill in all fields.", "error")
            return redirect(url_for("register"))

        if len(password) < 8:
            flash(
                "Password must contain at least 8 characters.",
                "error"
            )
            return redirect(url_for("register"))

        hashed_password = generate_password_hash(password)

        connection = get_db_connection()

        try:

            connection.execute("""
                INSERT INTO users (name, email, password)
                VALUES (?, ?, ?)
            """, (name, email, hashed_password))

            connection.commit()

            flash(
                "Registration successful! Please log in.",
                "success"
            )

            return redirect(url_for("login"))

        except sqlite3.IntegrityError:

            flash(
                "This email is already registered.",
                "error"
            )

        finally:
            connection.close()

    return render_template("register.html")


# =========================================
# CITIZEN LOGIN
# =========================================

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        connection = get_db_connection()

        user = connection.execute(
            "SELECT * FROM users WHERE email = ?",
            (email,)
        ).fetchone()

        connection.close()

        if user and check_password_hash(
            user["password"], password
        ):

            session.clear()

            session["user_id"] = user["id"]
            session["user_name"] = user["name"]

            flash("Welcome back!", "success")

            return redirect(url_for("home"))

        flash("Invalid email or password.", "error")

    return render_template("login.html")


# =========================================
# CITIZEN LOGOUT
# =========================================

@app.route("/logout")
def logout():

    session.clear()

    flash("You have been logged out.", "success")

    return redirect(url_for("home"))


# =========================================
# REPORT A CIVIC ISSUE
# =========================================

@app.route("/report", methods=["GET", "POST"])
def report():

    if "user_id" not in session:

        flash(
            "Please log in before reporting an issue.",
            "error"
        )

        return redirect(url_for("login"))

    if request.method == "POST":

        category = request.form.get("category", "").strip()

        description = request.form.get(
            "description", ""
        ).strip()

        location = request.form.get(
            "location", ""
        ).strip()

        photo = request.files.get("photo")

        if not category or not description or not location:

            flash(
                "Please complete all complaint fields.",
                "error"
            )

            return redirect(url_for("report"))

        if not photo or photo.filename == "":

            flash("Please upload a photograph.", "error")

            return redirect(url_for("report"))

        if not allowed_file(photo.filename):

            flash(
                "Please upload a valid image file.",
                "error"
            )

            return redirect(url_for("report"))

        original_filename = secure_filename(photo.filename)

        unique_filename = (
            f"{uuid.uuid4().hex}_{original_filename}"
        )

        photo_path = os.path.join(
            app.config["UPLOAD_FOLDER"],
            unique_filename
        )

        photo.save(photo_path)

        connection = get_db_connection()

        try:

            connection.execute("""
                INSERT INTO complaints
                (
                    user_id,
                    category,
                    description,
                    photo,
                    location
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                session["user_id"],
                category,
                description,
                unique_filename,
                location
            ))

            connection.commit()

        except Exception:

            if os.path.exists(photo_path):
                os.remove(photo_path)

            raise

        finally:
            connection.close()

        flash(
            "Your complaint has been submitted successfully!",
            "success"
        )

        return redirect(url_for("home"))

    return render_template("report.html")


# =========================================
# CITIZEN MY COMPLAINTS
# =========================================

@app.route("/my-complaints")
def my_complaints():

    if "user_id" not in session:

        flash(
            "Please log in to view your complaints.",
            "error"
        )

        return redirect(url_for("login"))

    connection = get_db_connection()

    complaints = connection.execute("""
        SELECT *
        FROM complaints
        WHERE user_id = ?
        ORDER BY created_at DESC
    """, (session["user_id"],)).fetchall()

    connection.close()

    return render_template(
        "my_complaints.html",
        complaints=complaints,
        user_name=session.get("user_name", "Citizen")
    )


# =========================================
# ADMIN LOGIN
# =========================================

@app.route("/admin-login", methods=["GET", "POST"])
def admin_login():

    if request.method == "POST":

        username = request.form.get("username", "")
        password = request.form.get("password", "")

        if (
            username == ADMIN_USERNAME
            and password == ADMIN_PASSWORD
        ):

            session.clear()
            session["is_admin"] = True

            return redirect(url_for("admin_dashboard"))

        flash(
            "Invalid admin username or password.",
            "error"
        )

    return render_template("admin_login.html")


# =========================================
# ADMIN DASHBOARD
# =========================================

@app.route("/admin")
def admin_dashboard():

    if not session.get("is_admin"):
        return redirect(url_for("admin_login"))

    connection = get_db_connection()

    complaints = connection.execute("""
        SELECT
            complaints.*,
            users.name AS user_name

        FROM complaints

        JOIN users
        ON complaints.user_id = users.id

        ORDER BY complaints.created_at DESC
    """).fetchall()

    total_complaints = connection.execute("""
        SELECT COUNT(*) FROM complaints
    """).fetchone()[0]

    pending_complaints = connection.execute("""
        SELECT COUNT(*)
        FROM complaints
        WHERE status = 'Pending'
    """).fetchone()[0]

    progress_complaints = connection.execute("""
        SELECT COUNT(*)
        FROM complaints
        WHERE status = 'In Progress'
    """).fetchone()[0]

    resolved_complaints = connection.execute("""
        SELECT COUNT(*)
        FROM complaints
        WHERE status = 'Resolved'
    """).fetchone()[0]

    category_stats = connection.execute("""
        SELECT
            category,
            COUNT(*) AS count

        FROM complaints

        GROUP BY category

        ORDER BY count DESC, category ASC
    """).fetchall()

    connection.close()

    # IMPORTANT:
    # Convert SQLite Row objects into dictionaries.
    # This allows the admin.html template to use
    # the tojson filter for the Leaflet map.

    complaints_json = [
        dict(complaint) for complaint in complaints
    ]

    return render_template(
        "admin.html",

        complaints=complaints,

        complaints_json=complaints_json,

        total_complaints=total_complaints,

        pending_complaints=pending_complaints,

        progress_complaints=progress_complaints,

        resolved_complaints=resolved_complaints,

        category_stats=category_stats
    )


# =========================================
# UPDATE COMPLAINT STATUS
# =========================================

@app.route(
    "/update-status/<int:complaint_id>",
    methods=["POST"]
)
def update_status(complaint_id):

    if not session.get("is_admin"):
        return redirect(url_for("admin_login"))

    status = request.form.get("status")

    allowed_statuses = [
        "Pending",
        "In Progress",
        "Resolved"
    ]

    if status not in allowed_statuses:

        flash("Invalid complaint status.", "error")

        return redirect(url_for("admin_dashboard"))

    connection = get_db_connection()

    result = connection.execute("""
        UPDATE complaints
        SET status = ?
        WHERE id = ?
    """, (status, complaint_id))

    connection.commit()

    updated = result.rowcount > 0

    connection.close()

    if updated:
        flash(
            "Complaint status updated successfully!",
            "success"
        )
    else:
        flash("Complaint not found.", "error")

    return redirect(url_for("admin_dashboard"))


# =========================================
# EXPORT COMPLAINTS AS CSV
# =========================================

@app.route("/admin/export.csv")
def export_complaints_csv():

    if not session.get("is_admin"):
        return redirect(url_for("admin_login"))

    connection = get_db_connection()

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

        JOIN users
        ON complaints.user_id = users.id

        ORDER BY complaints.created_at DESC
    """).fetchall()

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


# =========================================
# DELETE COMPLAINT
# =========================================

@app.route(
    "/delete-complaint/<int:complaint_id>",
    methods=["POST"]
)
def delete_complaint(complaint_id):

    if not session.get("is_admin"):
        return redirect(url_for("admin_login"))

    connection = get_db_connection()

    complaint = connection.execute("""
        SELECT photo
        FROM complaints
        WHERE id = ?
    """, (complaint_id,)).fetchone()

    if not complaint:

        connection.close()

        flash("Complaint not found.", "error")

        return redirect(url_for("admin_dashboard"))

    connection.execute("""
        DELETE FROM complaints
        WHERE id = ?
    """, (complaint_id,))

    connection.commit()
    connection.close()

    photo_name = complaint["photo"]

    if photo_name:

        safe_photo = secure_filename(photo_name)

        photo_path = os.path.join(
            app.config["UPLOAD_FOLDER"],
            safe_photo
        )

        if os.path.exists(photo_path):

            try:
                os.remove(photo_path)
            except OSError:
                pass

    flash(
        f"Complaint #{complaint_id} deleted successfully.",
        "success"
    )

    return redirect(url_for("admin_dashboard"))


# =========================================
# ADMIN COMPLAINTS API - LIVE MAP
# =========================================

@app.route("/api/complaints")
def api_complaints():

    if not session.get("is_admin"):
        return jsonify({"error": "Unauthorized"}), 401

    connection = get_db_connection()

    rows = connection.execute("""
        SELECT
            complaints.id,
            complaints.category,
            complaints.description,
            complaints.location,
            complaints.status,
            complaints.created_at,
            users.name AS user_name

        FROM complaints

        JOIN users
        ON complaints.user_id = users.id

        ORDER BY complaints.created_at DESC
    """).fetchall()

    total_complaints = connection.execute("""
        SELECT COUNT(*) FROM complaints
    """).fetchone()[0]

    pending_complaints = connection.execute("""
        SELECT COUNT(*)
        FROM complaints
        WHERE status = 'Pending'
    """).fetchone()[0]

    progress_complaints = connection.execute("""
        SELECT COUNT(*)
        FROM complaints
        WHERE status = 'In Progress'
    """).fetchone()[0]

    resolved_complaints = connection.execute("""
        SELECT COUNT(*)
        FROM complaints
        WHERE status = 'Resolved'
    """).fetchone()[0]

    connection.close()

    complaints_list = [
        dict(row) for row in rows
    ]

    return jsonify({
        "complaints": complaints_list,

        "stats": {
            "total": total_complaints,
            "pending": pending_complaints,
            "progress": progress_complaints,
            "resolved": resolved_complaints
        }
    })


# =========================================
# ADMIN LOGOUT
# =========================================

@app.route("/admin-logout")
def admin_logout():

    session.pop("is_admin", None)

    flash("Admin logged out successfully.", "success")

    return redirect(url_for("admin_login"))


# =========================================
# ERROR HANDLERS
# =========================================

@app.errorhandler(413)
def file_too_large(error):

    flash(
        "Image is too large. Maximum allowed size is 5 MB.",
        "error"
    )

    return redirect(url_for("report"))


# =========================================
# RUN APPLICATION
# =========================================

if __name__ == "__main__":

    create_database()

    print("Database created successfully!")
    print("Clean City Kalaburagi is starting...")

    debug_mode = os.environ.get("FLASK_DEBUG", "1") == "1"

    app.run(debug=debug_mode)
