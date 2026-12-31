"""Unit and CLI tests for release readiness checks."""

import json
import os
from unittest.mock import MagicMock, Mock

import pytest
from sqlalchemy.exc import OperationalError

os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg://test:test@127.0.0.1/test_only"
)
os.environ.setdefault("SUPABASE_URL", "https://project.example.test")

from app import release_check
from app.config import Settings
from app.release_check import CheckResult


def make_settings(**overrides: str) -> Settings:
    defaults = {
        "database_url": "postgresql+psycopg://appuser:supersecret@db.internal:5432/gym",
        "supabase_url": "https://abc123.supabase.co",
        "redis_url": "redis://:redispass@redis.internal:6379/0",
        "cors_allowed_origins": "https://gym.example.com",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _mock_engine_with_error(error: Exception | None = None) -> Mock:
    connection = MagicMock()
    if error is not None:
        connection.execute.side_effect = error
    engine = Mock()
    engine.connect.return_value.__enter__ = Mock(return_value=connection)
    engine.connect.return_value.__exit__ = Mock(return_value=False)
    return engine


def test_check_configuration_passes_with_valid_settings():
    result = release_check.check_configuration(
        make_settings(), reject_placeholders=True
    )

    assert result.ok is True
    assert "1 CORS origin(s)" in result.detail
    assert "supersecret" not in result.detail
    assert "redispass" not in result.detail


def test_check_configuration_rejects_placeholders_and_empty_origins():
    bad_settings = make_settings(
        database_url="postgresql+psycopg://USER:PASSWORD@HOST:5432/DATABASE",
        supabase_url="https://YOUR_PROJECT.supabase.co",
        cors_allowed_origins="   ",
    )

    result = release_check.check_configuration(bad_settings, reject_placeholders=True)

    assert result.ok is False
    assert "DATABASE_URL contains placeholder values" in result.detail
    assert "SUPABASE_URL contains placeholder values" in result.detail
    assert "CORS_ALLOWED_ORIGINS has no valid origins" in result.detail


def test_check_database_reports_success_and_redacts_failure_details():
    ok_result = release_check.check_database(_mock_engine_with_error())
    assert ok_result.ok is True

    error = OperationalError(
        "SELECT 1", {}, Exception("password=supersecret connection refused")
    )
    fail_result = release_check.check_database(_mock_engine_with_error(error))
    assert fail_result.ok is False
    assert "OperationalError" in fail_result.detail
    assert "supersecret" not in fail_result.detail


def test_check_migrations_passes_when_current_matches_head(monkeypatch):
    script = Mock(get_heads=Mock(return_value=["0006_custom_programs"]))
    context = Mock(get_current_heads=Mock(return_value=["0006_custom_programs"]))
    monkeypatch.setattr(release_check.ScriptDirectory, "from_config", lambda _c: script)
    monkeypatch.setattr(release_check.MigrationContext, "configure", lambda _c: context)

    result = release_check.check_migrations(_mock_engine_with_error())

    assert result.ok is True
    assert "0006_custom_programs" in result.detail


def test_check_migrations_fails_on_revision_mismatch(monkeypatch):
    script = Mock(get_heads=Mock(return_value=["0006_custom_programs"]))
    context = Mock(get_current_heads=Mock(return_value=["0005_video_workflows"]))
    monkeypatch.setattr(release_check.ScriptDirectory, "from_config", lambda _c: script)
    monkeypatch.setattr(release_check.MigrationContext, "configure", lambda _c: context)

    result = release_check.check_migrations(_mock_engine_with_error())

    assert result.ok is False
    assert "current=0005_video_workflows" in result.detail
    assert "expected=0006_custom_programs" in result.detail


def test_check_redis_passes_and_handles_connection_errors(monkeypatch):
    good_client = Mock(ping=Mock(return_value=True))
    monkeypatch.setattr(release_check.Redis, "from_url", lambda *_a, **_kw: good_client)
    ok_result = release_check.check_redis("redis://:secret@redis.internal:6379/0")
    assert ok_result.ok is True
    good_client.close.assert_called_once()

    bad_client = Mock(ping=Mock(side_effect=OSError("secret unreachable")))
    monkeypatch.setattr(release_check.Redis, "from_url", lambda *_a, **_kw: bad_client)
    fail_result = release_check.check_redis("redis://:secret@redis.internal:6379/0")
    assert fail_result.ok is False
    assert "OSError" in fail_result.detail
    assert "secret" not in fail_result.detail
    bad_client.close.assert_called_once()


def test_main_emits_json_and_exits_nonzero_on_failure(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setattr(
        release_check,
        "run_release_checks",
        lambda *_a, **_kw: [
            CheckResult(name="configuration", ok=True, detail="ok"),
            CheckResult(name="database", ok=False, detail="unreachable"),
        ],
    )

    exit_code = release_check.main(["--json"])
    output = json.loads(capsys.readouterr().out)

    assert exit_code == 1
    assert output["ok"] is False
    assert output["checks"][1]["name"] == "database"


def test_main_returns_zero_when_all_checks_pass(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setattr(
        release_check,
        "run_release_checks",
        lambda *_a, **_kw: [
            CheckResult(name="configuration", ok=True, detail="ok"),
            CheckResult(name="database", ok=True, detail="ok"),
            CheckResult(name="migrations", ok=True, detail="head"),
            CheckResult(name="redis", ok=True, detail="ok"),
        ],
    )

    exit_code = release_check.main([])
    output = capsys.readouterr().out

    assert exit_code == 0
    assert "[PASS] migrations: head" in output


def test_run_release_checks_skips_migrations_when_database_fails(monkeypatch):
    engine = _mock_engine_with_error(
        OperationalError("SELECT 1", {}, Exception("down"))
    )
    monkeypatch.setattr(release_check, "create_engine", lambda *_a, **_kw: engine)
    monkeypatch.setattr(
        release_check,
        "check_redis",
        lambda *_a, **_kw: CheckResult(name="redis", ok=True, detail="ok"),
    )

    results = release_check.run_release_checks(make_settings())
    by_name = {result.name: result for result in results}

    assert by_name["configuration"].ok is True
    assert by_name["database"].ok is False
    assert by_name["migrations"].ok is False
    assert "Skipped" in by_name["migrations"].detail
    assert by_name["redis"].ok is True
    engine.dispose.assert_called_once()
