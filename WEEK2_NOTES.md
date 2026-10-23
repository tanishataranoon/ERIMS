# ERIMS Week 2 patch: pages, readiness check, transfer plan, dashboard

## Apply it
Unzip this over your project folder (the one that contains `manage.py`).
It ADDS new files and REPLACES these four existing files:

- `config/urls.py` (adds the inventory and emergencies URLs)
- `accounts/views.py` (new dashboard view)
- `templates/base.html` (new navigation)
- `templates/home.html` (new dashboard)

If you edited any of those four, merge by hand instead of overwriting.
No new migrations and no new packages are needed.

## Check it
```powershell
python manage.py test
python manage.py runserver
```
Expected: all tests pass (about 53 in total). I could not run Django in my environment,
so only the planning rules (12 tests, no database needed) were executed by me.
Paste any error here and I will fix it.

## What was added
| Area | Files |
|---|---|
| Transfer rules (pure Python) | `emergencies/planning.py`, `emergencies/test_planning.py` |
| Readiness + execute transfers | `emergencies/readiness.py` |
| Emergency pages | `emergencies/views.py`, `forms.py`, `urls.py`, `templates/emergencies/*` |
| Stock pages and forms | `inventory/views.py`, `forms.py`, `urls.py`, `alerts.py`, `templates/inventory/*` |
| Dashboard and navigation | `accounts/views.py`, `templates/home.html`, `templates/base.html` |
| Tests | `emergencies/tests.py`, `inventory/test_views.py` |

## The transfer rules (also in the header of `emergencies/planning.py`)
1. Gap = required - usable stock already at the response location.
2. Only usable (non-expired) stock at other locations is used.
3. A source location never drops below the supply's reorder level.
4. Earliest expiry first (no-expiry stock last), then largest batch first.
5. Whatever cannot be covered is marked "Procurement needed".

"Execute planned transfers" recalculates the plan at that moment and moves the stock
all-or-nothing through `inventory/services.py`, so it is audited like any other movement.

## Click-through checklist (about 10 minutes)
1. Log in as `viewer`: Stock, Alerts, Transactions and Emergencies load; no action buttons appear.
2. Log in as `manager`: "Stock actions" menu appears. Try Receive, then Dispatch more than exists (you should see an error, stock unchanged).
3. Emergencies -> open the cyclone: check required vs available, the plan, and the chart.
4. Click "Execute planned transfers", then reload: statuses change, and the moves appear under Transactions.
5. Add a requirement, then try adding the same supply again (should be rejected).

## Demo story
Open the active cyclone -> water and medical kits are short -> the plan shows which locations
give stock (earliest expiry first) -> execute -> readiness rises -> open Transactions to show the audit trail
-> point out the items that still need procurement.
