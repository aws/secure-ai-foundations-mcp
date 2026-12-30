# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Per-caller rate limiting for the HTTP/streamable-http transports.

On the shared AgentCore runtime, every authenticated caller shares one
Bedrock-backed MCP server with no per-caller limit, so a careless or
compromised account can drive Bedrock spend/throttling for every other user.

Callers are keyed on the VERIFIED JWT ``sub`` claim when JWT verification is
configured (``MDAA_JWT_JWKS_URL`` plus ``MDAA_JWT_ISSUER`` / ``MDAA_JWT_AUDIENCE``);
a token that is missing, malformed, or fails signature/issuer/audience/expiry
verification is never trusted for keying (an unverified ``sub`` would let a
caller mint a fresh bucket per request). Without a verified subject the
limiter falls back to the remote IP, a coarser bucket (NATs and shared egress
IPs share it).
"""

import os
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from typing import Any

import jwt
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp

DEFAULT_RATE_LIMIT_PER_MINUTE: int = 60


def build_jwt_subject_verifier() -> Callable[[str], str | None] | None:
    """Build a verifier ``token -> sub | None`` from env config, or None if unconfigured.

    Requires ``MDAA_JWT_JWKS_URL``; ``MDAA_JWT_ISSUER`` and ``MDAA_JWT_AUDIENCE``
    are enforced when set. Returns None (never raises) on any verification failure.
    """
    jwks_url = os.environ.get("MDAA_JWT_JWKS_URL", "").strip()
    if not jwks_url:
        return None
    issuer = os.environ.get("MDAA_JWT_ISSUER", "").strip() or None
    audience = os.environ.get("MDAA_JWT_AUDIENCE", "").strip() or None
    jwks_client = jwt.PyJWKClient(jwks_url, cache_keys=True)

    def verify(token: str) -> str | None:
        try:
            signing_key = jwks_client.get_signing_key_from_jwt(token)
            claims: dict[str, Any] = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256", "ES256"],
                issuer=issuer,
                audience=audience,
                options={
                    "require": ["exp", "sub"],
                    "verify_aud": audience is not None,
                    "verify_iss": issuer is not None,
                },
            )
        except Exception:
            return None
        sub = claims.get("sub")
        return sub if isinstance(sub, str) and sub and len(sub) <= 256 else None

    return verify


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Sliding-window limiter keyed on verified JWT subject, else remote IP."""

    def __init__(
        self,
        app: ASGIApp,
        limit_per_minute: int,
        jwt_subject_verifier: Callable[[str], str | None] | None = None,
    ):
        super().__init__(app)
        self._verify_subject = jwt_subject_verifier
        self._limit = limit_per_minute
        self._window_seconds = 60.0
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _ip_key(self, request: Request) -> str:
        client = request.client
        return client.host if client else "unknown"

    async def _caller_key(self, request: Request) -> str:
        if self._verify_subject is not None:
            auth = request.headers.get("authorization", "")
            scheme, _, token = auth.partition(" ")
            if scheme.lower() == "bearer" and token.strip():
                sub = await run_in_threadpool(self._verify_subject, token.strip())
                if sub:
                    return f"sub:{sub}"
        return f"ip:{self._ip_key(request)}"

    def _is_allowed(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > self._window_seconds:
                hits.popleft()
            if len(hits) >= self._limit:
                return False
            hits.append(now)
            return True

    async def dispatch(self, request: Request, call_next):
        key = await self._caller_key(request)
        if not self._is_allowed(key):
            return PlainTextResponse(
                "Too Many Requests: per-caller rate limit exceeded.", status_code=429
            )
        return await call_next(request)


def get_rate_limit_middleware() -> Middleware:
    limit = int(os.environ.get("MDAA_RATE_LIMIT_PER_MINUTE", DEFAULT_RATE_LIMIT_PER_MINUTE))
    return Middleware(
        RateLimitMiddleware,
        limit_per_minute=limit,
        jwt_subject_verifier=build_jwt_subject_verifier(),
    )
