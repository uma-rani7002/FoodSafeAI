"""
FoodSafeAI — Flask Application
AI-powered food allergy awareness using Gemini Vision AI.
"""

import os
import io
import re
import json
import uuid
import base64
import logging
from datetime import datetime, timezone
from functools import wraps

from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash, abort
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

# --- Optional dependencies ---
try:
    from pymongo import MongoClient
    from bson import ObjectId
    PYMONGO_OK = True
except ImportError:
    PYMONGO_OK = False

try:
    from google import genai
    from google.genai import types
    GENAI_OK = True
except ImportError:
    GENAI_OK = False

try:
    from PIL import Image
    PIL_OK = True
except ImportError:
    PIL_OK = False

# ============================================================
# CONFIGURATION
# ============================================================

load_dotenv()

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("foodsafe")

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "foodsafe_ai_secret_key_2026_change_in_prod")

UPLOAD_FOLDER = "uploads"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024  # 10 MB upload limit

ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


# ============================================================
# DATABASE
# ============================================================

# In-memory fallback when MongoDB is unavailable
LOCAL_USERS = {}
LOCAL_SCANS = {}  # scan_id -> scan dict

db = None
MONGO_URI = os.getenv("MONGO_URI", "").strip()
if MONGO_URI and PYMONGO_OK:
    try:
        mongo_client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)
        mongo_client.server_info()
        db = mongo_client["foodsafe_db"]
        log.info("MongoDB connected successfully.")
    except Exception as exc:
        log.warning("MongoDB unavailable — in-memory fallback active: %s", exc)
        db = None


def mongo_ok():
    return db is not None


# ============================================================
# GEMINI AI
# ============================================================

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
if not GEMINI_API_KEY:
    raise EnvironmentError(
        "GEMINI_API_KEY is not set. Add it to your .env file: GEMINI_API_KEY=your_key_here"
    )
if not GENAI_OK:
    raise ImportError("google-genai package is not installed. Run: pip install google-genai")

ai_client = genai.Client(api_key=GEMINI_API_KEY)

# Model — updated to use the available model for this API key
GEMINI_MODEL = "gemini-3.1-flash-lite"


def _build_analysis_prompt(food_name: str, user_profile: dict) -> str:
    """Build a structured, safety-conscious prompt for Gemini."""

    allergy_list = user_profile.get("allergies", [])
    formatted_allergies = (
        "\n".join(
            f"  - {a['name']} [Severity: {a['severity']}]"
            for a in allergy_list
            if isinstance(a, dict) and a.get("name")
        )
        if allergy_list
        else "  None registered"
    )
    restrictions = ", ".join(user_profile.get("dietaryRestrictions", [])) or "None"
    cross_contam = user_profile.get("crossContamination", "Not specified")
    notes = user_profile.get("notes", "") or "None"

    dish_context = f"The dish or food to analyze is: '{food_name}'" if food_name else "An image of food or a menu has been provided. Identify what is visible."

    return f"""You are a food allergy safety assistant. Your role is to help people with food allergies understand what may be in a dish and whether it conflicts with their health profile.

{dish_context}

User Health Profile:
- Name: {user_profile.get('name', 'User')}
- Registered Allergies & Severity:
{formatted_allergies}
- Dietary Restrictions: {restrictions}
- Cross-Contamination Sensitivity: {cross_contam}
- Emergency Notes: {notes}

Your task:
1. Identify the dish or food item. If an image is unclear, state low confidence — do not invent a dish name.
2. List visible ingredients you can observe (from image or dish knowledge).
3. List commonly inferred ingredients based on the dish type (not confirmed).
4. List potential hidden ingredients (sauces, marinades, bases) that may be present.
5. Flag any ingredients that may conflict with the user's registered allergies.
6. Assess cross-contamination risk based on the user's stated sensitivity.
7. Identify dietary restriction conflicts.
8. Generate 3-4 specific, practical questions for restaurant staff.
9. Provide a clear verdict: SAFE, CAUTION, or UNSAFE.
10. List practical next steps for the user.
11. State the limitations of this AI analysis.

CRITICAL RULES:
- Use cautious language: "may contain", "commonly found in", "possible risk", "requires verification".
- Do NOT guarantee any food is safe.
- Do NOT diagnose allergies or predict symptoms.
- Do NOT confuse fish allergy with shellfish allergy — they are separate.
- Do NOT fabricate ingredients or cooking practices.
- If the image is unclear or the dish is unidentifiable, say so and set confidence to Low.
- Distinguish confirmed visible ingredients from inferred/estimated ingredients.
- For SAFE verdict: only when no registered allergens are commonly associated with this dish AND no cross-contamination concerns. Use label "NO CONFLICT IDENTIFIED FROM AVAILABLE INFORMATION" — this does NOT mean confirmed safe.
- For CAUTION: when moderate allergens may be present OR cross-contamination risk exists.
- For UNSAFE: when severe/anaphylactic allergens are known to be commonly present in this dish.

Respond ONLY with valid JSON in this exact structure:
{{
  "dish_name": "string — identified dish name or 'Unable to identify'",
  "identification_confidence": "High | Medium | Low",
  "verdict": "SAFE | CAUTION | UNSAFE",
  "headline": "string — 5-8 word verdict summary",
  "summary": "string — 2-3 sentence personalized explanation",
  "visible_ingredients": ["list of identified visible ingredients"],
  "inferred_ingredients": ["list of commonly expected ingredients in this dish"],
  "potential_hidden_ingredients": ["ingredients that may be present in sauces/bases/prep"],
  "flagged_allergens": ["allergen conflicts with risk context, e.g. 'Cashew (tree nut) — commonly in curry pastes — Moderate Risk'"],
  "cross_contact_risks": ["cross-contamination concerns based on user sensitivity"],
  "dietary_conflicts": ["dietary restriction conflicts if any"],
  "restaurant_questions": [
    {{"question": "string", "why_ask": "string — what a safe vs unsafe response looks like"}}
  ],
  "recommendations": ["list of practical next steps for the user"],
  "limitations": ["list of AI analysis limitations for this specific result"]
}}"""


