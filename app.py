from flask import Flask, request, jsonify, send_from_directory, send_file
from werkzeug.utils import secure_filename
import os, json, re, datetime

app = Flask(__name__)

UPLOAD_FOLDER = "uploads"
DB_FILE = "students.json"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

if not os.path.exists(DB_FILE):
    with open(DB_FILE, "w") as f:
        json.dump({}, f)

def read_db():
    with open(DB_FILE, "r") as f:
        return json.load(f)

def write_db(db):
    with open(DB_FILE, "w") as f:
        json.dump(db, f, indent=2)

# ----- Serve frontend -----
@app.route("/")
def home():
    return send_file("index.html")

# ----- Upload timetable -----
@app.route("/student/<roll>/upload_timetable", methods=["POST"])
def upload_timetable(roll):
    if "file" not in request.files:
        return jsonify({"error": "file missing"}), 400
    file = request.files["file"]
    filename = secure_filename(f"{roll}_{file.filename}")
    filepath = os.path.join(UPLOAD_FOLDER, filename)
    file.save(filepath)
    db = read_db()
    db.setdefault(roll, {})
    db[roll]["timetable"] = f"/uploads/{filename}"
    write_db(db)
    return jsonify({"status":"ok","file_url":f"/uploads/{filename}"})

@app.route("/uploads/<filename>")
def uploads(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)

# ----- Create/update profile -----
@app.route("/student/create", methods=["POST"])
def create_profile():
    data = request.form
    roll = data.get("roll")
    if not roll:
        return jsonify({"error":"roll required"}), 400
    db = read_db()
    db.setdefault(roll, {})
    db[roll]["name"] = data.get("name","")
    db[roll]["branch"] = data.get("branch","")
    db[roll]["year"] = data.get("year","")
    write_db(db)
    return jsonify({"status":"ok","profile":db[roll]})

# ----- Simple deterministic sample data -----
def sample_data(roll):
    subjects = ["maths","dsa","dbms","os","cn"]
    base = sum(ord(c) for c in roll.lower())
    arr = []
    for i,s in enumerate(subjects):
        att = 60 + ((base + i*13) % 41)   # 60..100
        marks = 30 + ((base + i*7) % 71) # 30..100
        arr.append({"subject": s, "attendance": att, "marks": marks})
    return arr

# ----- Intent detection helpers -----
SUBJECT_ALIASES = {
    "math": "maths", "mathematics": "maths", "maths": "maths",
    "dsa": "dsa", "data structures": "dsa", "data-structures": "dsa",
    "dbms": "dbms", "database": "dbms", "database management": "dbms",
    "os": "os", "operating system": "os", "operating systems": "os",
    "cn": "cn", "computer networks": "cn", "networks": "cn"
}

def detect_subject(msg):
    msg = msg.lower()
    # search for any alias word
    for alias, canonical in SUBJECT_ALIASES.items():
        if re.search(r"\b" + re.escape(alias) + r"\b", msg):
            return canonical
    return None

def detect_intent(msg):
    msg = msg.lower()
    if any(w in msg for w in ["attendance", "present", "absent", "attend"]):
        return "attendance"
    if any(w in msg for w in ["mark", "score", "grade", "percentage"]):
        return "marks"
    if "timetable" in msg or "time table" in msg or "schedule" in msg:
        return "timetable"
    if "assign" in msg or "homework" in msg or "task" in msg:
        return "assignments"
    if any(w in msg for w in ["profile", "who am i", "my details", "details"]):
        return "profile"
    # fallback: check for short single-word queries
    if len(msg.split()) <= 3 and msg.strip() in ["attendance","marks","timetable","profile"]:
        return msg.strip()
    return "unknown"

# ----- Chat endpoint -----
@app.route("/chat", methods=["POST"])
def chat():
    # Accept either form data or json
    roll = request.form.get("roll") or (request.json and request.json.get("roll"))
    message = (request.form.get("message") or (request.json and request.json.get("message")) or "").strip()
    if not roll or not message:
        return jsonify({"error":"roll and message required"}), 400

    db = read_db()
    db.setdefault(roll, {})
    if "data" not in db[roll]:
        db[roll]["data"] = sample_data(roll)
        write_db(db)

    intent = detect_intent(message)
    subj = detect_subject(message)

    # Subject-specific helper
    def find_subject_data(s):
        for item in db[roll]["data"]:
            if item["subject"] == s:
                return item
        return None

    # Process intents
    if intent == "attendance":
        if subj:
            d = find_subject_data(subj)
            if d:
                return jsonify({"reply": f"{d['subject'].upper()}: {d['attendance']}% attendance"})
            else:
                return jsonify({"reply": f"No attendance data for {subj}."})
        lines = "\n".join(f"{x['subject'].upper()}: {x['attendance']}%" for x in db[roll]["data"])
        return jsonify({"reply": f"Attendance for {roll}:\n{lines}"})

    if intent == "marks":
        if subj:
            d = find_subject_data(subj)
            if d:
                return jsonify({"reply": f"{d['subject'].upper()}: {d['marks']}/100"})
            else:
                return jsonify({"reply": f"No marks data for {subj}."})
        lines = "\n".join(f"{x['subject'].upper()}: {x['marks']}/100" for x in db[roll]["data"])
        return jsonify({"reply": f"Marks for {roll}:\n{lines}"})

    if intent == "timetable":
        tt = db[roll].get("timetable")
        if tt:
            return jsonify({"reply": f"Your timetable: {tt}"})
        return jsonify({"reply": "No timetable uploaded. Use the upload form to add one."})

    if intent == "assignments":
        sample = [
            {"subject":"dsa","title":"Linked List Implementation","due":"2025-12-01"},
            {"subject":"dbms","title":"ER Diagram","due":"2025-12-05"}
        ]
        lines = "\n".join(f"{a['subject'].upper()} — {a['title']} (due {a['due']})" for a in sample)
        return jsonify({"reply": f"Open assignments:\n{lines}"})

    if intent == "profile":
        p = db[roll]
        return jsonify({"reply": f"Profile:\nName: {p.get('name','-')}\nBranch: {p.get('branch','-')}\nYear: {p.get('year','-')}"})

    # Fallback: try to infer by presence of keywords again (gives better coverage)
    # If still unknown, give helpful suggestions
    return jsonify({
        "reply": "Sorry, I couldn't understand. Try: \"my attendance\", \"marks in DSA\", \"show timetable\", \"profile\", or \"assignments\"."
    })

if __name__ == "__main__":
    app.run(debug=True, port=5000)
