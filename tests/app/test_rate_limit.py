# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Per-caller rate limiting tests."""

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from app.utils.rate_limit import RateLimitMiddleware


def _ok(request):
    return PlainTextResponse("ok")


def _make_app(limit_per_minute: int) -> Starlette:
    middleware = [Middleware(RateLimitMiddleware, limit_per_minute=limit_per_minute)]
    return Starlette(routes=[Route("/mcp", _ok)], middleware=middleware)


def test_requests_within_limit_succeed():
    client = TestClient(_make_app(limit_per_minute=5))
    for _ in range(5):
        assert client.get("/mcp").status_code == 200


def test_requests_over_limit_are_rejected():
    client = TestClient(_make_app(limit_per_minute=3))
    statuses = [client.get("/mcp").status_code for _ in range(5)]
    assert statuses[:3] == [200, 200, 200]
    assert statuses[3:] == [429, 429]


def test_different_callers_have_independent_buckets(monkeypatch):
    # TestClient always uses the same synthetic client host, so this test
    # exercises the per-key bucketing logic directly rather than through HTTP.
    middleware = RateLimitMiddleware(app=None, limit_per_minute=2)
    assert middleware._is_allowed("1.2.3.4") is True
    assert middleware._is_allowed("1.2.3.4") is True
    assert middleware._is_allowed("1.2.3.4") is False
    # A different key has its own independent bucket.
    assert middleware._is_allowed("5.6.7.8") is True
