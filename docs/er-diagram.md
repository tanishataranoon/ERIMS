# ERIMS: Entity Relationship Diagram

GitHub renders these diagrams automatically. To export one as an image for your
report, paste a code block into https://mermaid.live and download PNG/SVG.

The schema has two halves that meet at `USER`:

* **Operations**: stock, emergencies and procurement (the inventory core).
* **People and community**: accounts, verification, profiles, the blog and notifications.

## 1. Operations

```mermaid
erDiagram
    LOCATION ||--o{ STOCK_BATCH : "stores"
    CATEGORY ||--o{ SUPPLY : "groups"
    SUPPLY ||--o{ STOCK_BATCH : "stocked as"
    SUPPLY ||--o{ STOCK_TRANSACTION : "moved in"
    STOCK_BATCH ||--o{ STOCK_TRANSACTION : "affected by"
    LOCATION ||--o{ STOCK_TRANSACTION : "from / to"
    LOCATION ||--o{ EMERGENCY_EVENT : "response hub for"
    EMERGENCY_EVENT ||--o{ EVENT_REQUIREMENT : "needs"
    SUPPLY ||--o{ EVENT_REQUIREMENT : "required as"
    EMERGENCY_EVENT ||--o{ STOCK_TRANSACTION : "linked to"
    EMERGENCY_EVENT ||--o{ PROCUREMENT_REQUEST : "shortfall for"
    SUPPLY ||--o{ PROCUREMENT_REQUEST : "to buy"
    LOCATION ||--o{ PROCUREMENT_REQUEST : "deliver to"
    USER ||--o{ STOCK_TRANSACTION : "performs"
    USER ||--o{ EMERGENCY_EVENT : "creates"
    USER ||--o{ PROCUREMENT_REQUEST : "raises / handles / receives"

    LOCATION {
        bigint id PK
        varchar code UK
        varchar name UK
        varchar location_type "WAREHOUSE | DEPOT | RELIEF_CENTER"
        varchar district
        numeric latitude "CHECK -90..90"
        numeric longitude "CHECK -180..180"
        boolean is_active
    }
    CATEGORY {
        bigint id PK
        varchar name UK
    }
    SUPPLY {
        bigint id PK
        varchar sku UK
        varchar name
        bigint category_id FK
        varchar unit "PIECE | KG | LITRE | PACK | BOX"
        int reorder_level
        boolean tracks_expiry
    }
    STOCK_BATCH {
        bigint id PK
        bigint supply_id FK
        bigint location_id FK
        varchar batch_number
        int quantity "CHECK >= 0"
        date expiry_date "nullable"
        date received_date
    }
    STOCK_TRANSACTION {
        bigint id PK
        varchar transaction_type "RECEIVED | DISPATCHED | TRANSFERRED | ADJUSTED | DAMAGED | EXPIRED"
        bigint supply_id FK
        bigint batch_id FK
        int quantity "CHECK > 0"
        bigint from_location_id FK "nullable"
        bigint to_location_id FK "nullable, CHECK one of from/to set"
        bigint emergency_event_id FK "nullable"
        bigint performed_by_id FK
        varchar reference
        timestamptz created_at
    }
    EMERGENCY_EVENT {
        bigint id PK
        varchar name
        varchar event_type
        varchar severity
        varchar status "PLANNED | ACTIVE | CLOSED"
        bigint response_location_id FK
        numeric latitude "where it is happening"
        numeric longitude
        date start_date
        date end_date "CHECK >= start_date"
        bigint created_by_id FK
    }
    EVENT_REQUIREMENT {
        bigint id PK
        bigint event_id FK
        bigint supply_id FK "UNIQUE (event, supply)"
        int quantity_required
        smallint priority
    }
    PROCUREMENT_REQUEST {
        bigint id PK
        bigint supply_id FK
        int quantity "CHECK > 0"
        bigint deliver_to_id FK
        bigint emergency_event_id FK "nullable"
        varchar status "OPEN | ORDERED | RECEIVED | CANCELLED"
        varchar supplier
        bigint created_by_id FK
        bigint handled_by_id FK
        bigint received_by_id FK
    }
    USER {
        bigint id PK
        varchar username "UNIQUE lower(username), never changes"
    }
```

## 2. People and community

