# ERIMS: Emergency Resource & Inventory Management System

Django + PostgreSQL. One project containing the database, the stock logic, the web pages and the dashboard.

## What it does
- Tracks supplies **per batch and per location**, with expiry dates; every change is logged (audit trail).
- **Alerts:** low stock (below reorder level), expiring soon, expired.
- **Emergencies:** each has a response location and a list of required supplies.
- **Readiness check:** required vs available at the response location, with a **transfer plan** from other
  locations (earliest expiry first, never below a source's reorder level) and a flag for what still needs
  **procurement**. One click executes the transfers, all-or-nothing.
- **Roles:** Admin, Inventory Manager (can change stock), Viewer (read only).
- **Dashboard** with key numbers, active emergencies and a coverage chart.

## Run it (Windows PowerShell; Mac/Linux: `python3`, `source venv/bin/activate`)

### 1. One-time setup
```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```
In **SQL Shell (psql)** or pgAdmin's Query Tool (skip any line that says "already exists"):
```sql
CREATE USER erims_user WITH PASSWORD 'erims_pass';
ALTER USER erims_user CREATEDB;
CREATE DATABASE erims OWNER erims_user;
```

### 2. Build the database and load demo data
```powershell
python manage.py makemigrations inventory emergencies
python manage.py migrate
python manage.py seed_data --with-users --reset
```

### 3. Check and start
```powershell
python manage.py check
python manage.py test
python manage.py runserver
```
Open http://127.0.0.1:8000. Demo users: `admin`, `manager`, `viewer`, all with password `Erims@2026`.

## Try this (3-minute demo)
1. Log in as `manager`, open **Emergencies** and the active cyclone.
2. Water and medical kits are short at the response location. The plan shows where stock would come from.
3. Click **Execute planned transfers**. Readiness rises.
4. Open **Transactions** to see every move in the audit trail. Items still short are marked "Procurement needed".

## Where things are
| Folder | Contents |
|---|---|
| `inventory/` | Locations, supplies, batches, transactions, stock rules (`services.py`), stock pages, alerts |
| `emergencies/` | Emergencies and requirements, readiness check, transfer rules (`planning.py`), pages |
| `accounts/` | Roles and the dashboard |
| `templates/`, `static/` | Pages and CSS |
| `docs/` | ER diagram, SQL queries, the old Week 1 guide (`week1-guide.md`) |
| `build.sh`, `render.yaml` | Deployment to Render |

## Deploy to Render
Push to GitHub (including every `migrations` folder), then Render dashboard -> New -> Blueprint -> select the repo.
Enter a `DEMO_PASSWORD` when asked. The first visit after idle takes about a minute; the free database expires
after a limited time, so note its expiry date.

## Useful commands
| Command | Purpose |
|---|---|
| `python manage.py seed_data --with-users --reset` | Wipe stock and events, reload demo data |
| `python manage.py setup_roles` | Create or update role groups |
| `python manage.py createsuperuser` | Extra admin account |
| `python manage.py test` | Run all tests |
