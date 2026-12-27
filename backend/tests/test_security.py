import os
from collections.abc import Generator
from typing import Annotated
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg://test:test@127.0.0.1/test_only"
)
os.environ.setdefault("SUPABASE_URL", "https://project.example.test")

import jwt
import pytest
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from starlette.requests import Request

from app import db, security
from app.config import Settings
from app.main import create_app

USER_ID = "0f2a6a17-a5cf-4e84-a635-33b201c01d4a"
OTHER_USER_ID = "82e1b08f-4be8-4c8f-9e82-9e4ac86b702f"
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
REDIS_TEST_URL = os.getenv("REDIS_TEST_URL")


def make_app(cors_allowed_origins: str = "http://localhost:3000"):
    app_settings = Settings(
        database_url="postgresql+psycopg://test:test@localhost/test_only",
        supabase_url="https://project.example.test",
        cors_allowed_origins=cors_allowed_origins,
    )
    test_app = create_app(app_settings)

    async def allow_rate_limit() -> None:
        return None

    test_app.dependency_overrides[security.enforce_rate_limit] = allow_rate_limit
    return test_app


def make_user_data_app():
    test_app = make_app()

    @test_app.get("/users/{requested_user_id}")
    def read_test_user_data(owned_user_id: str = Depends(security.owns_user)):
        # This route exists only in the test application, not the product API.
        return {"user_id": owned_user_id, "records": ["private test record"]}

    return test_app


def test_supabase_jwt_is_verified_and_uuid_normalized(monkeypatch):
    monkeypatch.setattr(
        security,
        "jwks_client",
        lambda: Mock(get_signing_key_from_jwt=Mock(return_value=Mock(key="test-key"))),
    )
    decoded = Mock(return_value={"sub": USER_ID})
    monkeypatch.setattr(security.jwt, "decode", decoded)

    assert security.verified_user_id("token") == USER_ID
    assert decoded.call_args.kwargs["audience"] == "authenticated"
    assert decoded.call_args.kwargs["issuer"] == security.settings.effective_jwt_issuer


def test_invalid_token_fails_authentication(monkeypatch):
    monkeypatch.setattr(
        security,
        "jwks_client",
        lambda: Mock(
            get_signing_key_from_jwt=Mock(side_effect=jwt.InvalidTokenError())
        ),
    )
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials="bad")

    with pytest.raises(HTTPException) as error:
        import asyncio

        asyncio.run(security.current_user_id(credentials))

    assert error.value.status_code == 401


def test_user_data_endpoint_requires_a_bearer_token():
    response = TestClient(make_user_data_app()).get(f"/users/{USER_ID}")

    assert response.status_code == 401
    assert response.json()["detail"] == "Bearer token required"


def test_user_data_endpoint_rejects_an_invalid_bearer_token(monkeypatch):
    monkeypatch.setattr(
        security, "verified_user_id", Mock(side_effect=jwt.InvalidTokenError("invalid"))
    )

    response = TestClient(make_user_data_app()).get(
        f"/users/{USER_ID}", headers={"Authorization": "Bearer invalid"}
    )

    assert response.status_code == 401


def test_user_data_endpoint_returns_only_the_authenticated_users_records(monkeypatch):
    monkeypatch.setattr(security, "verified_user_id", lambda _token: USER_ID)

    response = TestClient(make_user_data_app()).get(
        f"/users/{USER_ID}", headers={"Authorization": "Bearer valid"}
    )

    assert response.status_code == 200
    assert response.json() == {"user_id": USER_ID, "records": ["private test record"]}


def test_user_data_endpoint_hides_another_users_records(monkeypatch):
    monkeypatch.setattr(security, "verified_user_id", lambda _token: USER_ID)

    response = TestClient(make_user_data_app()).get(
        f"/users/{OTHER_USER_ID}", headers={"Authorization": "Bearer valid"}
    )

    assert response.status_code == 404
    assert "records" not in response.text


