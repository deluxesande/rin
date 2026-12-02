"""personal units: finalize (part C of 3)

Run only after services/units/personalize.py's migrate() has completed (part B) — every
course_units row must have owner_id set before this runs, or the NOT NULL constraint below fails
loudly rather than silently leaving an orphaned unit.

Revision ID: 8d3b7f0a1c44
Revises: 4f1a6c2e9d31
Create Date: 2026-12-02 05:00:01.000000

"""

from alembic import op
import sqlalchemy as sa

revision = "8d3b7f0a1c44"
down_revision = "4f1a6c2e9d31"
branch_labels = None
depends_on = None

FK_TABLES = ("transcripts", "topics", "papers", "questions")
ONDELETE = {"transcripts": None, "topics": "CASCADE", "papers": "CASCADE", "questions": "CASCADE"}


def upgrade() -> None:
    # 1. Drop every FK constraint first (old text unit_id *and* the transitional new_unit_id): both
    #    course_units_pkey and course_units_new_id_key must be free of dependents before either can drop.
    for table in FK_TABLES:
        op.drop_constraint(f"{table}_unit_id_fkey", table, type_="foreignkey")
        op.drop_column(table, "unit_id")
        op.drop_constraint(f"{table}_new_unit_id_fkey", table, type_="foreignkey")

    # 2. course_units: drop the old text primary key, promote the surrogate UUID key, require ownership.
    op.drop_constraint("course_units_pkey", "course_units", type_="primary")
    op.drop_column("course_units", "id")
    op.alter_column("course_units", "new_id", new_column_name="id")
    op.drop_constraint("course_units_new_id_key", "course_units", type_="unique")
    op.create_primary_key("course_units_pkey", "course_units", ["id"])
    op.alter_column("course_units", "owner_id", nullable=False)
    op.create_foreign_key("course_units_owner_id_fkey", "course_units", "students", ["owner_id"], ["id"],
                           ondelete="CASCADE")
    op.create_index("course_units_owner_code", "course_units", ["owner_id", "code_normalized"], unique=True)

    # 3. Promote the transitional UUID column (already correctly populated by part B) in unit_id's place.
    for table in FK_TABLES:
        op.alter_column(table, "new_unit_id", new_column_name="unit_id", nullable=False)
        op.create_foreign_key(f"{table}_unit_id_fkey", table, "course_units", ["unit_id"], ["id"],
                               ondelete=ONDELETE[table])

    # 4. Dropping the old topics.unit_id column (step 1) silently dropped topics_unit_name with it
    #    (it lived on that column). Recreate it on the new one — the paper job's ON CONFLICT depends on it.
    op.create_index("topics_unit_name", "topics", ["unit_id", sa.text("lower(name)")], unique=True)


def downgrade() -> None:
    # Best-effort only: a unit's code is no longer globally unique once personalized, so if two
    # students now share a code, this reconstructed text id collides. Not expected to run for real.

    # Reverse of step 4. IF EXISTS: idempotent against the chain continuing further down
    # to caac0d197826, which originally owned this index name and also tries to drop it.
    op.execute(sa.text("DROP INDEX IF EXISTS topics_unit_name"))

    # Reverse of step 3: move unit_id back to new_unit_id, pointing at course_units.new_id for now.
    for table in FK_TABLES:
        op.drop_constraint(f"{table}_unit_id_fkey", table, type_="foreignkey")
        op.alter_column(table, "unit_id", new_column_name="new_unit_id", nullable=True)

    # Reverse of step 2: course_units back to a text primary key, owner optional again.
    op.drop_index("course_units_owner_code", table_name="course_units")
    op.drop_constraint("course_units_owner_id_fkey", "course_units", type_="foreignkey")
    op.alter_column("course_units", "owner_id", nullable=True)
    op.drop_constraint("course_units_pkey", "course_units", type_="primary")
    op.alter_column("course_units", "id", new_column_name="new_id")
    op.create_unique_constraint("course_units_new_id_key", "course_units", ["new_id"])
    op.add_column("course_units", sa.Column("id", sa.Text(), nullable=True))
    op.execute("UPDATE course_units SET id = code")
    op.alter_column("course_units", "id", nullable=False)
    op.create_primary_key("course_units_pkey", "course_units", ["id"])

    for table in FK_TABLES:
        op.create_foreign_key(f"{table}_new_unit_id_fkey", table, "course_units", ["new_unit_id"], ["new_id"],
                               ondelete="CASCADE" if table != "transcripts" else None)

    # Reverse of step 1: re-add the old text unit_id column, backfilled from the restored text id.
    for table in FK_TABLES:
        op.add_column(table, sa.Column("unit_id", sa.Text(), nullable=True))
        op.execute(f"UPDATE {table} t SET unit_id = cu.id FROM course_units cu WHERE cu.new_id = t.new_unit_id")
        op.create_foreign_key(f"{table}_unit_id_fkey", table, "course_units", ["unit_id"], ["id"],
                               ondelete=ONDELETE[table])
