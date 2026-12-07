"""Set one OpsPilot role password over the admin socket without printing it."""

import sys

import psycopg
from psycopg import sql

port, role = sys.argv[1:]
assert role in {"opspilot_admin", "opspilot_analyst", "opspilot_east_analyst"}
password = sys.stdin.read().strip()
assert password
with psycopg.connect(host="/var/run/postgresql", port=int(port), user="postgres", dbname="postgres") as conn:
    verifier = conn.pgconn.encrypt_password(password.encode(), role.encode(), b"scram-sha-256").decode("ascii")
    conn.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(role), sql.Literal(verifier)))
