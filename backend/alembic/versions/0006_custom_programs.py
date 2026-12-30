"""Feature 8: deadlift analysis constraint and user-owned custom templates.

Revision ID: 0006_custom_programs
Revises: 0005_video_workflows
"""

from alembic import op

revision = "0006_custom_programs"
down_revision = "0005_video_workflows"
branch_labels = None
depends_on = None

_APP_USER_EXPR = "NULLIF(current_setting('app.user_id', true), '')::uuid"
_OWNED_TEMPLATE_EXISTS = (
    "EXISTS ("
    "SELECT 1 FROM workout_templates wt "
    "WHERE wt.id = workout_template_exercises.template_id "
    f"AND wt.owner_id = {_APP_USER_EXPR}"
    ")"
)
_VISIBLE_TEMPLATE_EXISTS = (
    "EXISTS ("
    "SELECT 1 FROM workout_templates wt "
    "WHERE wt.id = workout_template_exercises.template_id "
    f"AND (wt.owner_id IS NULL OR wt.owner_id = {_APP_USER_EXPR})"
    ")"
)


def _add_check_if_missing(table: str, name: str, condition: str) -> None:
    op.execute(
        "DO $$ BEGIN "
        f"IF NOT EXISTS (SELECT 1 FROM pg_constraint "
        f"WHERE conname = '{name}' AND conrelid = '{table}'::regclass) THEN "
        f"ALTER TABLE {table} ADD CONSTRAINT {name} CHECK ({condition}); "
        "END IF; "
        "END $$"
    )


def upgrade() -> None:
    # 1. Expand supported set_analyses exercise slugs to include deadlift.
    #    Drop/recreate idempotently because earlier migrations call Table.create()
    #    against the live SQLAlchemy models on fresh databases.
    op.execute(
        "ALTER TABLE set_analyses "
        "DROP CONSTRAINT IF EXISTS set_analyses_exercise_slug_supported"
    )
    op.create_check_constraint(
        "set_analyses_exercise_slug_supported",
        "set_analyses",
        "exercise_slug IN "
        "('muscle-up', 'pull-up-chin-up', 'dip', 'squat', 'bench-press', 'deadlift')",
    )

    # 2. Extend workout_templates for private user-owned custom programs.
    op.execute("ALTER TABLE workout_templates ADD COLUMN IF NOT EXISTS owner_id UUID")
    op.execute(
        "ALTER TABLE workout_templates "
        "ADD COLUMN IF NOT EXISTS source_template_id UUID "
        "REFERENCES workout_templates(id) ON DELETE SET NULL"
    )
    op.execute(
        "ALTER TABLE workout_templates "
        "ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT now()"
    )
    op.execute(
        "ALTER TABLE workout_templates "
        "ADD COLUMN IF NOT EXISTS archived_at TIMESTAMPTZ"
    )
    op.execute(
        "DO $$ BEGIN "
        "IF NOT EXISTS (SELECT 1 FROM pg_constraint "
        "WHERE conname = 'workout_templates_id_owner_unique' "
        "AND conrelid = 'workout_templates'::regclass) THEN "
        "ALTER TABLE workout_templates "
        "ADD CONSTRAINT workout_templates_id_owner_unique UNIQUE (id, owner_id); "
        "END IF; "
        "END $$"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS workout_templates_owner_id "
        "ON workout_templates (owner_id)"
    )

    # 3. Integrity constraints for user-authored template entries.
    _add_check_if_missing(
        "workout_template_exercises", "wte_position_positive", "position > 0"
    )
    _add_check_if_missing(
        "workout_template_exercises",
        "wte_default_sets_positive",
        "default_sets IS NULL OR default_sets > 0",
    )
    _add_check_if_missing(
        "workout_template_exercises",
        "wte_default_target_reps_positive",
        "default_target_reps IS NULL OR default_target_reps > 0",
    )
    _add_check_if_missing(
        "workout_template_exercises",
        "wte_default_rest_nonnegative",
        "default_rest_seconds IS NULL OR default_rest_seconds >= 0",
    )

    # 4. Replace read-only RLS policies with owner-scoped policies (system rows
    #    remain readable by everyone and immutable via the API).
    op.execute("DROP POLICY workout_templates_read ON workout_templates")
    op.execute(
        "CREATE POLICY workout_templates_read ON workout_templates FOR SELECT USING "
        f"(owner_id IS NULL OR owner_id = {_APP_USER_EXPR})"
    )
    op.execute(
        "CREATE POLICY workout_templates_insert ON workout_templates FOR INSERT "
        f"WITH CHECK (owner_id = {_APP_USER_EXPR})"
    )
    op.execute(
        "CREATE POLICY workout_templates_update ON workout_templates FOR UPDATE "
        f"USING (owner_id = {_APP_USER_EXPR}) "
        f"WITH CHECK (owner_id = {_APP_USER_EXPR})"
    )
    op.execute(
        "CREATE POLICY workout_templates_delete ON workout_templates FOR DELETE "
        f"USING (owner_id = {_APP_USER_EXPR})"
    )

    op.execute(
        "DROP POLICY workout_template_exercises_read ON workout_template_exercises"
    )
    op.execute(
        "CREATE POLICY workout_template_exercises_read "
        f"ON workout_template_exercises FOR SELECT USING ({_VISIBLE_TEMPLATE_EXISTS})"
    )
    op.execute(
        "CREATE POLICY workout_template_exercises_insert "
        "ON workout_template_exercises FOR INSERT "
        f"WITH CHECK ({_OWNED_TEMPLATE_EXISTS})"
    )
    op.execute(
        "CREATE POLICY workout_template_exercises_update "
        "ON workout_template_exercises FOR UPDATE "
        f"USING ({_OWNED_TEMPLATE_EXISTS}) "
        f"WITH CHECK ({_OWNED_TEMPLATE_EXISTS})"
    )
    op.execute(
        "CREATE POLICY workout_template_exercises_delete "
        f"ON workout_template_exercises FOR DELETE USING ({_OWNED_TEMPLATE_EXISTS})"
    )

    op.execute(
        "DO $$ BEGIN "
        "GRANT SELECT, INSERT, UPDATE, DELETE ON "
        "workout_templates, workout_template_exercises TO authenticated; "
        "EXCEPTION WHEN OTHERS THEN "
        "RAISE NOTICE 'skipping grants: %', SQLERRM; "
        "END $$"
    )


