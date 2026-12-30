"""User-owned workout sessions and set logging.

Revision ID: 0003_workout_sessions
Revises: 0002_exercise_catalog
"""

from alembic import op

revision = "0003_workout_sessions"
down_revision = "0002_exercise_catalog"
branch_labels = None
depends_on = None


def upgrade() -> None:
    from app.models.workout import WorkoutSession, WorkoutSet

    bind = op.get_bind()
    WorkoutSession.__table__.create(bind=bind)
    WorkoutSet.__table__.create(bind=bind)

    op.execute("ALTER TABLE workout_sessions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE workout_sessions FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY workout_sessions_read ON workout_sessions FOR SELECT USING "
        "(owner_id = NULLIF(current_setting('app.user_id', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY workout_sessions_insert ON workout_sessions FOR INSERT "
        "WITH CHECK (owner_id = "
        "NULLIF(current_setting('app.user_id', true), '')::uuid)"
    )
    op.execute("ALTER TABLE workout_sets ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE workout_sets FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY workout_sets_read ON workout_sets FOR SELECT USING "
        "(owner_id = NULLIF(current_setting('app.user_id', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY workout_sets_insert ON workout_sets FOR INSERT WITH CHECK "
        "(owner_id = NULLIF(current_setting('app.user_id', true), '')::uuid)"
    )

    op.execute(
        "CREATE POLICY workout_sessions_update ON workout_sessions FOR UPDATE "
        "USING (owner_id = NULLIF(current_setting('app.user_id', true), '')::uuid) "
        "WITH CHECK (owner_id = NULLIF(current_setting('app.user_id', true), '')::uuid)"
    )
    op.execute(
        "DO $$ BEGIN "
        "GRANT SELECT, INSERT, UPDATE ON workout_sessions TO authenticated; "
        "GRANT SELECT, INSERT ON workout_sets TO authenticated; "
        "EXCEPTION WHEN OTHERS THEN "
        "RAISE NOTICE 'skipping grants: %', SQLERRM; "
        "END $$"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE workout_sets NO FORCE ROW LEVEL SECURITY")
    op.drop_table("workout_sets")
    op.execute("ALTER TABLE workout_sessions NO FORCE ROW LEVEL SECURITY")
    op.drop_table("workout_sessions")
