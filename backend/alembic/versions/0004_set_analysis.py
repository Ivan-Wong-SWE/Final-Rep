"""User-owned per-set movement analysis results.

Revision ID: 0004_set_analysis
Revises: 0003_workout_sessions
"""

from alembic import op

revision = "0004_set_analysis"
down_revision = "0003_workout_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    from app.models.analysis import SetAnalysis

    bind = op.get_bind()
    op.execute(
        "DO $$ BEGIN "
        "IF NOT EXISTS ("
        "SELECT 1 FROM pg_constraint "
        "WHERE conname = 'workout_sets_id_owner_unique' "
        "AND conrelid = 'workout_sets'::regclass"
        ") THEN "
        "ALTER TABLE workout_sets "
        "ADD CONSTRAINT workout_sets_id_owner_unique UNIQUE (id, owner_id); "
        "END IF; "
        "END $$"
    )
    SetAnalysis.__table__.create(bind=bind)

    op.execute("ALTER TABLE set_analyses ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE set_analyses FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY set_analyses_read ON set_analyses FOR SELECT USING "
        "(owner_id = NULLIF(current_setting('app.user_id', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY set_analyses_insert ON set_analyses FOR INSERT WITH CHECK "
        "(owner_id = NULLIF(current_setting('app.user_id', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY set_analyses_update ON set_analyses FOR UPDATE "
        "USING (owner_id = NULLIF(current_setting('app.user_id', true), '')::uuid) "
        "WITH CHECK (owner_id = NULLIF(current_setting('app.user_id', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY set_analyses_delete ON set_analyses FOR DELETE USING "
        "(owner_id = NULLIF(current_setting('app.user_id', true), '')::uuid)"
    )
    op.execute(
        "DO $$ BEGIN "
        "GRANT SELECT, INSERT, UPDATE, DELETE ON set_analyses TO authenticated; "
        "EXCEPTION WHEN OTHERS THEN "
        "RAISE NOTICE 'skipping grants: %', SQLERRM; "
        "END $$"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE set_analyses NO FORCE ROW LEVEL SECURITY")
    op.drop_table("set_analyses")
    op.execute("DROP TYPE IF EXISTS analysis_status")
    op.execute(
        "ALTER TABLE workout_sets "
        "DROP CONSTRAINT IF EXISTS workout_sets_id_owner_unique"
    )
