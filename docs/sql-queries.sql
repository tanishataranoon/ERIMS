-- ERIMS key SQL queries
-- Run in pgAdmin's Query Tool or in psql:  psql -U erims_user -d erims
-- The app answers the same questions through the Django ORM. Table names are Django's (app_model).

-- 1. Current usable stock per supply per location (expired batches excluded)
SELECT l.code      AS location,
       s.sku,
       s.name      AS supply,
       SUM(b.quantity) AS usable_qty,
       s.reorder_level
FROM inventory_stockbatch b
JOIN inventory_supply   s ON s.id = b.supply_id
JOIN inventory_location l ON l.id = b.location_id
WHERE b.quantity > 0
  AND (b.expiry_date IS NULL OR b.expiry_date >= CURRENT_DATE)
GROUP BY l.code, s.sku, s.name, s.reorder_level
ORDER BY l.code, s.name;

-- 2. LOW-STOCK ALERT: supplies below their reorder level at each location
--    (includes supplies with zero stock at a location)
SELECT l.code AS location,
       s.name AS supply,
       COALESCE(SUM(b.quantity) FILTER (
           WHERE b.expiry_date IS NULL OR b.expiry_date >= CURRENT_DATE), 0) AS usable_qty,
       s.reorder_level
FROM inventory_location l
CROSS JOIN inventory_supply s
LEFT JOIN inventory_stockbatch b
       ON b.location_id = l.id AND b.supply_id = s.id AND b.quantity > 0
WHERE l.is_active AND s.is_active
GROUP BY l.code, s.name, s.reorder_level
HAVING COALESCE(SUM(b.quantity) FILTER (
           WHERE b.expiry_date IS NULL OR b.expiry_date >= CURRENT_DATE), 0) < s.reorder_level
ORDER BY l.code, s.name;

-- 3. EXPIRY ALERT: batches expired or expiring in the next 30 days
SELECT l.code AS location,
       s.name AS supply,
       b.batch_number,
       b.quantity,
       b.expiry_date,
       b.expiry_date - CURRENT_DATE AS days_left,
       CASE WHEN b.expiry_date < CURRENT_DATE THEN 'EXPIRED' ELSE 'EXPIRING SOON' END AS status
FROM inventory_stockbatch b
JOIN inventory_supply   s ON s.id = b.supply_id
JOIN inventory_location l ON l.id = b.location_id
WHERE b.quantity > 0
  AND b.expiry_date <= CURRENT_DATE + 30
ORDER BY b.expiry_date;

-- 4. READINESS CHECK for one emergency: required vs available at its response location
SELECT e.name AS emergency,
       s.name AS supply,
       r.quantity_required,
       COALESCE(SUM(b.quantity), 0) AS available_at_location,
       GREATEST(r.quantity_required - COALESCE(SUM(b.quantity), 0), 0) AS shortage,
       CASE WHEN COALESCE(SUM(b.quantity), 0) >= r.quantity_required THEN 'READY' ELSE 'SHORTAGE' END AS status
FROM emergencies_emergencyevent e
JOIN emergencies_eventrequirement r ON r.event_id = e.id
JOIN inventory_supply s             ON s.id = r.supply_id
LEFT JOIN inventory_stockbatch b
       ON b.supply_id = r.supply_id
      AND b.location_id = e.response_location_id
      AND b.quantity > 0
      AND (b.expiry_date IS NULL OR b.expiry_date >= CURRENT_DATE)
WHERE e.status = 'ACTIVE'
GROUP BY e.name, s.name, r.quantity_required, r.priority
ORDER BY r.priority, s.name;

-- 5. TRANSFER CANDIDATES: other locations with surplus above their reorder level
SELECT s.name AS supply,
       l.code AS source_location,
       SUM(b.quantity) AS usable_qty,
       s.reorder_level,
       SUM(b.quantity) - s.reorder_level AS spare_qty
FROM inventory_stockbatch b
JOIN inventory_supply   s ON s.id = b.supply_id
JOIN inventory_location l ON l.id = b.location_id
WHERE b.quantity > 0
  AND (b.expiry_date IS NULL OR b.expiry_date >= CURRENT_DATE)
  AND l.code <> 'CXB-RC'                    -- exclude the location that needs the stock
GROUP BY s.name, l.code, s.reorder_level
HAVING SUM(b.quantity) > s.reorder_level
ORDER BY s.name, spare_qty DESC;