def analyze_food_with_gemini(food_name: str, user_profile: dict, image_path: str = None, image_data_b64: str = None) -> dict:
    """
    Call Gemini API with text + optional image.
    Returns a structured dict. Never raises — always returns an error dict on failure.
    """
    prompt = _build_analysis_prompt(food_name, user_profile)
    contents = [prompt]

    # Attach image if provided
    if image_path and os.path.exists(image_path):
        try:
            if PIL_OK:
                img = Image.open(image_path)
                # Convert RGBA/P to RGB for JPEG compatibility
                if img.mode in ("RGBA", "P"):
                    img = img.convert("RGB")
                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=85)
                buf.seek(0)
                contents.append(
                    types.Part.from_bytes(data=buf.read(), mime_type="image/jpeg")
                )
        except Exception as exc:
            log.warning("Image processing error: %s", exc)

    elif image_data_b64:
        try:
            # Strip data URL prefix if present
            if "," in image_data_b64:
                image_data_b64 = image_data_b64.split(",", 1)[1]
            img_bytes = base64.b64decode(image_data_b64)
            if PIL_OK:
                img = Image.open(io.BytesIO(img_bytes))
                if img.mode in ("RGBA", "P"):
                    img = img.convert("RGB")
                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=85)
                buf.seek(0)
                contents.append(
                    types.Part.from_bytes(data=buf.read(), mime_type="image/jpeg")
                )
            else:
                contents.append(
                    types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg")
                )
        except Exception as exc:
            log.warning("Camera image processing error: %s", exc)

    try:
        response = ai_client.models.generate_content(
            model=GEMINI_MODEL,
            contents=contents,
            config=types.GenerateContentConfig(
                temperature=0.1,
                max_output_tokens=2048,
            ),
        )
        raw_text = response.text.strip()

        # Extract JSON from response (handle markdown code blocks)
        json_match = re.search(r"```(?:json)?\s*([\s\S]+?)\s*```", raw_text)
        if json_match:
            raw_text = json_match.group(1)

        # Remove any BOM or leading/trailing whitespace
        raw_text = raw_text.strip().lstrip("\ufeff")

        result = json.loads(raw_text)

        # Normalize verdict to uppercase
        result["verdict"] = result.get("verdict", "CAUTION").upper().strip()
        if result["verdict"] not in ("SAFE", "CAUTION", "UNSAFE"):
            result["verdict"] = "CAUTION"

        return result

    except json.JSONDecodeError as exc:
        log.error("Gemini JSON parse error: %s — raw: %s", exc, raw_text[:200] if 'raw_text' in dir() else 'N/A')
        return _error_result("The AI response could not be parsed. Please try again.")
    except Exception as exc:
        err_str = str(exc)
        log.error("Gemini API error: %s", err_str)
        if "quota" in err_str.lower() or "429" in err_str:
            msg = "API quota exceeded. Please try again later."
        elif "timeout" in err_str.lower():
            msg = "Analysis timed out. Please try again."
        elif "model" in err_str.lower() and "not found" in err_str.lower():
            msg = f"AI model unavailable. Please check your API configuration."
        else:
            msg = "AI analysis unavailable at this time. Please try again."
        return _error_result(msg)


