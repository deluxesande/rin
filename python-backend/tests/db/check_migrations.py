from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from services.db.engine import db_url
from services.db.models import Base
from tests.testdb import test_db

with test_db():
    engine = create_engine(db_url())

    # 1. The models and the migrations describe the same schema: if someone changes a model
    #    without writing a migration, this fails
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == [], diff

    # 2. Migrations can be undone and redone
    config = Config("alembic.ini")
    command.downgrade(config, "base")
    assert inspect(engine).get_table_names() == ["alembic_version"]
    command.upgrade(config, "head")
    assert {"jobs", "chunks"} <= set(inspect(engine).get_table_names())
    engine.dispose()
print("ok")
