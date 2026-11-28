# ERIMS: Emergency Resource & Inventory Management System

Django + PostgreSQL. A public website, plus a staff app for tracking relief supplies, planning
emergency responses and buying what's missing. Inventory is the core; accounts, profiles and the
blog are built around it.

## What it does

**Public site (no sign-in needed)**

- Home page with an animated map of supply sites and routes to the active emergency, what ERIMS
  does, live figures from the database, milestones, the latest field updates and the roles.
- Field updates (blog): read posts and comment threads. About page.
- A simple header with **Sign in**.

**Accounts and verification**

- Sign up with a **permanent, unique username** (case-insensitive: `Tanisha` and `tanisha` can't
  both exist). A PostgreSQL trigger blocks any later change.
- Pick a role. The form asks for **work details that fit that role** (staff ID, assigned depot,
  supervisor, authority letter, etc.). Staff roles stay _pending_ until an admin approves, or are
  approved at once with a single-use **invite code**. Until then the person is a Community member.
- Every sign-in, failed sign-in, profile change, approval and export goes into an **activity log**.

**Profiles**

- Picture (stored in PostgreSQL), bio, organisation, job title, joined date.
- Others see more or less depending on who they are: guest, member, staff, or owner/admin.
- **Role-specific history** from the real tables: a manager sees their stock transactions, a
  coordinator their emergencies, a procurement officer the requests they handled, and so on.
- Edit, change password, delete the account (anonymised so the audit trail stays complete).

**Inventory and response (staff)**

