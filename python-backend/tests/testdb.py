import os
from contextlib import contextmanager
from uuid import uuid4

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy.engine import make_url


@contextmanager
def test_db():
    # Throwaway database so tests never touch real data; DATABASE_URL points at it inside the block
    admin_url = os.environ["DATABASE_URL"]
    name = f"rin_test_{uuid4().hex[:8]}"
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    os.environ["DATABASE_URL"] = make_url(admin_url).set(database=name).render_as_string(hide_password=False)
    try:
        command.upgrade(Config("alembic.ini"), "head")  # the real migrations build the test schema
        yield
    finally:
        os.environ["DATABASE_URL"] = admin_url
        with psycopg.connect(admin_url, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