```mermaid
erDiagram
    USER ||--|| PROFILE : "has"
    USER ||--o{ ROLE_REQUEST : "asks for a role"
    USER ||--o{ ROLE_REQUEST : "reviews"
    INVITE_CODE |o--o| USER : "used by"
    USER ||--o{ INVITE_CODE : "creates"
    ROLE_REQUEST }o--o| INVITE_CODE : "approved with"
    ROLE_REQUEST }o--o| STORED_FILE : "supporting letter"
    PROFILE }o--o| STORED_FILE : "picture"
    PROFILE }o--o| LOCATION : "assigned to"
    USER ||--o{ ACTIVITY_LOG : "acts"
    USER ||--o{ POST : "writes"
    CATEGORY_BLOG ||--o{ POST : "groups"
    POST }o--o| STORED_FILE : "cover"
    POST ||--o{ COMMENT : "has"
    COMMENT ||--o{ COMMENT : "reply to (parent)"
    USER ||--o{ COMMENT : "writes"
    USER ||--o{ BOOKMARK : "saves"
    POST ||--o{ BOOKMARK : "saved as"
    USER ||--o{ NOTIFICATION : "receives"
    USER }o--o{ AUTH_GROUP : "mirrors role"

    USER {
        bigint id PK
        varchar username "UNIQUE lower(username); trigger blocks UPDATE"
        varchar email "UNIQUE lower(email) when not empty"
        varchar role "ADMIN | MANAGER | COORDINATOR | LOGISTICS | PROCUREMENT | ANALYST | COMMUNITY"
        timestamptz date_joined
        timestamptz deleted_at "set when anonymised"
        boolean is_active
    }
    PROFILE {
        bigint id PK
        bigint user_id FK "UNIQUE (one-to-one)"
        varchar display_name
        text bio
        varchar phone "owner and admins only"
        varchar organization
        varchar designation
        varchar staff_id
        bigint assigned_location_id FK
        uuid avatar_id FK
    }
    ROLE_REQUEST {
        bigint id PK
        bigint user_id FK "UNIQUE where status = PENDING"
        varchar role
        varchar organization
        varchar staff_id
        bigint assigned_location_id FK
        varchar supervisor_name
        varchar supervisor_contact
        varchar authority_reference
        uuid document_id FK
        bigint invite_code_id FK
        varchar status "PENDING | APPROVED | REJECTED | WITHDRAWN"
        bigint reviewed_by_id FK
        varchar review_note
    }
    INVITE_CODE {
        bigint id PK
        varchar code UK
        varchar role
        timestamptz expires_at
        bigint used_by_id FK "UNIQUE (single use)"
        boolean is_revoked
    }
    STORED_FILE {
        uuid id PK
        varchar kind "AVATAR | COVER | DOCUMENT"
        bytea data "image or PDF bytes"
        varchar content_type
        int size "CHECK > 0"
        boolean is_public
    }
    ACTIVITY_LOG {
        bigint id PK
        bigint user_id FK
        varchar action "SIGN_IN | SIGN_IN_FAILED | ROLE_APPROVED | EXPORT | ..."
        varchar detail
        bigint target_user_id FK
        inet ip_address
        timestamptz created_at
    }
    POST {
        bigint id PK
        varchar title
        varchar slug UK
        bigint author_id FK
        varchar status "DRAFT | PENDING | PUBLISHED | REJECTED"
        timestamptz published_at "CHECK set when PUBLISHED"
    }
    COMMENT {
        bigint id PK
        bigint post_id FK
        bigint author_id FK
        bigint parent_id FK "self-reference, nullable"
        text body
        boolean is_removed
    }
    BOOKMARK {
        bigint id PK
        bigint user_id FK "UNIQUE (user, post)"
        bigint post_id FK
    }
    NOTIFICATION {
        bigint id PK
        bigint recipient_id FK
        bigint actor_id FK
        varchar verb
        varchar message
        boolean is_read
    }
```

## Design notes (useful for your report / viva)

1. **Stock is stored per batch**, not as one number per supply. A batch is a
   quantity of one supply at one location with one expiry date. This makes
   expiry alerts and First-Expiry-First-Out (FEFO) dispatch possible.
2. **Quantities are never edited directly.** All changes go through
   `inventory/services.py`, which writes a `STOCK_TRANSACTION` row every time.
   That table is the audit trail: who moved what, from where, to where, when and why.
3. **Database constraints protect the data even if code has a bug:**
   quantities can't be negative, a transaction has at least one location,
   a supply appears once per emergency, coordinates stay in range, an event
   can't end before it starts, a published post always has a publish date,
   and a person can only have one pending role request.
4. **Usernames are permanent and unique regardless of case.** A functional unique
   index on `lower(username)` blocks "Tanisha" and "tanisha" from coexisting, and a
   PL/pgSQL trigger (`accounts/migrations/0003_username_is_permanent.py`) rejects any
   `UPDATE` that changes a username, whichever way it reaches the database.
5. **Partial unique indexes:** one *pending* role request per user, one *open or ordered*
   procurement request per (emergency, supply). Old, closed rows don't count.
6. **Concurrency:** stock operations lock the batch rows they change
   (`SELECT … FOR UPDATE`) inside a database transaction, so two users can't
   dispatch the same stock at the same time. Invite codes are locked the same way
   so one code can't be used twice.
7. **Deleting an account anonymises it** instead of deleting the row. Stock
   transactions, comments and posts still point at the same user id, so the audit
   trail stays complete, and the username stays reserved.
8. **Files live in PostgreSQL** (`bytea` in `STORED_FILE`), resized before saving.
   They survive redeploys on hosts with a temporary disk, and private documents are
   served only to their owner and admins.
9. **`PROTECT` foreign keys:** a supply or location with stock or history
   can't be deleted. Deactivate it with `is_active` instead.
10. **Role-specific history is a query, not a copy.** A profile's "work history"
    is computed from the tables each role writes to (transactions, events,
    procurement, activity log), so it can never disagree with the real data.
