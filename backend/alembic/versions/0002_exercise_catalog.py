"""Exercise catalog, custom exercises, and read-only premade templates.

Revision ID: 0002_exercise_catalog
Revises: 0001_initial
"""

from uuid import UUID

from alembic import op

revision = "0002_exercise_catalog"
down_revision = "0001_initial"
branch_labels = None
depends_on = None

MUSCLE_UP_ID = UUID("5f000001-0000-4000-8000-000000000001")
PULL_UP_ID = UUID("5f000002-0000-4000-8000-000000000002")
DIP_ID = UUID("5f000003-0000-4000-8000-000000000003")
SQUAT_ID = UUID("5f000004-0000-4000-8000-000000000004")
BENCH_PRESS_ID = UUID("5f000005-0000-4000-8000-000000000005")
DEADLIFT_ID = UUID("5f000006-0000-4000-8000-000000000006")

MPDS_ID = UUID("6f000001-0000-4000-8000-000000000001")


def upgrade() -> None:
    # Import the model modules so their tables register on the shared Base metadata.
    from app.models.exercise import Exercise
    from app.models.template import WorkoutTemplate, WorkoutTemplateExercise

    bind = op.get_bind()
    Exercise.__table__.create(bind=bind)
    WorkoutTemplate.__table__.create(bind=bind)
    WorkoutTemplateExercise.__table__.create(bind=bind)

    # Seed before enabling RLS so the migration role can insert system rows.
    op.bulk_insert(
        Exercise.__table__,
        [
            {
                "id": MUSCLE_UP_ID,
                "name": "Muscle Up",
                "slug": "muscle-up",
                "load_model": "calisthenics",
                "owner_id": None,
            },
            {
                "id": PULL_UP_ID,
                "name": "Pull-Up (Chin-Up)",
                "slug": "pull-up-chin-up",
                "load_model": "calisthenics",
                "owner_id": None,
            },
            {
                "id": DIP_ID,
                "name": "Dip",
                "slug": "dip",
                "load_model": "calisthenics",
                "owner_id": None,
            },
            {
                "id": SQUAT_ID,
                "name": "Squat",
                "slug": "squat",
                "load_model": "calisthenics",
                "owner_id": None,
            },
            {
                "id": BENCH_PRESS_ID,
                "name": "Bench Press",
                "slug": "bench-press",
                "load_model": "weights",
                "owner_id": None,
            },
            {
                "id": DEADLIFT_ID,
                "name": "Deadlift",
                "slug": "deadlift",
                "load_model": "weights",
                "owner_id": None,
            },
        ],
    )
    op.bulk_insert(
        WorkoutTemplate.__table__,
        [
            {
                "id": MPDS_ID,
                "name": "MPDS",
                "description": (
                    "Muscle up, dip, pull-up, and squat: 3 sets of 1 at "
                    "ascending RPE 8, 9, and 10."
                ),
            },
        ],
    )
    op.bulk_insert(
        WorkoutTemplateExercise.__table__,
        [
            {
                "template_id": MPDS_ID,
                "exercise_id": MUSCLE_UP_ID,
                "position": 1,
                "default_sets": 3,
                "default_target_reps": 1,
                "default_target_rpes": [8, 9, 10],
                "default_rest_seconds": None,
            },
            {
                "template_id": MPDS_ID,
                "exercise_id": DIP_ID,
                "position": 2,
                "default_sets": 3,
                "default_target_reps": 1,
                "default_target_rpes": [8, 9, 10],
                "default_rest_seconds": None,
            },
            {
                "template_id": MPDS_ID,
                "exercise_id": PULL_UP_ID,
                "position": 3,
                "default_sets": 3,
                "default_target_reps": 1,
                "default_target_rpes": [8, 9, 10],
                "default_rest_seconds": None,
            },
            {
                "template_id": MPDS_ID,
                "exercise_id": SQUAT_ID,
                "position": 4,
                "default_sets": 3,
                "default_target_reps": 1,
                "default_target_rpes": [8, 9, 10],
                "default_rest_seconds": None,
            },
        ],
    )

    # Row-level security: system rows are readable by everyone, custom rows only
    # by their owner (identity comes from the transaction-local app.user_id GUC).
    op.execute("ALTER TABLE exercises ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE exercises FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY exercises_read ON exercises FOR SELECT USING "
        "(owner_id IS NULL OR owner_id = "
        "NULLIF(current_setting('app.user_id', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY exercises_insert ON exercises FOR INSERT "
        "WITH CHECK (owner_id = "
        "NULLIF(current_setting('app.user_id', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY exercises_update ON exercises FOR UPDATE "
        "USING (owner_id = "
        "NULLIF(current_setting('app.user_id', true), '')::uuid) "
        "WITH CHECK (owner_id = "
        "NULLIF(current_setting('app.user_id', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY exercises_delete ON exercises FOR DELETE "
        "USING (owner_id = "
        "NULLIF(current_setting('app.user_id', true), '')::uuid)"
    )

    # Templates are read-only for every authenticated user; no write policies exist.
    op.execute("ALTER TABLE workout_templates ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE workout_templates FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY workout_templates_read ON workout_templates FOR SELECT USING "
        "(true)"
    )
    op.execute("ALTER TABLE workout_template_exercises ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE workout_template_exercises FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY workout_template_exercises_read "
        "ON workout_template_exercises FOR SELECT USING (true)"
    )

    # Grant API roles access; skip quietly when the role does not exist (e.g. CI).
    op.execute(
        "DO $$ BEGIN "
        "GRANT SELECT, INSERT, UPDATE, DELETE ON exercises TO authenticated; "
        "GRANT SELECT ON workout_templates, workout_template_exercises "
        "TO authenticated; "
        "EXCEPTION WHEN OTHERS THEN "
        "RAISE NOTICE 'skipping grants: %', SQLERRM; "
        "END $$"
    )


def downgrade() -> None:
    # Policies and grants drop with their tables.
    op.execute("ALTER TABLE workout_template_exercises NO FORCE ROW LEVEL SECURITY")
    op.drop_table("workout_template_exercises")
    op.drop_table("workout_templates")
    op.execute("ALTER TABLE exercises NO FORCE ROW LEVEL SECURITY")
    op.drop_table("exercises")
    op.execute("DROP TYPE IF EXISTS load_model")
