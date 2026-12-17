"""ClinicCare - appointment booking plus no-show prediction for clinics.

A full-stack Flask app with session login, a live clinic dashboard,
doctor rosters, patient records, appointment booking plus an explainable
no-show risk score for every upcoming visit. The score helps front-desk
teams send reminders where they matter most.
"""
import csv
import io
import os
import sqlite3
from datetime import date, datetime, timedelta
from functools import wraps

from flask import (Flask, Response, jsonify, render_template, request,
                   session)
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "cliniccare-dev-key-change-me")
DB_PATH = os.environ.get(
    "CLINICCARE_DB",
    os.path.join(os.path.dirname(__file__), "cliniccare.db"))

DEMO_EMAIL = "demo@cliniccare.app"
DEMO_PASSWORD = "demo1234"

STATUSES = ("scheduled", "confirmed", "completed", "no_show", "cancelled")
VISIT_TYPES = ("Consultation", "Follow-up", "Checkup", "Procedure",
               "Lab review")


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def no_show_risk(appt, today=None):
    """Explainable 0-100 score: how likely this patient is to miss."""
    today = today or date.today()
    if appt["status"] in ("completed", "cancelled"):
        return 0
    if appt["status"] == "no_show":
        return 100
    visit = date.fromisoformat(appt["visit_date"])
    lead_days = max(0, (visit - today).days)
    score = 12
    score += min(42, int(appt["previous_no_shows"] or 0) * 14)
    if lead_days > 14:
        score += 12
    elif lead_days > 7:
        score += 7
    elif lead_days == 0:
        score -= 5
    distance = float(appt["distance_km"] or 0)
    if distance > 20:
        score += 10
    elif distance > 10:
        score += 5
    if appt["reminder_confirmed"]:
        score -= 8
    else:
        score += 12
    if appt["first_visit"]:
        score += 8
    if appt["visit_type"] == "Follow-up":
        score -= 4
    if visit.weekday() >= 5:
        score += 5
    try:
        hour = int(str(appt["visit_time"]).split(":")[0])
    except (ValueError, IndexError):
        hour = 10
    if hour < 9:
        score += 4
    if appt["status"] == "confirmed":
        score -= 6
    return max(2, min(96, score))


def risk_band(score):
    if score >= 60:
        return "High"
    if score >= 35:
        return "Medium"
    return "Low"


def risk_reasons(appt, today=None):
    """Plain-language drivers behind the score, strongest first."""
    today = today or date.today()
    reasons = []
    missed = int(appt["previous_no_shows"] or 0)
    if missed:
        reasons.append(f"Missed {missed} past appointment"
                       + ("s" if missed > 1 else ""))
    if not appt["reminder_confirmed"]:
        reasons.append("Reminder not confirmed yet")
    lead_days = max(0, (date.fromisoformat(appt["visit_date"]) - today).days)
    if lead_days > 7:
        reasons.append(f"Booked {lead_days} days ahead")
    if float(appt["distance_km"] or 0) > 10:
        reasons.append(f"Travels {appt['distance_km']:g} km to the clinic")
    if appt["first_visit"]:
        reasons.append("First visit to this clinic")
    if appt["reminder_confirmed"]:
        reasons.append("Reminder confirmed by patient")
    if appt["visit_type"] == "Follow-up":
        reasons.append("Follow-up visit with a known doctor")
    return reasons[:3]


def recommended_action(score):
    if score >= 60:
        return "Call the patient today plus offer a closer slot"
    if score >= 35:
        return "Send a reminder message plus ask for confirmation"
    return "Standard reminder is enough"