def downgrade() -> None:
    op.execute(
        "DROP POLICY IF EXISTS workout_template_exercises_delete "
        "ON workout_template_exercises"
    )
    op.execute(
        "DROP POLICY IF EXISTS workout_template_exercises_update "
        "ON workout_template_exercises"
    )
    op.execute(
        "DROP POLICY IF EXISTS workout_template_exercises_insert "
        "ON workout_template_exercises"
    )
    op.execute(
        "DROP POLICY IF EXISTS workout_template_exercises_read "
        "ON workout_template_exercises"
    )
    op.execute(
        "CREATE POLICY workout_template_exercises_read "
        "ON workout_template_exercises FOR SELECT USING (true)"
    )

    op.execute("DROP POLICY IF EXISTS workout_templates_delete ON workout_templates")
    op.execute("DROP POLICY IF EXISTS workout_templates_update ON workout_templates")
    op.execute("DROP POLICY IF EXISTS workout_templates_insert ON workout_templates")
    op.execute("DROP POLICY IF EXISTS workout_templates_read ON workout_templates")
    op.execute(
        "CREATE POLICY workout_templates_read ON workout_templates FOR SELECT USING "
        "(true)"
    )

    op.execute("DELETE FROM workout_templates WHERE owner_id IS NOT NULL")

    op.execute(
        "ALTER TABLE workout_template_exercises "
        "DROP CONSTRAINT IF EXISTS wte_default_rest_nonnegative"
    )
    op.execute(
        "ALTER TABLE workout_template_exercises "
        "DROP CONSTRAINT IF EXISTS wte_default_target_reps_positive"
    )
    op.execute(
        "ALTER TABLE workout_template_exercises "
        "DROP CONSTRAINT IF EXISTS wte_default_sets_positive"
    )
    op.execute(
        "ALTER TABLE workout_template_exercises "
        "DROP CONSTRAINT IF EXISTS wte_position_positive"
    )

    op.execute("DROP INDEX IF EXISTS workout_templates_owner_id")
    op.execute(
        "ALTER TABLE workout_templates "
        "DROP CONSTRAINT IF EXISTS workout_templates_id_owner_unique"
    )
    op.execute("ALTER TABLE workout_templates DROP COLUMN IF EXISTS archived_at")
    op.execute("ALTER TABLE workout_templates DROP COLUMN IF EXISTS updated_at")
    op.execute("ALTER TABLE workout_templates DROP COLUMN IF EXISTS source_template_id")
    op.execute("ALTER TABLE workout_templates DROP COLUMN IF EXISTS owner_id")

    op.execute("DELETE FROM set_analyses WHERE exercise_slug = 'deadlift'")
    op.execute(
        "ALTER TABLE set_analyses "
        "DROP CONSTRAINT IF EXISTS set_analyses_exercise_slug_supported"
    )
    op.create_check_constraint(
        "set_analyses_exercise_slug_supported",
        "set_analyses",
        "exercise_slug IN "
        "('muscle-up', 'pull-up-chin-up', 'dip', 'squat', 'bench-press')",
    )
