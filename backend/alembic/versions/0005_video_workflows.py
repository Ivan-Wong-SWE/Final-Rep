"""User-owned video quotas, metadata, and processing attempts.

Revision ID: 0005_video_workflows
Revises: 0004_set_analysis
"""

from alembic import op

revision = "0005_video_workflows"
down_revision = "0004_set_analysis"
branch_labels = None
depends_on = None

_RLS_OWNER_EXPR = "owner_id = NULLIF(current_setting('app.user_id', true), '')::uuid"


def _enable_owner_rls(table_name: str) -> None:
    op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {table_name}_read ON {table_name} "
        f"FOR SELECT USING ({_RLS_OWNER_EXPR})"
    )
    op.execute(
        f"CREATE POLICY {table_name}_insert ON {table_name} "
        f"FOR INSERT WITH CHECK ({_RLS_OWNER_EXPR})"
    )
    op.execute(
        f"CREATE POLICY {table_name}_update ON {table_name} "
        f"FOR UPDATE USING ({_RLS_OWNER_EXPR}) WITH CHECK ({_RLS_OWNER_EXPR})"
    )
    op.execute(
        f"CREATE POLICY {table_name}_delete ON {table_name} "
        f"FOR DELETE USING ({_RLS_OWNER_EXPR})"
    )


def upgrade() -> None:
    from app.models.video import UserStorageQuota, Video, VideoAnalysisAttempt

    bind = op.get_bind()
    UserStorageQuota.__table__.create(bind=bind)
    Video.__table__.create(bind=bind)
    VideoAnalysisAttempt.__table__.create(bind=bind)

    _enable_owner_rls("user_storage_quotas")
    _enable_owner_rls("videos")
    _enable_owner_rls("video_analysis_attempts")

    op.execute(
        "DO $$ BEGIN "
        "GRANT SELECT, INSERT, UPDATE, DELETE ON "
        "user_storage_quotas, videos, video_analysis_attempts TO authenticated; "
        "EXCEPTION WHEN OTHERS THEN "
        "RAISE NOTICE 'skipping grants: %', SQLERRM; "
        "END $$"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE video_analysis_attempts NO FORCE ROW LEVEL SECURITY")
    op.drop_table("video_analysis_attempts")
    op.execute("ALTER TABLE videos NO FORCE ROW LEVEL SECURITY")
    op.drop_table("videos")
    op.execute("ALTER TABLE user_storage_quotas NO FORCE ROW LEVEL SECURITY")
    op.drop_table("user_storage_quotas")
    op.execute("DROP TYPE IF EXISTS processing_status")
    op.execute("DROP TYPE IF EXISTS video_slot_type")
    op.execute("DROP TYPE IF EXISTS video_upload_status")
    op.execute("DROP TYPE IF EXISTS video_source")
