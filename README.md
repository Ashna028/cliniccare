# ClinicCare — Smart Clinic Appointments

ClinicCare is a full-stack web app built for clinics that lose time to empty appointment slots. Front-desk staff book visits for every doctor from one dashboard. Each upcoming visit gets a no-show risk score. The riskiest patients surface first so reminder calls happen where they actually save the slot.

## The problem

Missed appointments cost clinics real money. A doctor sits idle while another patient could have taken that time. Most clinics only react after the patient fails to show up. ClinicCare flips that around. It predicts which visits are likely to be missed while there is still time to confirm, remind or refill the slot.

## Features

- **Secure login** with hashed passwords plus session handling
- **Live clinic dashboard** showing visits today, upcoming load, high-risk count plus completion rate
- **No-show risk score** on every upcoming visit with Low, Medium or High bands
- **Plain-language risk reasons** under each appointment so staff know exactly why a score is high
- **Recommended action** per visit, from a standard reminder to a same-day phone call
- **Appointment booking** with doctor selection, visit types plus double-booking protection
- **One-click status flow** for confirm, completed, no-show plus cancelled
- **Search plus filters** by patient, doctor, visit type, status or risk level
- **Next 7 days chart** showing daily visit load with the high-risk share in red
- **Doctor roster** with specialty, room plus upcoming load per doctor
- **REST API** for summary data, appointments, doctors plus patients
- **CSV export** of the full appointment list with risk scores
- **Seeded demo data** with 5 doctors, 12 patients plus 20 appointments so the dashboard feels alive on first login
- **Responsive design** that works on phones, tablets plus desktops

## How the risk score works

Each upcoming visit gets a score from 0 to 100. Past missed visits carry the most weight. The score also rises with long booking gaps, unconfirmed reminders, long travel distance plus first visits. Confirmed reminders plus follow-up visits pull the score down. A score of 60 or more flags the visit as high risk. Staff then call that patient the same day instead of discovering the empty slot later.

## Tech stack

- Python with Flask for the backend
- SQLite for storage
- Vanilla JavaScript plus custom CSS for the frontend
- Pytest test suite covering auth, risk scoring, booking, double-booking protection, status flow plus CSV export

## Run it locally

```bash
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5000 in your browser.

Demo login:

- Email: `demo@cliniccare.app`
- Password: `demo1234`

## Run the tests

```bash
python -m pytest tests/ -q
```

## API overview

| Route | Method | Purpose |
| --- | --- | --- |
| `/api/summary` | GET | Dashboard totals, 7-day chart, doctors plus appointments |
| `/api/appointments` | GET / POST | List appointments or book a new one |
| `/api/appointments/<id>/status` | POST | Confirm, complete, mark no-show or cancel |
| `/api/doctors` | GET | Doctor roster with specialties |
| `/api/patients` | GET | Patient records |
| `/export.csv` | GET | Download appointments with risk scores |

## Use case

A small clinic with five doctors books around thirty visits a day. Even a ten percent no-show rate wastes three doctor slots daily. ClinicCare shows the front desk exactly which three visits need a call in the morning. Confirmed slots stay filled. Freed slots get offered to waiting patients. The same build adapts easily for dental clinics, physiotherapy centres, salons plus any business that runs on appointments.
