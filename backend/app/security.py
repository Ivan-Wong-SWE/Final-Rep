import time
from collections.abc import Awaitable
from functools import lru_cache
from typing import Annotated, cast
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.config import settings

bearer = HTTPBearer(auto_error=False)


@lru_cache(maxsize=1)
def jwks_client() -> PyJWKClient:
    return PyJWKClient(
        f"{settings.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json",
        cache_jwk_set=True,
    )


def verified_user_id(token: str) -> str:
    key = jwks_client().get_signing_key_from_jwt(token).key
    claims = jwt.decode(
        token,
        key,
        algorithms=["ES256", "RS256"],
        issuer=settings.effective_jwt_issuer,
        audience="authenticated",
    )
    return str(UUID(claims["sub"]))


async def current_user_id(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer token required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        return verified_user_id(credentials.credentials)
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid access token",
            headers={"WWW-Authenticate": "Bearer"},
        )


def owns_user(
    requested_user_id: str,
    authenticated_user_id: Annotated[str, Depends(current_user_id)],
) -> str:
    try:
        requested = str(UUID(requested_user_id))
    except ValueError:
        raise HTTPException(status_code=404, detail="Not found")
    if requested != authenticated_user_id:
        raise HTTPException(status_code=404, detail="Not found")
    return authenticated_user_id


@lru_cache(maxsize=1)
def redis_client() -> Redis:
    return Redis.from_url(settings.redis_url, decode_responses=True)


_BUCKET_SCRIPT = """
local state = redis.call('HMGET', KEYS[1], 'tokens', 'updated')
local tokens = tonumber(state[1]) or tonumber(ARGV[1])
local updated = tonumber(state[2]) or tonumber(ARGV[2])
local now = tonumber(ARGV[2])
tokens = math.min(tonumber(ARGV[1]), tokens + math.max(0, now - updated) * tonumber(ARGV[3]))
local allowed = 0
if tokens >= 1 then tokens = tokens - 1; allowed = 1 end
redis.call('HSET', KEYS[1], 'tokens', tokens, 'updated', now)
redis.call('EXPIRE', KEYS[1], 600)
return allowed
"""


async def enforce_rate_limit(request: Request) -> None:
    # Authenticate optionally here so public routes also receive an IP bucket.
    authorization = request.headers.get("authorization", "")
    identity = "ip:" + (request.client.host if request.client else "unknown")
    if authorization.lower().startswith("bearer "):
        token = authorization[7:]
        try:
            identity = "user:" + verified_user_id(token)
        except (jwt.PyJWTError, ValueError, KeyError):
            raise HTTPException(
                status_code=401,
                detail="Invalid access token",
                headers={"WWW-Authenticate": "Bearer"},
            )
    try:
        raw_allowed = redis_client().eval(
            _BUCKET_SCRIPT,
            1,
            f"rate:{identity}",
            "30",
            str(time.time()),
            str(10 / 60),
        )
        allowed = await cast(Awaitable[int], raw_allowed)
    except (RedisError, OSError):
        raise HTTPException(status_code=503, detail="Rate limiting unavailable")
    if not allowed:
        raise HTTPException(
            status_code=429, detail="Rate limit exceeded", headers={"Retry-After": "6"}
        )