def _error_result(msg: str) -> dict:
    return {
        "verdict": "ERROR",
        "headline": "Analysis Unavailable",
        "summary": msg,
        "dish_name": "Unknown",
        "identification_confidence": "Low",
        "visible_ingredients": [],
        "inferred_ingredients": [],
        "potential_hidden_ingredients": [],
        "flagged_allergens": [],
        "cross_contact_risks": [],
        "dietary_conflicts": [],
        "restaurant_questions": [],
        "recommendations": ["Please try your analysis again.", "If the problem persists, check your API key configuration."],
        "limitations": ["AI analysis was not completed due to a technical error."],
    }


# ============================================================
# HELPERS
# ============================================================

def get_user_by_email(email: str):
    email = email.lower().strip()
    if mongo_ok():
        return db.users.find_one({"email": email})
    for u in LOCAL_USERS.values():
        if u.get("email") == email:
            return u
    return None


def get_current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    if mongo_ok():
        return db.users.find_one({"_id": user_id})
    return LOCAL_USERS.get(user_id)


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not get_current_user():
            flash("Please log in to access this page.", "warning")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


def _save_scan(scan_doc: dict):
    """Save a scan to database or in-memory store. Returns the scan ID."""
    scan_id = f"scan_{uuid.uuid4().hex[:12]}"
    scan_doc["_id"] = scan_id
    scan_doc["timestamp"] = datetime.now(timezone.utc)
    if mongo_ok():
        try:
            db.food_scans.insert_one(scan_doc.copy())
        except Exception as exc:
            log.warning("Could not save scan to MongoDB: %s", exc)
            LOCAL_SCANS[scan_id] = scan_doc
    else:
        LOCAL_SCANS[scan_id] = scan_doc
    return scan_id


def _get_scan_by_id(scan_id: str):
    if mongo_ok():
        return db.food_scans.find_one({"_id": scan_id})
    return LOCAL_SCANS.get(scan_id)


def _delete_scan(scan_id: str, user_id: str) -> bool:
    if mongo_ok():
        result = db.food_scans.delete_one({"_id": scan_id, "userId": user_id})
        return result.deleted_count > 0
    if scan_id in LOCAL_SCANS and LOCAL_SCANS[scan_id].get("userId") == user_id:
        del LOCAL_SCANS[scan_id]
        return True
    return False


def _get_user_scans(user_id: str, limit: int = 50):
    if mongo_ok():
        try:
            return list(
                db.food_scans.find({"userId": user_id})
                .sort("timestamp", -1)
                .limit(limit)
            )
        except Exception:
            return []
    return sorted(
        [s for s in LOCAL_SCANS.values() if s.get("userId") == user_id],
        key=lambda x: x.get("timestamp", datetime.min),
        reverse=True
    )[:limit]


# ============================================================
# CONTEXT PROCESSOR — make current_user available in all templates
# ============================================================

@app.context_processor
def inject_current_user():
    return {"current_user": get_current_user()}


# ============================================================
# ERROR HANDLERS
# ============================================================

@app.errorhandler(404)
def not_found(e):
    return render_template("error.html", code=404, message="Page not found."), 404


@app.errorhandler(413)
def file_too_large(e):
    flash("Image file is too large. Maximum allowed size is 10 MB.", "error")
    return redirect(url_for("dashboard"))


@app.errorhandler(500)
def server_error(e):
    log.error("Server error: %s", e)
    return render_template("error.html", code=500, message="An unexpected error occurred. Please try again."), 500


# ============================================================
# ROUTES — PUBLIC
# ============================================================

@app.route("/")
def home():
    user = get_current_user()
    if user:
        return redirect(url_for("dashboard"))
    return render_template("landing.html")


@app.route("/about")
def about():
    return render_template("about.html")


# ============================================================
# ROUTES — AUTH
# ============================================================

