# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""DNS-rebinding protection tests."""

from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from app.utils.transport_security import get_rebinding_protection_middleware


def _ok(request):
    return PlainTextResponse("ok")


def _make_app(*, allow_non_local_http: bool) -> Starlette:
    middleware = [
        get_rebinding_protection_middleware(
            loopback_hosts=frozenset({"127.0.0.1", "::1", "localhost"}),
            port=8000,
            allow_non_local_http=allow_non_local_http,
        )
    ]
    return Starlette(routes=[Route("/mcp", _ok)], middleware=middleware)


class TestLoopbackMode:
    def test_loopback_host_allowed(self):
        client = TestClient(_make_app(allow_non_local_http=False))
        resp = client.get("/mcp", headers={"Host": "127.0.0.1:8000"})
        assert resp.status_code == 200

    def test_foreign_host_rejected(self):
        client = TestClient(_make_app(allow_non_local_http=False))
        resp = client.get("/mcp", headers={"Host": "rebind.attacker.example"})
        assert resp.status_code == 421

    def test_foreign_origin_rejected(self):
        client = TestClient(_make_app(allow_non_local_http=False))
        resp = client.get(
            "/mcp",
            headers={"Host": "127.0.0.1:8000", "Origin": "https://attacker.example"},
        )
        assert resp.status_code == 403

    def test_no_origin_header_is_fine(self):
        client = TestClient(_make_app(allow_non_local_http=False))
        resp = client.get("/mcp", headers={"Host": "127.0.0.1:8000"})
        assert resp.status_code == 200


class TestNonLocalOptIn:
    def test_arbitrary_host_allowed_when_opted_in(self):
        """AgentCore owns the network boundary and assigns its own Host; we
        cannot enumerate it, so Host validation is skipped in this mode."""
        client = TestClient(_make_app(allow_non_local_http=True))
        resp = client.get("/mcp", headers={"Host": "internal.agentcore.example"})
        assert resp.status_code == 200

    def test_origin_still_rejected_when_opted_in(self):
        client = TestClient(_make_app(allow_non_local_http=True))
        resp = client.get(
            "/mcp",
            headers={"Host": "internal.agentcore.example", "Origin": "https://attacker.example"},
        )
        assert resp.status_code == 403
