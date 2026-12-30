from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, session, Response, jsonify
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from functools import wraps
from pathlib import Path
from io import StringIO
from datetime import datetime
import math
import os
import uuid
import csv

from pymongo import MongoClient, ReturnDocument, DESCENDING
from pymongo.errors import DuplicateKeyError

from geotag import extract_exif_gps, stamp_geotag_watermark


BASE_DIR = Path(__file__).resolve().parent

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

COMPLAINT_PRIORITIES = {
    "Normal",
    "High",
    "Urgent"
}

OVERDUE_HOURS = 48
NEARBY_RADIUS_METERS = 50.0

ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin").strip()
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")

MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017/")
MONGO_DB_NAME = os.environ.get("MONGO_DB_NAME", "clean_city_kalaburagi")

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

client = MongoClient(MONGO_URI)
mongo_db = client[MONGO_DB_NAME]
users_col = mongo_db["users"]
complaints_col = mongo_db["complaints"]
counters_col = mongo_db["counters"]


def create_database():
    """Ensure MongoDB indexes exist and verify connection."""
    client.admin.command("ping")
    users_col.create_index("email", unique=True)
    users_col.create_index("id", unique=True)
    complaints_col.create_index("id", unique=True)
    complaints_col.create_index([("user_id", 1), ("id", -1)])


