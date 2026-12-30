# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
DNS-rebinding protection for the HTTP/streamable-http transports.

The pinned FastMCP/MCP SDK versions do not plumb the underlying MCP SDK's
``TransportSecuritySettings`` (Host/Origin allowlisting) through to
``FastMCP.run()``, so a page in a developer's browser performing a DNS-rebind
could otherwise reach ``initialize``/``tools/call`` on a loopback-bound server
with a forged ``Host``/``Origin``. This middleware fills that gap directly.

No legitimate MCP client (stdio, or a programmatic HTTP client such as the
connector script) sends a browser-style ``Origin`` header, so any request
carrying one is rejected outright regardless of mode. The ``Host`` header is
additionally restricted to the configured loopback hosts when the server is
*not* running under an explicit non-loopback opt-in (``--allow-non-local-http``);
in that opt-in mode (e.g. AWS AgentCore) the platform owns the network
boundary and assigns a ``Host`` value this server cannot enumerate in advance,
so Host validation is skipped there and the Origin check remains as the one
rebinding-relevant defense.
"""

from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp


class RebindingProtectionMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp, allowed_hosts: frozenset[str] | None, port: int):
        super().__init__(app)
        self._allowed_hosts = allowed_hosts
        self._port = port

    async def dispatch(self, request: Request, call_next):
        origin = request.headers.get("origin")
        if origin:
            return PlainTextResponse("Forbidden: unexpected Origin header.", status_code=403)

        if self._allowed_hosts is not None:
            host_header = request.headers.get("host", "")
            host_only = host_header.split(":", 1)[0]
            if host_only not in self._allowed_hosts:
                return PlainTextResponse(
                    "Misdirected Request: unexpected Host header.", status_code=421
                )

        return await call_next(request)


def get_rebinding_protection_middleware(
    *, loopback_hosts: frozenset[str], port: int, allow_non_local_http: bool
) -> Middleware:
    # Host validation only makes sense when we can enumerate the expected
    # values (loopback mode). Under an explicit non-loopback opt-in the
    # platform (e.g. AgentCore) owns the network boundary and may present any
    # Host value, so skip that check there and rely on the Origin check.
    allowed_hosts = None if allow_non_local_http else loopback_hosts
    return Middleware(RebindingProtectionMiddleware, allowed_hosts=allowed_hosts, port=port)