@app.route("/register", methods=["GET", "POST"])
def register():
    if get_current_user():
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        name  = request.form.get("name", "").strip()
        email = request.form.get("email", "").lower().strip()
        pwd   = request.form.get("password", "")
        role  = request.form.get("role", "Individual / Personal").strip()
        cross = request.form.get("cross_contamination", "Strict (Cannot share fryers, grills, or utensils)")
        notes = request.form.get("notes", "").strip()

        # Basic server-side validation
        if not name or not email or not pwd:
            flash("Name, email, and password are required.", "error")
            return render_template("register.html")
        if len(pwd) < 6:
            flash("Password must be at least 6 characters.", "error")
            return render_template("register.html")
        if get_user_by_email(email):
            flash("An account with this email already exists. Please log in.", "error")
            return redirect(url_for("login"))

        allergen_names      = request.form.getlist("allergen_name[]")
        allergen_severities = request.form.getlist("allergen_severity[]")
        allergies = [
            {"name": n.strip(), "severity": s.strip()}
            for n, s in zip(allergen_names, allergen_severities)
            if n.strip()
        ]

        restrictions  = request.form.getlist("restrictions")
        custom_res    = request.form.get("custom_restriction", "").strip()
        if custom_res:
            restrictions.extend([r.strip() for r in custom_res.split(",") if r.strip()])

        user_id  = f"user_{uuid.uuid4().hex[:10]}"
        new_user = {
            "_id":               user_id,
            "name":              name,
            "email":             email,
            "password_hash":     generate_password_hash(pwd),
            "role":              role,
            "allergies":         allergies,
            "dietaryRestrictions": restrictions,
            "crossContamination": cross,
            "notes":             notes,
            "created_at":        datetime.now(timezone.utc),
        }

        if mongo_ok():
            db.users.insert_one(new_user)
        else:
            LOCAL_USERS[user_id] = new_user

        session["user_id"] = user_id
        flash(f"Welcome to FoodSafeAI, {name}! Your account has been created.", "success")
        return redirect(url_for("dashboard"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if get_current_user():
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").lower().strip()
        pwd   = request.form.get("password", "")
        user  = get_user_by_email(email)

        if user and check_password_hash(user.get("password_hash", ""), pwd):
            session["user_id"] = user["_id"]
            flash(f"Welcome back, {user.get('name', 'User')}!", "success")
            return redirect(url_for("dashboard"))

        flash("Incorrect email or password. Please try again.", "error")

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("home"))


# ============================================================
# ROUTES — PROFILE
# ============================================================

@app.route("/profile")
@login_required
def view_profile():
    user = get_current_user()
    return render_template("profile_view.html", user=user)


@app.route("/profile/edit", methods=["GET", "POST"])
@login_required
def edit_profile():
    user = get_current_user()

    if request.method == "POST":
        name  = request.form.get("name", "").strip()
        role  = request.form.get("role", "Individual / Personal").strip()
        cross = request.form.get("cross_contamination", "Strict (Cannot share fryers, grills, or utensils)")
        notes = request.form.get("notes", "").strip()

        if not name:
            flash("Name is required.", "error")
            return render_template("edit_profile.html", user=user)

        allergen_names      = request.form.getlist("allergen_name[]")
        allergen_severities = request.form.getlist("allergen_severity[]")
        allergies = [
            {"name": n.strip(), "severity": s.strip()}
            for n, s in zip(allergen_names, allergen_severities)
            if n.strip()
        ]

        restrictions = request.form.getlist("restrictions")
        custom_res   = request.form.get("custom_restriction", "").strip()
        if custom_res:
            restrictions.extend([r.strip() for r in custom_res.split(",") if r.strip()])

        updated = {
            "name":               name,
            "role":               role,
            "allergies":          allergies,
            "dietaryRestrictions": restrictions,
            "crossContamination":  cross,
            "notes":              notes,
        }

        if mongo_ok():
            db.users.update_one({"_id": user["_id"]}, {"$set": updated})
        else:
            LOCAL_USERS[user["_id"]].update(updated)

        flash("Health profile updated successfully.", "success")
        return redirect(url_for("view_profile"))

    return render_template("edit_profile.html", user=user)


# ============================================================
# ROUTES — FOOD SCANNER / DASHBOARD
# ============================================================

@app.route("/dashboard", methods=["GET", "POST"])
@login_required
def dashboard():
    user = get_current_user()

    if request.method == "POST":
        food_name        = request.form.get("food_name", "").strip()
        camera_image_data = request.form.get("camera_image_data", "").strip()
        camera_captured  = request.form.get("camera_captured", "").strip()
        saved_image_path = None
        input_method     = "Text"

        # Handle uploaded image file
        file = request.files.get("image_file")
        if file and file.filename and file.filename != "":
            if not allowed_file(file.filename):
                flash("Invalid file type. Please upload a JPG, PNG, or WEBP image.", "error")
                return redirect(url_for("dashboard"))
            safe_name        = secure_filename(file.filename)
            # Prefix with uuid to avoid collisions
            unique_name      = f"{uuid.uuid4().hex[:8]}_{safe_name}"
            saved_image_path = os.path.join(app.config["UPLOAD_FOLDER"], unique_name)
            file.save(saved_image_path)
            input_method = "Image Upload"

        elif camera_captured == "1" and camera_image_data:
            input_method = "Camera Capture"

        elif food_name:
            input_method = "Dish Name"

        # Require at least one input
        if not food_name and not saved_image_path and not (camera_captured == "1" and camera_image_data):
            flash("Please enter a dish name, upload an image, or capture a photo.", "warning")
            return redirect(url_for("dashboard"))

        # Run Gemini analysis
        result = analyze_food_with_gemini(
            food_name or "",
            user,
            image_path=saved_image_path,
            image_data_b64=camera_image_data if camera_captured == "1" else None,
        )

        # Build scan record
        dish_display = result.get("dish_name") or food_name or "Scanned Food"
        scan = {
            "userId":               user["_id"],
            "foodName":             dish_display,
            "inputMethod":          input_method,
            "identificationConfidence": result.get("identification_confidence", "Medium"),
            "status":               result.get("verdict", "CAUTION"),
            "headline":             result.get("headline", "Safety Review Complete"),
            "detailedStatus":       result.get("summary", ""),
            "visibleIngredients":   result.get("visible_ingredients", []),
            "inferredIngredients":  result.get("inferred_ingredients", []),
            "hiddenIngredients":    result.get("potential_hidden_ingredients", []),
            "allergenicIngredients": result.get("flagged_allergens", []),
            # Keep 'ingredients' for backwards compat with old result template
            "ingredients":          result.get("visible_ingredients", []),
            "crossContactRisks":    result.get("cross_contact_risks", []),
            "dietaryConflicts":     result.get("dietary_conflicts", []),
            "staffQA":              result.get("restaurant_questions", []),
            "recommendations":      result.get("recommendations", []),
            "limitations":          result.get("limitations", []),
        }

        # Save to database (best effort)
        try:
            scan_id = _save_scan(scan.copy())
            scan["_id"] = scan_id
        except Exception as exc:
            log.warning("Could not save scan: %s", exc)

        return render_template("result.html", user=user, scan=scan)

    return render_template("dashboard.html", user=user)


# ============================================================
# ROUTES — SCAN HISTORY
# ============================================================

@app.route("/history")
@login_required
def history():
    user  = get_current_user()
    scans = _get_user_scans(user["_id"])
    return render_template("history.html", user=user, scans=scans)


@app.route("/history/<scan_id>")
@login_required
def view_scan(scan_id):
    user = get_current_user()
    scan = _get_scan_by_id(scan_id)
    if not scan:
        flash("Scan not found.", "error")
        return redirect(url_for("history"))
    # Security: only owner can view
    if scan.get("userId") != user["_id"]:
        abort(403)
    return render_template("scan_detail.html", user=user, scan=scan)


@app.route("/history/<scan_id>/delete", methods=["POST"])
@login_required
def delete_scan(scan_id):
    user    = get_current_user()
    deleted = _delete_scan(scan_id, user["_id"])
    if deleted:
        flash("Scan deleted.", "success")
    else:
        flash("Could not delete scan — it may not exist or belong to another user.", "error")
    return redirect(url_for("history"))


# ============================================================
# ROUTE — LEGACY (index.html redirect)
# ============================================================

@app.route("/index")
def legacy_index():
    return redirect(url_for("home"))


@app.route("/profile/view")
@login_required
def profile_view_alias():
    return redirect(url_for("view_profile"))


# ============================================================
# ENTRY POINT
# ============================================================

if __name__ == "__main__":
    # Only run with debug=True in development. Set to False for production.
    debug_mode = os.getenv("FLASK_DEBUG", "1").strip() == "1"
    app.run(debug=debug_mode, port=5000)
