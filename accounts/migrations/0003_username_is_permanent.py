"""
Database-level rule: a username can never be changed once the account exists.

The forms already hide the field, but a trigger guarantees it for every path into
the database (Django Admin, the shell, raw SQL).
"""
from django.db import migrations

CREATE = """
CREATE OR REPLACE FUNCTION erims_username_is_permanent() RETURNS trigger AS $$
BEGIN
    IF NEW.username IS DISTINCT FROM OLD.username THEN
        RAISE EXCEPTION 'Usernames are permanent (tried to change "%" to "%")', OLD.username, NEW.username
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER accounts_user_username_permanent
    BEFORE UPDATE OF username ON accounts_user
    FOR EACH ROW EXECUTE FUNCTION erims_username_is_permanent();
"""

DROP = """
DROP TRIGGER IF EXISTS accounts_user_username_permanent ON accounts_user;
DROP FUNCTION IF EXISTS erims_username_is_permanent();
"""


class Migration(migrations.Migration):
    dependencies = [("accounts", "0002_initial")]

    operations = [migrations.RunSQL(CREATE, DROP)]