def get_next_sequence(name):
    """Generate an auto-incrementing integer ID for users or complaints."""
    doc = counters_col.find_one_and_update(
        {"_id": name},
        {"$inc": {"seq": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER
    )
    return int(doc["seq"])


def haversine_meters(lat1, lng1, lat2, lng2):
    """Return distance in meters between two GPS coordinates."""
    r = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * (math.sin(dlambda / 2.0) ** 2)
    )
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def parse_lat_lng(location_str):
    try:
        parts = [p.strip() for p in str(location_str or "").split(",", 1)]
        if len(parts) != 2:
            return None
        return float(parts[0]), float(parts[1])
    except (ValueError, TypeError):
        return None


def enrich_complaint(c):
    """Compute overdue status, hours open, upvotes, and defaults."""
    c.setdefault("priority", "Normal")
    c.setdefault("admin_remark", "")
    c.setdefault("resolved_photo", "")
    c.setdefault("upvoter_ids", [])
    c["upvotes"] = int(c.get("upvotes") or len(c["upvoter_ids"]) or 1)
    c.setdefault("status_history", [
        {"status": c.get("status", "Pending"), "remark": "Submitted by citizen", "at": c.get("created_at", "")}
    ])

    hours_open = 0
    try:
        created_dt = datetime.strptime(c.get("created_at", ""), "%Y-%m-%d %H:%M:%S")
        hours_open = max(0, int((datetime.now() - created_dt).total_seconds() // 3600))
    except ValueError:
        hours_open = 0

    c["hours_open"] = hours_open
    c["is_overdue"] = (c.get("status") == "Pending" and hours_open >= OVERDUE_HOURS)
    return c


def citizen_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please log in as a citizen to continue.", "error")
            return redirect(url_for("account", role="citizen"))
        return function(*args, **kwargs)
    return wrapper


def admin_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if not session.get("is_admin"):
            flash("Please log in as an administrator.", "error")
            return redirect(url_for("account", role="admin"))
        return function(*args, **kwargs)
    return wrapper


def account_redirect(role="citizen", mode="login"):
    return redirect(url_for("account", role=role, mode=mode))


def get_statistics():
    total = complaints_col.count_documents({})
    pending = complaints_col.count_documents({"status": "Pending"})
    progress = complaints_col.count_documents({"status": "In Progress"})
    resolved = complaints_col.count_documents({"status": "Resolved"})

    categories = list(complaints_col.aggregate([
        {"$group": {"_id": "$category", "count": {"$sum": 1}}},
        {"$project": {"_id": 0, "category": "$_id", "count": 1}},
        {"$sort": {"count": -1}}
    ]))

    return {
        "total": total,
        "pending": pending,
        "progress": progress,
        "resolved": resolved,
        "categories": categories
    }


def fetch_complaints_with_users():
    """Return complaints joined with citizen name & email, newest first."""
    complaints = list(
        complaints_col.find({}, {"_id": 0}).sort([("created_at", DESCENDING), ("id", DESCENDING)])
    )
    user_ids = list({c.get("user_id") for c in complaints if c.get("user_id") is not None})
    users_by_id = {
        u["id"]: u
        for u in users_col.find({"id": {"$in": user_ids}}, {"_id": 0, "id": 1, "name": 1, "email": 1})
    }

    for c in complaints:
        user = users_by_id.get(c.get("user_id"), {})
        c["user_name"] = user.get("name", "Citizen")
        c["user_email"] = user.get("email", "")
        enrich_complaint(c)

    return complaints


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/account", methods=["GET", "POST"])
def account():
    role = request.args.get("role", "citizen").lower()
    mode = request.args.get("mode", "login").lower()

    if role not in {"citizen", "admin"}:
        role = "citizen"
    if mode not in {"login", "register"}:
        mode = "login"

    if session.get("is_admin"):
        return redirect(url_for("admin_dashboard"))
    if session.get("user_id"):
        return redirect(url_for("home"))

    if request.method == "POST":
        role = request.form.get("role", "citizen").lower()
        action = request.form.get("action", "login").lower()

        if role == "admin":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
                session.clear()
                session["is_admin"] = True
                session["admin_username"] = username
                flash("Welcome to the Admin Dashboard.", "success")
                return redirect(url_for("admin_dashboard"))
            flash("Invalid admin username or password.", "error")
            return account_redirect("admin")

        if role != "citizen":
            flash("Invalid account type.", "error")
            return account_redirect()

        if action == "register":
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")

            if not name or not email or not password:
                flash("Complete all registration fields.", "error")
                return account_redirect(mode="register")

            if len(name) > 100 or len(password) < 8:
                flash(
                    "Name must be 100 characters or fewer and password must be at least 8 characters.",
                    "error"
                )
                return account_redirect(mode="register")

            try:
                user_id = get_next_sequence("users")
                users_col.insert_one({
                    "id": user_id,
                    "name": name,
                    "email": email,
                    "password": generate_password_hash(password),
                    "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                })
                flash("Account created. Please log in.", "success")
                return account_redirect()
            except DuplicateKeyError:
                flash("This email is already registered.", "error")
                return account_redirect(mode="register")

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = users_col.find_one({"email": email})
        if user and check_password_hash(user["password"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            flash("Welcome back!", "success")
            return redirect(url_for("home"))

        flash("Invalid email or password.", "error")
        return account_redirect()

    return render_template("account.html", selected_role=role, selected_mode=mode)


@app.route("/login")
def login():
    return account_redirect("citizen")


@app.route("/register")
def register():
    return account_redirect("citizen", "register")


@app.route("/admin-login")
def admin_login():
    return account_redirect("admin")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("home"))


@app.route("/admin-logout")
def admin_logout():
    session.clear()
    flash("Admin session ended.", "success")
    return account_redirect("admin")


@app.route("/api/exif-gps", methods=["POST"])
@citizen_required
def api_exif_gps():
    photo = request.files.get("photo")
    if not photo or not photo.filename:
        return jsonify({"found": False})

    coords = extract_exif_gps(photo.stream)
    if not coords:
        return jsonify({"found": False})

    lat, lng = coords
    return jsonify({"found": True, "lat": lat, "lng": lng})


@app.route("/api/nearby-issues")
@citizen_required
def api_nearby_issues():
    try:
        lat = float(request.args.get("lat", ""))
        lng = float(request.args.get("lng", ""))
    except ValueError:
        return jsonify({"matches": []})

    category = request.args.get("category", "").strip()
    query = {"status": {"$ne": "Resolved"}}
    if category in ISSUE_CATEGORIES:
        query["category"] = category

    matches = []
    for c in complaints_col.find(query, {"_id": 0}):
        pt = parse_lat_lng(c.get("location"))
        if not pt:
            continue
        dist = haversine_meters(lat, lng, pt[0], pt[1])
        if dist <= NEARBY_RADIUS_METERS:
            enrich_complaint(c)
            matches.append({
                "id": c["id"],
                "category": c["category"],
                "ward": c.get("ward") or "Kalaburagi",
                "address": c.get("address") or "",
                "status": c.get("status", "Pending"),
                "upvotes": c["upvotes"],
                "distance_m": round(dist)
            })

    matches.sort(key=lambda item: item["distance_m"])
    return jsonify({"matches": matches[:3]})


@app.route("/upvote/<int:complaint_id>", methods=["POST"])
@citizen_required
def upvote_complaint(complaint_id):
    uid = session["user_id"]
    doc = complaints_col.find_one({"id": complaint_id}, {"_id": 0, "upvoter_ids": 1, "upvotes": 1})
    if not doc:
        return jsonify({"ok": False, "error": "Complaint not found"}), 404

    upvoters = doc.get("upvoter_ids", [])
    already = uid in upvoters
    if not already:
        upvoters.append(uid)
        new_count = max(len(upvoters), int(doc.get("upvotes") or 1) + 1)
        update_fields = {"upvoter_ids": upvoters, "upvotes": new_count}
        if new_count >= 5:
            update_fields["priority"] = "High"
        complaints_col.update_one({"id": complaint_id}, {"$set": update_fields})
    else:
        new_count = int(doc.get("upvotes") or len(upvoters) or 1)

    return jsonify({"ok": True, "upvotes": new_count, "already_upvoted": already})


@app.route("/report", methods=["GET", "POST"])
@citizen_required
def report():
    if request.method == "POST":
        category = request.form.get("category", "").strip()
        description = request.form.get("description", "").strip()
        location = request.form.get("location", "").strip()
        ward = request.form.get("ward", "").strip()[:120]
        address = request.form.get("address", "").strip()[:240]
        geo_source = request.form.get("geo_source", "map_pin").strip()[:40]
        stamp_photo = request.form.get("stamp_photo") == "1"
        photo = request.files.get("photo")

        if category not in ISSUE_CATEGORIES or not description or not location:
            flash("Please select a category and provide a description and map location.", "error")
            return redirect(url_for("report"))

        if not photo or not photo.filename:
            flash("Please upload a photograph of the issue.", "error")
            return redirect(url_for("report"))

        extension = (
            photo.filename.rsplit(".", 1)[-1].lower()
            if "." in photo.filename
            else ""
        )
        if extension not in ALLOWED_EXTENSIONS:
            flash("Use a PNG, JPG, JPEG, GIF or WEBP image.", "error")
            return redirect(url_for("report"))

        safe_name = secure_filename(photo.filename)
        filename = f"{uuid.uuid4().hex}_{safe_name}"
        path = UPLOAD_FOLDER / filename

        try:
            photo.save(path)

            if stamp_photo:
                try:
                    lat_str, lng_str = [p.strip() for p in location.split(",", 1)]
                    stamp_geotag_watermark(
                        path, float(lat_str), float(lng_str), ward, address
                    )
                except Exception:
                    app.logger.warning("Could not stamp watermark on %s", path)

            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            complaint_id = get_next_sequence("complaints")
            complaints_col.insert_one({
                "id": complaint_id,
                "user_id": session["user_id"],
                "category": category,
                "description": description,
                "photo": filename,
                "resolved_photo": "",
                "location": location,
                "ward": ward,
                "address": address,
                "geo_source": geo_source,
                "status": "Pending",
                "priority": "Normal",
                "admin_remark": "",
                "upvotes": 1,
                "upvoter_ids": [session["user_id"]],
                "status_history": [
                    {
                        "status": "Pending",
                        "remark": "Geo-tagged report submitted by citizen.",
                        "at": now_str
                    }
                ],
                "created_at": now_str
            })
        except Exception:
            if path.exists():
                path.unlink()
            app.logger.exception("Complaint submission failed")
            flash("Could not submit the complaint. Please try again.", "error")
            return redirect(url_for("report"))

        flash("Your geo-tagged complaint has been submitted successfully.", "success")
        return redirect(url_for("my_complaints"))

    return render_template(
        "report.html",
        prefill_ward=request.args.get("ward", "").strip()[:120],
        prefill_category=request.args.get("category", "").strip()
    )


@app.route("/scan")
def scan_qr():
    return render_template("scan.html")


@app.route("/qr.png")
def website_qr_png():
    import qrcode
    from io import BytesIO

    ward = request.args.get("ward", "").strip()
    category = request.args.get("category", "").strip()
    target = url_for("report", _external=True)
    params = []
    if ward:
        from urllib.parse import quote_plus
        params.append(f"ward={quote_plus(ward)}")
    if category in ISSUE_CATEGORIES:
        from urllib.parse import quote_plus
        params.append(f"category={quote_plus(category)}")
    if params:
        target = f"{target}?{'&'.join(params)}"

    img = qrcode.make(target)
    buf = BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return Response(buf.getvalue(), mimetype="image/png")


@app.route("/my-complaints")
@citizen_required
def my_complaints():
    complaints = list(
        complaints_col.find(
            {"user_id": session["user_id"]},
            {"_id": 0}
        ).sort([("created_at", DESCENDING), ("id", DESCENDING)])
    )
    for c in complaints:
        enrich_complaint(c)

    return render_template(
        "my_complaints.html",
        complaints=complaints,
        user_name=session.get("user_name", "Citizen")
    )


@app.route("/admin")
@admin_required
def admin_dashboard():
    complaints = fetch_complaints_with_users()
    stats = get_statistics()
    overdue_count = sum(1 for c in complaints if c.get("is_overdue"))

    return render_template(
        "admin.html",
        complaints=complaints,
        complaints_json=complaints,
        total_complaints=stats["total"],
        pending_complaints=stats["pending"],
        progress_complaints=stats["progress"],
        resolved_complaints=stats["resolved"],
        overdue_complaints=overdue_count,
        category_stats=stats["categories"],
        admin_username=session.get("admin_username", ADMIN_USERNAME)
    )


@app.route("/api/complaints")
@admin_required
def api_complaints():
    complaints = fetch_complaints_with_users()
    stats = get_statistics()

    return jsonify({
        "complaints": complaints,
        "categories": stats["categories"],
        "stats": {
            key: stats[key]
            for key in ("total", "pending", "progress", "resolved")
        }
    })


@app.route("/update-status/<int:complaint_id>", methods=["POST"])
@admin_required
def update_status(complaint_id):
    status = request.form.get("status", "")
    if status not in COMPLAINT_STATUSES:
        flash("Invalid complaint status.", "error")
        return redirect(url_for("admin_dashboard"))

    priority = request.form.get("priority", "Normal").strip()
    if priority not in COMPLAINT_PRIORITIES:
        priority = "Normal"

    admin_remark = request.form.get("admin_remark", "").strip()[:300]
    update_fields = {
        "status": status,
        "priority": priority,
    }
    if admin_remark:
        update_fields["admin_remark"] = admin_remark

    resolved_photo = request.files.get("resolved_photo")
    if resolved_photo and resolved_photo.filename:
        ext = (
            resolved_photo.filename.rsplit(".", 1)[-1].lower()
            if "." in resolved_photo.filename
            else ""
        )
        if ext in ALLOWED_EXTENSIONS:
            safe_name = secure_filename(resolved_photo.filename)
            after_name = f"resolved_{uuid.uuid4().hex}_{safe_name}"
            resolved_photo.save(UPLOAD_FOLDER / after_name)
            update_fields["resolved_photo"] = after_name

    history_entry = {
        "status": status,
        "remark": admin_remark or f"Status updated to {status}.",
        "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }

    result = complaints_col.update_one(
        {"id": complaint_id},
        {
            "$set": update_fields,
            "$push": {"status_history": history_entry}
        }
    )

    if result.matched_count:
        flash(f"Complaint #{complaint_id} updated.", "success")
    else:
        flash("Complaint not found.", "error")

    return redirect(url_for("admin_dashboard"))


@app.route("/delete-complaint/<int:complaint_id>", methods=["POST"])
@admin_required
def delete_complaint(complaint_id):
    complaint = complaints_col.find_one_and_delete(
        {"id": complaint_id},
        projection={"_id": 0, "photo": 1, "resolved_photo": 1}
    )
    if not complaint:
        flash("Complaint not found.", "error")
        return redirect(url_for("admin_dashboard"))

    for field in ("photo", "resolved_photo"):
        if complaint.get(field):
            filename = secure_filename(complaint[field])
            photo_path = UPLOAD_FOLDER / filename
            try:
                if photo_path.exists():
                    photo_path.unlink()
            except OSError:
                app.logger.warning("Could not remove image %s", photo_path)

    flash(f"Complaint #{complaint_id} deleted.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/export.csv")
@admin_required
def export_complaints_csv():
    complaints = fetch_complaints_with_users()

    output = StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "ID", "Category", "Description", "Location", "Ward",
        "Address", "Geo Source", "Status", "Priority", "Upvotes",
        "Overdue", "Admin Remark", "Created At", "Citizen Name", "Citizen Email"
    ])
    for c in complaints:
        writer.writerow([
            c.get("id", ""), c.get("category", ""), c.get("description", ""),
            c.get("location", ""), c.get("ward", ""), c.get("address", ""),
            c.get("geo_source", ""), c.get("status", ""), c.get("priority", "Normal"),
            c.get("upvotes", 1), "Yes" if c.get("is_overdue") else "No",
            c.get("admin_remark", ""), c.get("created_at", ""),
            c.get("user_name", ""), c.get("user_email", "")
        ])

    return Response(
        "\ufeff" + output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": "attachment; filename=kalaburagi_complaints.csv"
        }
    )


@app.errorhandler(413)
def file_too_large(error):
    flash("Image is too large. Please upload an image under 8 MB.", "error")
    return redirect(url_for("report"))


try:
    create_database()
except Exception as exc:
    app.logger.warning("Database initialization deferred: %s", exc)


if __name__ == "__main__":
    print("------------------------------------")
    print("CLEAN CITY - KALABURAGI (MongoDB)")
    print(f"Database ready: {MONGO_DB_NAME}")
    print("Open: http://127.0.0.1:5000")
    print("------------------------------------")
    app.run(host="127.0.0.1", port=5000, debug=True)