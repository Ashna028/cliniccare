import os
import sys
import tempfile
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["CLINICCARE_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")

import app as cliniccare  # noqa: E402


def client():
    cliniccare.app.config["TESTING"] = True
    return cliniccare.app.test_client()


def login(c):
    return c.post("/login", json={"email": "demo@cliniccare.app",
                                  "password": "demo1234"})


def future(days=5):
    return (date.today() + timedelta(days=days)).isoformat()


def test_login_required():
    c = client()
    assert c.get("/api/summary").status_code == 401
    assert c.post("/login", json={"email": "demo@cliniccare.app",
                                  "password": "wrong"}).status_code == 401


def test_summary_seed_data():
    c = client()
    assert login(c).status_code == 200
    data = c.get("/api/summary").get_json()
    assert data["doctor_count"] == 5
    assert data["patient_count"] >= 12
    assert data["appointment_count"] >= 20
    assert data["upcoming_count"] >= 8
    assert data["high_risk_count"] >= 1
    assert 0 <= data["completion_rate"] <= 100
    assert len(data["next7"]) == 7


def test_risk_score_bands():
    base = {"status": "scheduled", "visit_date": future(2),
            "visit_time": "10:00", "visit_type": "Consultation",
            "previous_no_shows": 0, "distance_km": 3,
            "reminder_confirmed": 1, "first_visit": 0}
    low = cliniccare.no_show_risk(base)
    assert cliniccare.risk_band(low) == "Low"
    risky = dict(base, previous_no_shows=3, distance_km=30,
                 reminder_confirmed=0, first_visit=1,
                 visit_date=future(20))
    high = cliniccare.no_show_risk(risky)
    assert cliniccare.risk_band(high) == "High"
    assert high > low
    assert cliniccare.no_show_risk(dict(base, status="completed")) == 0
    assert cliniccare.no_show_risk(dict(base, status="no_show")) == 100


def test_book_appointment():
    c = client()
    login(c)
    res = c.post("/api/appointments", json={
        "patient": "Test Patient", "phone": "0300-9998877",
        "doctor_id": 1, "visit_date": future(3), "visit_time": "17:30",
        "visit_type": "Checkup", "previous_no_shows": 2,
        "distance_km": 25, "reminder_confirmed": False,
        "first_visit": True})
    assert res.status_code == 201
    appt = res.get_json()["appointment"]
    assert appt["patient"] == "Test Patient"
    assert appt["risk_band"] in ("Medium", "High")
    assert appt["risk_reasons"]
    assert appt["recommended_action"]


def test_double_booking_blocked():
    c = client()
    login(c)
    payload = {"patient": "First Booker", "doctor_id": 2,
               "visit_date": future(4), "visit_time": "18:00"}
    assert c.post("/api/appointments", json=payload).status_code == 201
    clash = dict(payload, patient="Second Booker")
    assert c.post("/api/appointments", json=clash).status_code == 409


def test_invalid_booking_rejected():
    c = client()
    login(c)
    past = (date.today() - timedelta(days=1)).isoformat()
    assert c.post("/api/appointments", json={
        "patient": "Past Patient", "doctor_id": 1,
        "visit_date": past, "visit_time": "10:00"}).status_code == 400
    assert c.post("/api/appointments", json={
        "patient": "", "doctor_id": 1,
        "visit_date": future(), "visit_time": "10:00"}).status_code == 400
    assert c.post("/api/appointments", json={
        "patient": "No Doctor", "doctor_id": 999,
        "visit_date": future(), "visit_time": "10:00"}).status_code == 400


def test_status_flow():
    c = client()
    login(c)
    appts = c.get("/api/appointments").get_json()["appointments"]
    target = [a for a in appts if a["status"] == "scheduled"][0]
    res = c.post(f"/api/appointments/{target['id']}/status",
                 json={"status": "confirmed"})
    assert res.status_code == 200
    assert res.get_json()["appointment"]["status"] == "confirmed"
    assert c.post(f"/api/appointments/{target['id']}/status",
                  json={"status": "bogus"}).status_code == 400
    assert c.post("/api/appointments/99999/status",
                  json={"status": "completed"}).status_code == 404


def test_doctors_patients_csv():
    c = client()
    login(c)
    assert len(c.get("/api/doctors").get_json()["doctors"]) == 5
    assert len(c.get("/api/patients").get_json()["patients"]) >= 12
    csv_res = c.get("/export.csv")
    assert csv_res.status_code == 200
    assert b"No-show risk" in csv_res.data