def test_user_data_endpoint_hides_malformed_user_ids(monkeypatch):
    monkeypatch.setattr(security, "verified_user_id", lambda _token: USER_ID)

    response = TestClient(make_user_data_app()).get(
        "/users/not-a-uuid", headers={"Authorization": "Bearer valid"}
    )

    assert response.status_code == 404
    assert "records" not in response.text


def test_ownership_rejects_other_user():
    with pytest.raises(HTTPException) as error:
        security.owns_user(OTHER_USER_ID, USER_ID)

    assert error.value.status_code == 404


def test_ownership_rejects_invalid_user_id():
    with pytest.raises(HTTPException) as error:
        security.owns_user("invalid", USER_ID)

    assert error.value.status_code == 404


def test_rls_context_is_parameterized_and_transaction_local(monkeypatch):
    session = Mock()
    session.begin.return_value.__enter__ = Mock(return_value=None)
    session.begin.return_value.__exit__ = Mock(return_value=False)
    session_factory = Mock()
    session_factory.return_value.__enter__ = Mock(return_value=session)
    session_factory.return_value.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(db, "SessionLocal", session_factory)

    generator = db.get_user_session(USER_ID)
    assert next(generator) is session
    statement, parameters = session.execute.call_args.args
    assert "set_config('app.user_id', :user_id, true)" in str(statement)
    assert parameters["user_id"] == USER_ID
    generator.close()


def test_rls_setup_failure_stops_a_protected_test_endpoint(monkeypatch):
    session = Mock()
    session.begin.return_value.__enter__ = Mock(return_value=None)
    session.begin.return_value.__exit__ = Mock(return_value=False)
    session.execute.side_effect = RuntimeError("context setup failed")
    session_factory = Mock()
    session_factory.return_value.__enter__ = Mock(return_value=session)
    session_factory.return_value.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(db, "SessionLocal", session_factory)

    endpoint_ran = False
    test_app = make_app()

    def test_only_user_session() -> Generator[Session, None, None]:
        yield from db.get_user_session(USER_ID)

    @test_app.get("/protected-test-data")
    def read_protected_test_data(
        _session: Annotated[Session, Depends(test_only_user_session)],
    ):
        nonlocal endpoint_ran
        endpoint_ran = True
        return {"records": ["private test record"]}

    response = TestClient(test_app, raise_server_exceptions=False).get(
        "/protected-test-data"
    )

    assert response.status_code == 500
    assert not endpoint_ran


def test_cors_allows_only_origins_configured_on_the_application():
    test_app = make_app("https://gym.example.test")

    @test_app.get("/cors-test")
    def cors_test_resource():
        return {"ok": True}

    with TestClient(test_app) as client:
        allowed = client.get(
            "/cors-test", headers={"Origin": "https://gym.example.test"}
        )
        denied = client.get("/cors-test", headers={"Origin": "https://outside.example"})

    assert (
        allowed.headers.get("access-control-allow-origin") == "https://gym.example.test"
    )
    assert "access-control-allow-origin" not in denied.headers


def test_interactive_api_documentation_and_schema_are_disabled():
    with TestClient(make_app()) as client:
        responses = [client.get(path) for path in ("/docs", "/redoc", "/openapi.json")]

    assert [response.status_code for response in responses] == [404, 404, 404]


def test_settings_parse_explicit_origin_list():
    configured = Settings(
        database_url="postgresql+psycopg://test:test@localhost/db",
        supabase_url="https://project.example.test",
        cors_allowed_origins="https://gym.example.test, https://staging.example.test/",
    )

    assert configured.allowed_origins == [
        "https://gym.example.test",
        "https://staging.example.test",
    ]


def make_request(headers=None):
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": [
                (key.lower().encode(), value.encode())
                for key, value in (headers or {}).items()
            ],
            "client": ("192.0.2.4", 1234),
            "server": ("test", 80),
            "scheme": "http",
            "query_string": b"",
        }
    )