-- 6. AUDIT TRAIL: latest 20 stock movements
SELECT t.created_at,
       t.transaction_type,
       s.name  AS supply,
       t.quantity,
       fl.code AS from_location,
       tl.code AS to_location,
       u.username AS performed_by,
       t.reason
FROM inventory_stocktransaction t
JOIN inventory_supply s        ON s.id = t.supply_id
LEFT JOIN inventory_location fl ON fl.id = t.from_location_id
LEFT JOIN inventory_location tl ON tl.id = t.to_location_id
LEFT JOIN accounts_user u           ON u.id = t.performed_by_id
ORDER BY t.created_at DESC
LIMIT 20;

-- ===========================================================================
-- People, roles and community
-- ===========================================================================

-- 7. Users per role (what the admin dashboard's "People by role" chart shows)
SELECT role, COUNT(*) AS users
FROM accounts_user
WHERE deleted_at IS NULL AND is_active
GROUP BY role
ORDER BY users DESC;

-- 8. Access requests waiting for review, oldest first, with the work details to check
SELECT r.id, u.username, r.role, r.organization, r.staff_id, l.name AS assigned_location,
       r.supervisor_name, r.supervisor_contact, r.created_at
FROM accounts_rolerequest r
JOIN accounts_user u ON u.id = r.user_id
LEFT JOIN inventory_location l ON l.id = r.assigned_location_id
WHERE r.status = 'PENDING'
ORDER BY r.created_at;

-- 9. Try to break the username rules (both statements should fail):
--    a) same name with different capitals -> unique index on lower(username)
-- INSERT INTO accounts_user (username, password, is_superuser, first_name, last_name, email, is_staff,
--                            is_active, date_joined, role) VALUES ('ADMIN', 'x', false, '', '', '', false, true, now(), 'COMMUNITY');
--    b) rename an existing user -> trigger accounts_user_username_permanent
-- UPDATE accounts_user SET username = 'someone_else' WHERE username = 'manager';

-- 10. Work history for one Inventory Manager (what their profile shows)
SELECT t.transaction_type, COUNT(*) AS movements, SUM(t.quantity) AS units
FROM inventory_stocktransaction t
JOIN accounts_user u ON u.id = t.performed_by_id
WHERE u.username = 'manager'
GROUP BY t.transaction_type
ORDER BY movements DESC;

-- 11. A comment thread with its depth, using a recursive query on the self-referencing parent_id
WITH RECURSIVE thread AS (
    SELECT c.id, c.parent_id, c.body, c.author_id, c.created_at, 0 AS depth,
           ARRAY[c.id] AS path
    FROM blog_comment c
    WHERE c.parent_id IS NULL
      AND c.post_id = (SELECT id FROM blog_post WHERE status = 'PUBLISHED' ORDER BY published_at DESC LIMIT 1)
    UNION ALL
    SELECT c.id, c.parent_id, c.body, c.author_id, c.created_at, t.depth + 1, t.path || c.id
    FROM blog_comment c
    JOIN thread t ON c.parent_id = t.id
)
SELECT repeat('    ', depth) || u.username AS who, depth, left(body, 60) AS comment
FROM thread
JOIN accounts_user u ON u.id = thread.author_id
ORDER BY path;

-- 12. Most-discussed published posts
SELECT p.title, COUNT(c.id) FILTER (WHERE NOT c.is_removed) AS comments, p.view_count
FROM blog_post p
LEFT JOIN blog_comment c ON c.post_id = p.id
WHERE p.status = 'PUBLISHED'
GROUP BY p.id
ORDER BY comments DESC, p.view_count DESC;

-- 13. Open procurement against each active emergency
SELECT e.name AS emergency, s.name AS supply, pr.quantity, pr.status, pr.supplier, pr.expected_date
FROM procurement_procurementrequest pr
JOIN emergencies_emergencyevent e ON e.id = pr.emergency_event_id
JOIN inventory_supply s ON s.id = pr.supply_id
WHERE pr.status IN ('OPEN', 'ORDERED')
ORDER BY e.name, pr.priority;

-- 14. Failed sign-ins in the last 7 days (security check)
SELECT detail, ip_address, COUNT(*) AS attempts, MAX(created_at) AS last_try
FROM accounts_activitylog
WHERE action = 'SIGN_IN_FAILED' AND created_at > now() - interval '7 days'
GROUP BY detail, ip_address
ORDER BY attempts DESC;
