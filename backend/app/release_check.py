"""Release readiness checks for container startup and deployment verification.

Run via ``python -m app.release_check`` to verify required configuration,
database connectivity, Alembic migration head alignment, and Redis reachability.
Credentials in connection URLs are never printed in output.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass

from alembic.config import Config as AlembicConfig
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from alembic.util import CommandError as AlembicCommandError
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings, settings

_PLACEHOLDER_MARKERS = (
    "USER:PASSWORD",
    "HOST:5432",
    "YOUR_PROJECT",
    "example.supabase.co",
    "localhost/placeholder",
)


@dataclass(frozen=True)
class CheckResult:
    """Outcome of an individual release readiness check."""

    name: str
    ok: bool
    detail: str


def _contains_placeholder(value: str) -> bool:
    return any(marker in value for marker in _PLACEHOLDER_MARKERS)


def check_configuration(
    app_settings: Settings, *, reject_placeholders: bool = False
) -> CheckResult:
    """Validate required runtime configuration without exposing secret values."""
    issues: list[str] = []

    if not app_settings.database_url.strip():
        issues.append("DATABASE_URL is empty")
    elif reject_placeholders and _contains_placeholder(app_settings.database_url):
        issues.append("DATABASE_URL contains placeholder values")

    if not app_settings.supabase_url.strip():
        issues.append("SUPABASE_URL is empty")
    elif reject_placeholders and _contains_placeholder(app_settings.supabase_url):
        issues.append("SUPABASE_URL contains placeholder values")

    if not app_settings.redis_url.strip():
        issues.append("REDIS_URL is empty")
    elif reject_placeholders and _contains_placeholder(app_settings.redis_url):
        issues.append("REDIS_URL contains placeholder values")

    if not app_settings.allowed_origins:
        issues.append("CORS_ALLOWED_ORIGINS has no valid origins")

    if issues:
        return CheckResult(name="configuration", ok=False, detail="; ".join(issues))
    return CheckResult(
        name="configuration",
        ok=True,
        detail=(
            f"Required settings present; "
            f"{len(app_settings.allowed_origins)} CORS origin(s) configured"
        ),
    )


def check_database(engine: Engine) -> CheckResult:
    """Confirm PostgreSQL accepts connections and executes a read query."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError) as exc:
        return CheckResult(
            name="database",
            ok=False,
            detail=f"Database check failed ({type(exc).__name__})",
        )
    return CheckResult(name="database", ok=True, detail="Database reachable")


def check_migrations(
    engine: Engine, alembic_ini_path: str = "alembic.ini"
) -> CheckResult:
    """Verify the database schema revision matches the Alembic head revision(s)."""
    try:
        alembic_config = AlembicConfig(alembic_ini_path)
        script = ScriptDirectory.from_config(alembic_config)
        expected_heads = set(script.get_heads())
    except (AlembicCommandError, OSError, KeyError, ValueError) as exc:
        return CheckResult(
            name="migrations",
            ok=False,
            detail=f"Could not load Alembic scripts ({type(exc).__name__})",
        )

    try:
        with engine.connect() as connection:
            context = MigrationContext.configure(connection)
            current_heads = set(context.get_current_heads())
    except (SQLAlchemyError, OSError) as exc:
        return CheckResult(
            name="migrations",
            ok=False,
            detail=f"Could not read database revision ({type(exc).__name__})",
        )

    if current_heads != expected_heads:
        current_label = ",".join(sorted(current_heads)) or "none"
        expected_label = ",".join(sorted(expected_heads)) or "none"
        return CheckResult(
            name="migrations",
            ok=False,
            detail=(
                f"Revision mismatch: current={current_label}, expected={expected_label}"
            ),
        )

    head_label = ",".join(sorted(current_heads)) or "none"
    return CheckResult(
        name="migrations",
        ok=True,
        detail=f"Schema at head ({head_label})",
    )


def check_redis(redis_url: str, *, timeout_seconds: float = 5.0) -> CheckResult:
    """Confirm Redis accepts connections and responds to PING."""
    client: Redis | None = None
    try:
        client = Redis.from_url(
            redis_url,
            socket_connect_timeout=timeout_seconds,
            socket_timeout=timeout_seconds,
            decode_responses=True,
        )
        if not client.ping():
            return CheckResult(
                name="redis", ok=False, detail="Redis PING returned false"
            )
    except (RedisError, OSError, ValueError) as exc:
        return CheckResult(
            name="redis",
            ok=False,
            detail=f"Redis check failed ({type(exc).__name__})",
        )
    finally:
        if client is not None:
            client.close()
    return CheckResult(name="redis", ok=True, detail="Redis reachable")


def run_release_checks(
    app_settings: Settings = settings,
    *,
    alembic_ini_path: str = "alembic.ini",
    reject_placeholders: bool = False,
) -> list[CheckResult]:
    """Execute all release readiness checks and return their outcomes."""
    config_result = check_configuration(
        app_settings, reject_placeholders=reject_placeholders
    )
    results = [config_result]

    if not app_settings.database_url.strip():
        results.append(
            CheckResult(
                name="database",
                ok=False,
                detail="Skipped because DATABASE_URL is empty",
            )
        )
        results.append(
            CheckResult(
                name="migrations",
                ok=False,
                detail="Skipped because DATABASE_URL is empty",
            )
        )
    else:
        engine = create_engine(
            app_settings.database_url,
            pool_pre_ping=True,
            connect_args={"connect_timeout": 5},
        )
        try:
            db_result = check_database(engine)
            results.append(db_result)
            if db_result.ok:
                results.append(check_migrations(engine, alembic_ini_path))
            else:
                results.append(
                    CheckResult(
                        name="migrations",
                        ok=False,
                        detail="Skipped because database is unreachable",
                    )
                )
        finally:
            engine.dispose()

    if not app_settings.redis_url.strip():
        results.append(
            CheckResult(
                name="redis",
                ok=False,
                detail="Skipped because REDIS_URL is empty",
            )
        )
    else:
        results.append(check_redis(app_settings.redis_url))

    return results


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.release_check",
        description="Verify backend release readiness (config, DB, migrations, Redis).",
    )
    parser.add_argument(
        "--alembic-ini",
        default="alembic.ini",
        help="Path to alembic.ini (default: alembic.ini).",
    )
    parser.add_argument(
        "--reject-placeholders",
        action="store_true",
        help="Fail if configuration values contain example/placeholder markers.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit check results as JSON.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint returning 0 when all checks pass, 1 otherwise."""
    args = _build_parser().parse_args(argv)
    results = run_release_checks(
        settings,
        alembic_ini_path=args.alembic_ini,
        reject_placeholders=args.reject_placeholders,
    )
    all_ok = all(result.ok for result in results)

    if args.as_json:
        payload = {
            "ok": all_ok,
            "checks": [asdict(result) for result in results],
        }
        print(json.dumps(payload, indent=2))
    else:
        for result in results:
            status = "PASS" if result.ok else "FAIL"
            print(f"[{status}] {result.name}: {result.detail}")

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