def test_rate_limit_uses_authenticated_user_bucket(monkeypatch):
    evaluator = AsyncMock(return_value=1)
    redis = Mock(eval=evaluator)
    monkeypatch.setattr(security, "redis_client", lambda: redis)
    monkeypatch.setattr(security, "verified_user_id", lambda _token: USER_ID)

    import asyncio

    asyncio.run(
        security.enforce_rate_limit(make_request({"Authorization": "Bearer token"}))
    )

    assert evaluator.call_args.args[2] == f"rate:user:{USER_ID}"


def test_rate_limit_uses_ip_and_returns_429_when_empty(monkeypatch):
    redis = Mock(eval=AsyncMock(return_value=0))
    monkeypatch.setattr(security, "redis_client", lambda: redis)

    import asyncio

    with pytest.raises(HTTPException) as error:
        asyncio.run(security.enforce_rate_limit(make_request()))

    assert redis.eval.call_args.args[2] == "rate:ip:192.0.2.4"
    assert error.value.status_code == 429


def test_rate_limit_fails_closed_when_redis_is_down(monkeypatch):
    redis = Mock(eval=AsyncMock(side_effect=ConnectionError("offline")))
    monkeypatch.setattr(security, "redis_client", lambda: redis)

    import asyncio

    with pytest.raises(HTTPException) as error:
        asyncio.run(security.enforce_rate_limit(make_request()))

    assert error.value.status_code == 503


def test_manual_rate_limit_probe_route_uses_the_application_limit(monkeypatch):
    from rate_limit_smoke import app as smoke_app

    evaluator = AsyncMock(side_effect=[1, 0])
    monkeypatch.setattr(security, "redis_client", lambda: Mock(eval=evaluator))

    with TestClient(smoke_app) as client:
        allowed = client.get("/__test/rate-limit")
        limited = client.get("/__test/rate-limit")

    assert allowed.status_code == 200
    assert allowed.json() == {"ok": True}
    assert limited.status_code == 429


@pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="Set TEST_DATABASE_URL to an isolated PostgreSQL test database",
)
def test_rls_context_clears_after_commit_and_rollback_on_a_reused_connection(
    monkeypatch,
):
    engine = create_engine(TEST_DATABASE_URL, pool_size=1, max_overflow=0)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(db, "SessionLocal", session_factory)

    def current_context():
        with engine.connect() as connection:
            return connection.execute(
                text("SELECT current_setting('app.user_id', true)")
            ).scalar_one_or_none()

    try:
        committed = db.get_user_session(USER_ID)
        committed_session = next(committed)
        assert (
            committed_session.execute(
                text("SELECT current_setting('app.user_id', true)")
            ).scalar_one()
            == USER_ID
        )
        with pytest.raises(StopIteration):
            next(committed)
        assert current_context() in (None, "")

        rolled_back = db.get_user_session(OTHER_USER_ID)
        rolled_back_session = next(rolled_back)
        assert (
            rolled_back_session.execute(
                text("SELECT current_setting('app.user_id', true)")
            ).scalar_one()
            == OTHER_USER_ID
        )
        with pytest.raises(RuntimeError, match="force rollback"):
            rolled_back.throw(RuntimeError("force rollback"))
        assert current_context() in (None, "")
    finally:
        engine.dispose()


@pytest.mark.skipif(
    not REDIS_TEST_URL, reason="Set REDIS_TEST_URL to a disposable Redis instance"
)
def test_redis_service_enforces_burst_capacity_and_refill():
    redis = Redis.from_url(REDIS_TEST_URL, decode_responses=True)
    key = f"test:rate:pytest:{uuid4()}"
    now = 1_800_000_000.0

    try:
        burst_results = [
            redis.eval(security._BUCKET_SCRIPT, 1, key, 30, now, 10 / 60)
            for _ in range(30)
        ]
        exhausted_result = redis.eval(security._BUCKET_SCRIPT, 1, key, 30, now, 10 / 60)
        refilled_result = redis.eval(
            security._BUCKET_SCRIPT, 1, key, 30, now + 6, 10 / 60
        )

        assert burst_results == [1] * 30
        assert exhausted_result == 0
        assert refilled_result == 1
    finally:
        redis.delete(key)
        redis.close()