- Stock per batch and per site with expiry dates; every change logged.
- Alerts: low stock, expiring soon, expired.
- Emergencies with a **location on the map**, a response site and required supplies.
- **Readiness check** and transfer plan (earliest expiry first, never below a source's reorder level),
  executed in one all-or-nothing step.
- **Procurement**: raise requests for whatever transfers can't cover, order them, then book the
  delivery straight into stock.
- **Map** of sites coloured by stock health, with emergencies and their supply lines.
- **CSV exports** of stock, transactions and readiness reports.
- A **dashboard for each role**, with charts, light and dark mode.

**Community**

- Staff write posts → admin approves → published. Comments with **replies to replies**,
  edit and remove your own, **bookmarks**, and **notifications** for replies, approvals and
  procurement updates.

## Roles

|                                                                | Community | Analyst | Inventory Manager | Coordinator | Logistics | Procurement | Admin                   |
| -------------------------------------------------------------- | --------- | ------- | ----------------- | ----------- | --------- | ----------- | ----------------------- |
| Read public site and blog                                      | ✅        | ✅      | ✅                | ✅          | ✅        | ✅          | ✅                      |
| Comment, reply, bookmark                                       | ✅        | ✅      | ✅                | ✅          | ✅        | ✅          | ✅                      |
| Write posts (reviewed)                                         |           | ✅      | ✅                | ✅          | ✅        | ✅          | ✅ (publishes directly) |
| See stock, alerts, map, emergencies; export CSV                |           | ✅      | ✅                | ✅          | ✅        | ✅          | ✅                      |
| Receive, adjust, write off stock                               |           |         | ✅                |             |           |             | ✅                      |
| Transfer, dispatch, execute readiness plans                    |           |         | ✅                |             | ✅        |             | ✅                      |
| Create and edit emergencies                                    |           |         |                   | ✅          |           |             | ✅                      |
| Raise procurement requests                                     |           |         | ✅                | ✅          |           | ✅          | ✅                      |
| Order or cancel procurement                                    |           |         |                   |             |           | ✅          | ✅                      |
| Book a procurement delivery into stock                         |           |         | ✅                |             |           |             | ✅                      |
| Approve people, invite codes, users, activity log, post review |           |         |                   |             |           |             | ✅                      |

The rules live in one place: `accounts/roles.py` (`CAPABILITIES`).

## Run it (Windows PowerShell; Mac/Linux: `python3`, `source venv/bin/activate`)

### 1. One-time setup

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

In **SQL Shell (psql)** or pgAdmin's Query Tool:

```sql
CREATE USER erims_user WITH PASSWORD 'erims_pass';
ALTER USER erims_user CREATEDB;
CREATE DATABASE erims OWNER erims_user;
```

> **Upgrading from the earlier version?** This version uses its own user table, so the old
> database can't be migrated. Recreate it once (this deletes the old demo data):
>
> ```sql
> DROP DATABASE erims;
> CREATE DATABASE erims OWNER erims_user;
> ```

### 2. Build the database and load demo data

The migrations are included, so there is no `makemigrations` step.

```powershell
python manage.py migrate
python manage.py seed_data --with-users --reset
```

### 3. Check and start

```powershell
python manage.py check
python manage.py test
python manage.py runserver
```

Open http://127.0.0.1:8000.

## Demo accounts

All use the password `Erims@2026`.

| Username      | Role                                   | Good for showing                                                |
| ------------- | -------------------------------------- | --------------------------------------------------------------- |
| `admin`       | Admin                                  | Access requests, invite codes, users, activity log, post review |
| `manager`     | Inventory Manager                      | Receiving and adjusting stock, booking deliveries               |
| `coordinator` | Emergency Coordinator                  | Creating emergencies on the map, raising procurement            |
| `logistics`   | Logistics Officer                      | Executing the transfer plan                                     |
| `procurement` | Procurement Officer                    | Ordering what's missing                                         |
| `analyst`     | Viewer / Analyst                       | Read-only dashboards and CSV exports                            |
| `member`      | Community member                       | Comments, replies and bookmarks only                            |
| `rahim`       | Community member, waiting for approval | An access request the admin can review                          |

Invite codes for trying the instant approval at sign-up: **`MNGR-2026`** (Inventory Manager) and
**`LOGI-2026`** (Logistics Officer). Each works once.

## Try this (5-minute demo)

1. Open the home page without signing in: the map animation, live figures and field updates.
   Open a post and read the reply thread.
2. **Sign up** as a new user, choose _Logistics Officer_, watch the form ask for depot and
   supervisor, and enter `LOGI-2026`. You're approved straight away.
3. Sign in as `admin`: review **rahim's** access request (see his work details), approve or decline.
4. Sign in as `coordinator`, open the cyclone emergency: the map shows where it is, the readiness
   table shows what's short. Click **Raise procurement for shortfalls**.
5. Sign in as `logistics` and click **Execute planned transfers**. Readiness rises.
6. Sign in as `procurement`, mark the request **ordered**. Then as `manager`, **receive** it into stock.
7. Open any profile while signed in as different people to see what each level reveals.

## Where things are

| Folder                    | Contents                                                                                          |
| ------------------------- | ------------------------------------------------------------------------------------------------- |
| `core/`                   | Public pages, files stored in PostgreSQL, notifications, milestones, template tags                |
| `accounts/`               | User, profile, roles and capabilities, sign-up and verification, history, admin tools, dashboards |
| `inventory/`              | Locations, supplies, batches, transactions, stock rules (`services.py`), map, CSV exports, alerts |
| `emergencies/`            | Emergencies and requirements, readiness check, transfer rules (`planning.py`)                     |
| `procurement/`            | Procurement requests from shortfall to delivery                                                   |
| `blog/`                   | Posts, review workflow, threaded comments, bookmarks                                              |
| `templates/`, `static/`   | Pages, CSS (`erims.css` for the app, `public.css` for the public site) and JavaScript             |
| `docs/`                   | ER diagrams, SQL queries (including the username trigger and a recursive comment-thread query)    |
| `build.sh`, `render.yaml` | Deployment to Render                                                                              |

## Deploy to Render

Push to GitHub (the `migrations` folders are included), then in the Render dashboard choose
New → Blueprint → select the repo. Enter a `DEMO_PASSWORD` when asked. The first visit after
idle takes about a minute. The free database expires after a limited time, so note its expiry date.
Uploaded pictures are stored in the database, so they survive redeploys.

## Useful commands

| Command                                           | Purpose                                                              |
| ------------------------------------------------- | -------------------------------------------------------------------- |
| `python manage.py seed_data --with-users --reset` | Reload stock, emergencies and procurement (users and posts are kept) |
| `python manage.py setup_roles`                    | Create or update the role groups                                     |
| `python manage.py createsuperuser`                | Extra admin account                                                  |
| `python manage.py test`                           | Run all tests (106)                                                  |