def init_db():
    conn = db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY, name TEXT, email TEXT UNIQUE, password TEXT);
    CREATE TABLE IF NOT EXISTS doctors(
        id INTEGER PRIMARY KEY, name TEXT, specialty TEXT, room TEXT);
    CREATE TABLE IF NOT EXISTS patients(
        id INTEGER PRIMARY KEY, name TEXT, phone TEXT, age INTEGER);
    CREATE TABLE IF NOT EXISTS appointments(
        id INTEGER PRIMARY KEY, patient_id INTEGER, doctor_id INTEGER,
        visit_date TEXT, visit_time TEXT, visit_type TEXT, status TEXT,
        previous_no_shows INTEGER, distance_km REAL,
        reminder_confirmed INTEGER, first_visit INTEGER, notes TEXT);
    """)
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        seed(conn)
    conn.commit()
    conn.close()


def seed(conn):
    conn.execute(
        "INSERT INTO users(name,email,password) VALUES(?,?,?)",
        ("Front Desk", DEMO_EMAIL, generate_password_hash(DEMO_PASSWORD)))
    doctors = [
        ("Dr. Ayesha Khan", "General Physician", "Room 1"),
        ("Dr. Bilal Ahmed", "Cardiologist", "Room 2"),
        ("Dr. Sara Malik", "Dermatologist", "Room 3"),
        ("Dr. Omar Farooq", "Physiotherapist", "Room 4"),
        ("Dr. Hira Shahid", "Dentist", "Room 5"),
    ]
    conn.executemany(
        "INSERT INTO doctors(name,specialty,room) VALUES(?,?,?)", doctors)
    patients = [
        ("Ali Raza", "0300-1112233", 34), ("Fatima Noor", "0321-4455667", 28),
        ("Hassan Javed", "0333-7788990", 52), ("Maryam Tariq", "0345-1212121", 41),
        ("Usman Ghani", "0301-3434343", 63), ("Zainab Iqbal", "0322-5656565", 24),
        ("Ahmed Sheikh", "0331-7878787", 47), ("Noor Fatima", "0346-9090909", 19),
        ("Kamran Aslam", "0302-2323232", 58), ("Iqra Bibi", "0334-4545454", 36),
        ("Shahid Mehmood", "0305-6767676", 71), ("Areeba Khan", "0323-8989898", 30),
    ]
    conn.executemany(
        "INSERT INTO patients(name,phone,age) VALUES(?,?,?)", patients)
    today = date.today()
    # patient, doctor, day offset, time, type, status, past misses,
    # distance km, reminder confirmed, first visit
    rows = [
        (1, 1, -9, "10:00", "Consultation", "completed", 0, 4, 1, 0),
        (2, 3, -8, "11:30", "Consultation", "completed", 0, 6, 1, 1),
        (3, 2, -7, "09:00", "Follow-up", "no_show", 2, 18, 0, 0),
        (4, 5, -6, "12:00", "Checkup", "completed", 0, 3, 1, 0),
        (5, 2, -5, "10:30", "Follow-up", "completed", 1, 12, 1, 0),
        (6, 1, -4, "16:00", "Consultation", "no_show", 1, 22, 0, 1),
        (7, 4, -3, "15:00", "Procedure", "completed", 0, 8, 1, 0),
        (8, 3, -2, "13:00", "Lab review", "completed", 0, 5, 1, 0),
        (9, 1, -1, "10:00", "Checkup", "completed", 0, 7, 1, 0),
        (10, 5, 0, "09:30", "Procedure", "confirmed", 0, 4, 1, 0),
        (11, 2, 0, "11:00", "Follow-up", "scheduled", 3, 26, 0, 0),
        (1, 4, 0, "14:00", "Follow-up", "confirmed", 0, 4, 1, 0),
        (12, 3, 1, "10:00", "Consultation", "scheduled", 0, 15, 0, 1),
        (3, 2, 1, "12:30", "Follow-up", "scheduled", 3, 18, 0, 0),
        (4, 1, 2, "09:00", "Checkup", "confirmed", 0, 3, 1, 0),
        (7, 4, 3, "15:30", "Procedure", "scheduled", 1, 8, 0, 0),
        (8, 5, 4, "11:00", "Checkup", "confirmed", 0, 5, 1, 1),
        (6, 1, 6, "16:30", "Consultation", "scheduled", 2, 22, 0, 0),
        (9, 2, 8, "10:00", "Follow-up", "scheduled", 0, 7, 1, 0),
        (2, 3, 10, "12:00", "Lab review", "scheduled", 0, 6, 0, 0),
    ]
    for (pid, did, offset, time_, vtype, status, misses, dist,
         reminded, first) in rows:
        conn.execute(
            "INSERT INTO appointments(patient_id,doctor_id,visit_date,"
            "visit_time,visit_type,status,previous_no_shows,distance_km,"
            "reminder_confirmed,first_visit,notes) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (pid, did, (today + timedelta(days=offset)).isoformat(), time_,
             vtype, status, misses, dist, reminded, first, ""))


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            return jsonify(error="Login required"), 401
        return view(*args, **kwargs)
    return wrapped


def appointment_rows(conn):
    return conn.execute(
        "SELECT a.*, p.name AS patient_name, p.phone AS patient_phone,"
        " p.age AS patient_age, d.name AS doctor_name,"
        " d.specialty AS specialty, d.room AS room"
        " FROM appointments a"
        " JOIN patients p ON p.id = a.patient_id"
        " JOIN doctors d ON d.id = a.doctor_id"
        " ORDER BY a.visit_date, a.visit_time").fetchall()


def serialize(row):
    score = no_show_risk(row)
    return {
        "id": row["id"], "patient": row["patient_name"],
        "phone": row["patient_phone"], "age": row["patient_age"],
        "doctor": row["doctor_name"], "specialty": row["specialty"],
        "room": row["room"], "visit_date": row["visit_date"],
        "visit_time": row["visit_time"], "visit_type": row["visit_type"],
        "status": row["status"],
        "previous_no_shows": row["previous_no_shows"],
        "distance_km": row["distance_km"],
        "reminder_confirmed": bool(row["reminder_confirmed"]),
        "first_visit": bool(row["first_visit"]),
        "risk_score": score, "risk_band": risk_band(score),
        "risk_reasons": risk_reasons(row),
        "recommended_action": recommended_action(score),
    }


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    conn = db()
    user = conn.execute("SELECT * FROM users WHERE email=?",
                        ((data.get("email") or "").strip().lower(),)).fetchone()
    conn.close()
    if not user or not check_password_hash(user["password"],
                                           data.get("password") or ""):
        return jsonify(error="Invalid email or password"), 401
    session["user_id"] = user["id"]
    session["user_name"] = user["name"]
    return jsonify(ok=True, name=user["name"])


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify(ok=True)


@app.route("/api/summary")
@login_required
def summary():
    conn = db()
    rows = [serialize(r) for r in appointment_rows(conn)]
    doctors = [dict(r) for r in conn.execute(
        "SELECT * FROM doctors ORDER BY id").fetchall()]
    patient_count = conn.execute(
        "SELECT COUNT(*) FROM patients").fetchone()[0]
    conn.close()
    today = date.today()
    upcoming = [r for r in rows if r["status"] in ("scheduled", "confirmed")
                and r["visit_date"] >= today.isoformat()]
    finished = [r for r in rows if r["status"] in ("completed", "no_show")]
    completed = [r for r in finished if r["status"] == "completed"]
    next7 = []
    for i in range(7):
        day = today + timedelta(days=i)
        day_rows = [r for r in upcoming
                    if r["visit_date"] == day.isoformat()]
        next7.append({
            "label": day.strftime("%a"), "date": day.isoformat(),
            "count": len(day_rows),
            "high_risk": sum(1 for r in day_rows
                             if r["risk_band"] == "High")})
    for doc in doctors:
        doc["upcoming"] = sum(1 for r in upcoming
                              if r["doctor"] == doc["name"])
    return jsonify(
        today_count=sum(1 for r in upcoming
                        if r["visit_date"] == today.isoformat()),
        upcoming_count=len(upcoming),
        high_risk_count=sum(1 for r in upcoming
                            if r["risk_band"] == "High"),
        avg_risk=round(sum(r["risk_score"] for r in upcoming)
                       / len(upcoming)) if upcoming else 0,
        completion_rate=round(100 * len(completed) / len(finished))
        if finished else 0,
        no_show_count=len(finished) - len(completed),
        doctor_count=len(doctors), patient_count=patient_count,
        appointment_count=len(rows), next7=next7, doctors=doctors,
        appointments=rows)


@app.route("/api/appointments", methods=["GET", "POST"])
@login_required
def appointments():
    conn = db()
    if request.method == "GET":
        rows = [serialize(r) for r in appointment_rows(conn)]
        conn.close()
        return jsonify(appointments=rows)
    data = request.get_json(silent=True) or {}
    patient_name = (data.get("patient") or "").strip()
    visit_date = (data.get("visit_date") or "").strip()
    visit_time = (data.get("visit_time") or "10:00").strip()
    try:
        doctor_id = int(data.get("doctor_id") or 0)
        parsed_date = date.fromisoformat(visit_date)
        datetime.strptime(visit_time, "%H:%M")
    except (TypeError, ValueError):
        conn.close()
        return jsonify(error="A valid date plus time are required"), 400
    if not patient_name or parsed_date < date.today():
        conn.close()
        return jsonify(error="Patient name plus a future date are required"), 400
    doctor = conn.execute("SELECT id FROM doctors WHERE id=?",
                          (doctor_id,)).fetchone()
    if not doctor:
        conn.close()
        return jsonify(error="Please choose a doctor"), 400
    clash = conn.execute(
        "SELECT id FROM appointments WHERE doctor_id=? AND visit_date=?"
        " AND visit_time=? AND status IN ('scheduled','confirmed')",
        (doctor_id, visit_date, visit_time)).fetchone()
    if clash:
        conn.close()
        return jsonify(error="That doctor already has a visit at this time"), 409
    patient = conn.execute(
        "SELECT id FROM patients WHERE lower(name)=lower(?)",
        (patient_name,)).fetchone()
    if patient:
        patient_id = patient["id"]
    else:
        cur = conn.execute(
            "INSERT INTO patients(name,phone,age) VALUES(?,?,?)",
            (patient_name, (data.get("phone") or "").strip(),
             int(data.get("age") or 0) or None))
        patient_id = cur.lastrowid
    visit_type = data.get("visit_type") or "Consultation"
    if visit_type not in VISIT_TYPES:
        visit_type = "Consultation"
    cur = conn.execute(
        "INSERT INTO appointments(patient_id,doctor_id,visit_date,visit_time,"
        "visit_type,status,previous_no_shows,distance_km,reminder_confirmed,"
        "first_visit,notes) VALUES(?,?,?,?,?,'scheduled',?,?,?,?,?)",
        (patient_id, doctor_id, visit_date, visit_time, visit_type,
         max(0, int(data.get("previous_no_shows") or 0)),
         max(0.0, float(data.get("distance_km") or 0)),
         1 if data.get("reminder_confirmed") else 0,
         1 if data.get("first_visit") else 0,
         (data.get("notes") or "").strip()))
    conn.commit()
    row = [r for r in appointment_rows(conn) if r["id"] == cur.lastrowid][0]
    conn.close()
    return jsonify(appointment=serialize(row)), 201


@app.route("/api/appointments/<int:appt_id>/status", methods=["POST"])
@login_required
def set_status(appt_id):
    data = request.get_json(silent=True) or {}
    status = data.get("status") or ""
    if status not in STATUSES:
        return jsonify(error="Unknown status"), 400
    conn = db()
    cur = conn.execute("UPDATE appointments SET status=? WHERE id=?",
                       (status, appt_id))
    conn.commit()
    if cur.rowcount == 0:
        conn.close()
        return jsonify(error="Appointment not found"), 404
    row = [r for r in appointment_rows(conn) if r["id"] == appt_id][0]
    conn.close()
    return jsonify(appointment=serialize(row))


@app.route("/api/doctors")
@login_required
def doctors():
    conn = db()
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM doctors ORDER BY id").fetchall()]
    conn.close()
    return jsonify(doctors=rows)


@app.route("/api/patients")
@login_required
def patients():
    conn = db()
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM patients ORDER BY name").fetchall()]
    conn.close()
    return jsonify(patients=rows)


@app.route("/export.csv")
@login_required
def export_csv():
    conn = db()
    rows = [serialize(r) for r in appointment_rows(conn)]
    conn.close()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Patient", "Phone", "Doctor", "Specialty", "Date",
                     "Time", "Visit type", "Status", "No-show risk %",
                     "Risk band", "Recommended action"])
    for r in rows:
        writer.writerow([r["patient"], r["phone"], r["doctor"],
                         r["specialty"], r["visit_date"], r["visit_time"],
                         r["visit_type"], r["status"], r["risk_score"],
                         r["risk_band"], r["recommended_action"]])
    return Response(buffer.getvalue(), mimetype="text/csv", headers={
        "Content-Disposition": "attachment; filename=cliniccare.csv"})


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)),
            debug=False)
