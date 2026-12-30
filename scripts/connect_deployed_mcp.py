#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Secure AI Foundations MCP Remote Connector — Stdio-to-Streamable-HTTP bridge for deployed MCP servers.

This script acts as a local stdio MCP proxy that forwards requests to a deployed
Secure AI Foundations MCP server (AgentCore Runtime). It supports two auth modes:

  1. IAM SigV4 (default, recommended) — Uses your existing AWS credentials (~/.aws).
     No passwords, no token rotation, no Cognito. Just works.

  2. Cognito JWT — Falls back to username/password auth if MDAA_COGNITO_USER is set.
     Handles automatic token refresh (tokens last ~1 hour, refresh tokens ~30 days).

QUICKSTART (IAM auth — zero config beyond AWS credentials):

  {
    "mcpServers": {
      "secure-ai-foundations-mcp": {
        "command": "python3",
        "args": ["/path/to/scripts/connect_deployed_mcp.py"],
        "env": {
          "MDAA_RUNTIME_ARN": "arn:aws:bedrock-agentcore:us-east-1:123456789012:runtime/your-runtime-id",
          "MDAA_REGION": "us-east-1"
        },
        "autoApprove": [
          "analyze_requirements_tool",
          "get_recommended_starter_kits",
          "get_starter_kit_details_tool",
          "get_starter_kit_requirements",
          "list_modules_tool",
          "get_schema_tool",
          "recommend_module_tool",
          "check_config_completeness_tool",
          "validate_config_tool"
        ]
      }
    }
  }

With org name (auto-resolves ARN from SSM):

  {
    "mcpServers": {
      "secure-ai-foundations-mcp": {
        "command": "python3",
        "args": ["/path/to/scripts/connect_deployed_mcp.py"],
        "env": {
          "MDAA_ORG_NAME": "my-org",
          "MDAA_REGION": "us-east-1"
        }
      }
    }
  }

With Cognito (only if your runtime requires JWT auth):

  {
    "mcpServers": {
      "secure-ai-foundations-mcp": {
        "command": "python3",
        "args": ["/path/to/scripts/connect_deployed_mcp.py"],
        "env": {
          "MDAA_RUNTIME_ARN": "arn:aws:bedrock-agentcore:us-east-1:123456789012:runtime/your-runtime-id",
          "MDAA_REGION": "us-east-1",
          "MDAA_AUTH_MODE": "cognito",
          "MDAA_COGNITO_USER": "<your-cognito-username>",
          "MDAA_COGNITO_PASSWORD": "<your-cognito-password>",
          "MDAA_COGNITO_CLIENT_ID": "<your-client-id>"
        }
      }
    }
  }

Environment Variables:
  MDAA_REGION              - AWS region (default: us-east-1)
  MDAA_AUTH_MODE           - "iam" (default) or "cognito"
  MDAA_AWS_PROFILE         - AWS profile to use for IAM auth (optional)
  MDAA_RUNTIME_ARN         - Direct runtime ARN (skips SSM lookup)
  MDAA_ORG_NAME            - Organization name (resolves ARN from SSM)
  MDAA_ENDPOINT_URL        - Full endpoint URL (skips ARN encoding)

  Cognito-only (when MDAA_AUTH_MODE=cognito):
  MDAA_COGNITO_USER        - Cognito username
  MDAA_COGNITO_PASSWORD    - Cognito password
  MDAA_COGNITO_MFA_CODE    - Current TOTP code (optional; prompted on the terminal if unset)
  MDAA_COGNITO_CLIENT_ID   - Cognito client ID (skips lookup)
  MDAA_USER_POOL_ID        - Cognito user pool ID (skips lookup)
  MDAA_JWT_TOKEN           - Pre-fetched token (skips auth, no auto-refresh)
"""

import json
import os
import sys
import time
import urllib.parse
import urllib.request
from typing import Any

# Token refresh buffer: refresh 5 minutes before expiry
TOKEN_REFRESH_BUFFER_SECONDS = 300


# ---------------------------------------------------------------------------
# IAM SigV4 Auth — uses boto3 (from user's AWS credentials, zero config)
# ---------------------------------------------------------------------------


class IAMAuthManager:
    """Signs requests using AWS SigV4 via the user's existing credentials."""

    def __init__(self):
        self.region = os.environ.get("MDAA_REGION", "us-east-1")
        self.profile = os.environ.get("MDAA_AWS_PROFILE", os.environ.get("AWS_PROFILE", ""))
        self._session = None

    def _get_session(self):
        """Lazy-load boto3 session."""
        if self._session is None:
            try:
                import boto3
            except ImportError:
                raise RuntimeError(
                    "boto3 is required for IAM auth. Install with: pip install boto3\n"
                    "Or switch to Cognito auth: set MDAA_AUTH_MODE=cognito"
                ) from None
            if self.profile:
                self._session = boto3.Session(profile_name=self.profile, region_name=self.region)
            else:
                self._session = boto3.Session(region_name=self.region)
        return self._session

    def sign_request(self, url: str, body: bytes, headers: dict[str, str]) -> dict[str, str]:
        """Add SigV4 authorization headers to the request."""
        from botocore.auth import SigV4Auth
        from botocore.awsrequest import AWSRequest

        session = self._get_session()
        credentials = session.get_credentials()
        if credentials is None:
            raise RuntimeError(
                "No AWS credentials found. Configure via:\n"
                "  - ~/.aws/credentials\n"
                "  - AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY env vars\n"
                "  - IAM role (EC2/ECS/Lambda)\n"
                "  - MDAA_AWS_PROFILE env var"
            )

        # Resolve credentials (handles assumed roles, SSO, etc.)
        frozen = credentials.get_frozen_credentials()

        aws_request = AWSRequest(method="POST", url=url, data=body, headers=headers)
        SigV4Auth(frozen, "bedrock-agentcore", self.region).add_auth(aws_request)

        return dict(aws_request.headers)


# ---------------------------------------------------------------------------
# Cognito JWT Auth — username/password with auto-refresh
# ---------------------------------------------------------------------------


class CognitoAuthManager:
    """Handles JWT token acquisition and refresh via Cognito."""

    def __init__(self):
        self.region = os.environ.get("MDAA_REGION", "us-east-1")
        self.org_name = os.environ.get("MDAA_ORG_NAME", "")
        self.username = os.environ.get("MDAA_COGNITO_USER", "")
        self.password = os.environ.get("MDAA_COGNITO_PASSWORD", "")
        self.client_id = os.environ.get("MDAA_COGNITO_CLIENT_ID", "")
        self.user_pool_id = os.environ.get("MDAA_USER_POOL_ID", "")

        self._token = os.environ.get("MDAA_JWT_TOKEN", "")
        self._token_expiry: float = 0
        self._refresh_token: str = ""

    def get_token(self) -> str:
        """Get a valid JWT token, refreshing if needed."""
        if self._token and self._token_expiry > time.time():
            return self._token

        if self._refresh_token:
            try:
                self._do_refresh()
                return self._token
            except Exception as exc:
                # Fall through to full auth; log the error type only (no token data).
                sys.stderr.write(
                    f"[mdaa-connector] Token refresh failed ({type(exc).__name__}); re-authenticating\n"
                )

        if self._token and not self._token_expiry:
            # Pre-set token with no expiry tracking — assume valid for 50 min
            self._token_expiry = time.time() + 3000
            return self._token

        self._do_auth()
        return self._token

    def _resolve_cognito_ids(self):
        """Resolve Cognito user pool and client IDs."""
        import subprocess

        if not self.user_pool_id and self.org_name:
            result = subprocess.run(
                [
                    "aws",
                    "cognito-idp",
                    "list-user-pools",
                    "--max-results",
                    "20",
                    "--region",
                    self.region,
                    "--query",
                    f"UserPools[?Name=='{self.org_name}-pool'].Id",
                    "--output",
                    "text",
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.user_pool_id = result.stdout.strip()

        if not self.client_id and self.user_pool_id:
            result = subprocess.run(
                [
                    "aws",
                    "cognito-idp",
                    "list-user-pool-clients",
                    "--user-pool-id",
                    self.user_pool_id,
                    "--region",
                    self.region,
                    "--query",
                    "UserPoolClients[0].ClientId",
                    "--output",
                    "text",
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.client_id = result.stdout.strip()

    def _do_auth(self):
        """Perform full Cognito USER_PASSWORD_AUTH flow."""
        import subprocess

        self._resolve_cognito_ids()
        if not self.client_id or not self.username or not self.password:
            raise RuntimeError(
                "Cannot authenticate: missing MDAA_COGNITO_CLIENT_ID, "
                "MDAA_COGNITO_USER, or MDAA_COGNITO_PASSWORD"
            )

        auth_params = json.dumps(
            {
                "ClientId": self.client_id,
                "AuthFlow": "USER_PASSWORD_AUTH",
                "AuthParameters": {
                    "USERNAME": self.username,
                    "PASSWORD": self.password,
                },
            }
        )

        # The password must never become an argv element (visible to
        # other local users via /proc/<pid>/cmdline or `ps`). Pass the request
        # JSON on stdin via `--cli-input-json file:///dev/stdin` instead of as
        # a CLI argument.
        result = subprocess.run(
            [
                "aws",
                "cognito-idp",
                "initiate-auth",
                "--region",
                self.region,
                "--cli-input-json",
                "file:///dev/stdin",
                "--output",
                "json",
            ],
            input=auth_params,
            capture_output=True,
            text=True,
            timeout=15,
        )

        if result.returncode != 0:
            raise RuntimeError(f"Cognito auth failed: {result.stderr}")

        response = json.loads(result.stdout)
        if response.get("ChallengeName"):
            response = self._answer_mfa_challenge(response)
        auth_result = response["AuthenticationResult"]
        self._token = auth_result.get("IdToken") or auth_result.get("AccessToken", "")
        self._refresh_token = auth_result.get("RefreshToken", "")
        expires_in = auth_result.get("ExpiresIn", 3600)
        self._token_expiry = time.time() + expires_in - TOKEN_REFRESH_BUFFER_SECONDS

    def _answer_mfa_challenge(self, response: dict) -> dict:
        """Answer a TOTP MFA challenge (the shipped pool uses ``mfa: required``).

        The code comes from MDAA_COGNITO_MFA_CODE, else it is read from the
        controlling terminal (stdin is the MCP stdio channel, so it cannot be
        used for prompting).
        """
        import getpass
        import subprocess

        challenge = response.get("ChallengeName")
        if challenge != "SOFTWARE_TOKEN_MFA":
            raise RuntimeError(
                f"Unsupported Cognito challenge '{challenge}'. Enroll a TOTP "
                "authenticator for this user (MFA is required) and retry."
            )
        code = os.environ.get("MDAA_COGNITO_MFA_CODE", "")
        if not code:
            try:
                with open("/dev/tty", "r+") as tty:
                    code = getpass.getpass("Cognito TOTP code: ", stream=tty)
            except OSError as exc:
                raise RuntimeError(
                    "MFA is required: set MDAA_COGNITO_MFA_CODE or run with a terminal"
                ) from exc
        payload = json.dumps(
            {
                "ClientId": self.client_id,
                "ChallengeName": "SOFTWARE_TOKEN_MFA",
                "Session": response["Session"],
                "ChallengeResponses": {
                    "USERNAME": self.username,
                    "SOFTWARE_TOKEN_MFA_CODE": code.strip(),
                },
            }
        )
        # Same rule as secrets go over stdin, never argv.
        result = subprocess.run(
            [
                "aws",
                "cognito-idp",
                "respond-to-auth-challenge",
                "--region",
                self.region,
                "--cli-input-json",
                "file:///dev/stdin",
                "--output",
                "json",
            ],
            input=payload,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if result.returncode != 0:
            raise RuntimeError(f"Cognito MFA challenge failed: {result.stderr}")
        return json.loads(result.stdout)

    def _do_refresh(self):
        """Refresh the token using the refresh token."""
        import subprocess

        if not self.client_id:
            self._resolve_cognito_ids()

        auth_params = json.dumps(
            {
                "ClientId": self.client_id,
                "AuthFlow": "REFRESH_TOKEN_AUTH",
                "AuthParameters": {
                    "REFRESH_TOKEN": self._refresh_token,
                },
            }
        )

        # The refresh token must never become an argv element (visible
        # to other local users via /proc/<pid>/cmdline or `ps`). Pass the
        # request JSON on stdin instead of as a CLI argument.
        result = subprocess.run(
            [
                "aws",
                "cognito-idp",
                "initiate-auth",
                "--region",
                self.region,
                "--cli-input-json",
                "file:///dev/stdin",
                "--output",
                "json",
            ],
            input=auth_params,
            capture_output=True,
            text=True,
            timeout=15,
        )

        if result.returncode != 0:
            raise RuntimeError(f"Token refresh failed: {result.stderr}")

        auth_result = json.loads(result.stdout)["AuthenticationResult"]
        self._token = auth_result.get("IdToken") or auth_result.get("AccessToken", "")
        expires_in = auth_result.get("ExpiresIn", 3600)
        self._token_expiry = time.time() + expires_in - TOKEN_REFRESH_BUFFER_SECONDS


# ---------------------------------------------------------------------------
# Endpoint Resolution
# ---------------------------------------------------------------------------


class EndpointResolver:
    """Resolves the deployed MCP endpoint URL."""

    def __init__(self):
        self.region = os.environ.get("MDAA_REGION", "us-east-1")
        self.org_name = os.environ.get("MDAA_ORG_NAME", "")
        self._url = os.environ.get("MDAA_ENDPOINT_URL", "")
        self._runtime_arn = os.environ.get("MDAA_RUNTIME_ARN", "")

    def get_url(self) -> str:
        """Get the MCP endpoint URL, resolving from ARN or SSM if needed."""
        if self._url:
            return self._url

        if self._runtime_arn:
            self._url = self._build_url_from_arn(self._runtime_arn)
            return self._url

        if not self.org_name:
            raise RuntimeError(
                "Set MDAA_ENDPOINT_URL, MDAA_RUNTIME_ARN, or MDAA_ORG_NAME to resolve the endpoint"
            )

        self._url = self._resolve_from_ssm()
        return self._url

    def _build_url_from_arn(self, arn: str) -> str:
        """Build endpoint URL from a runtime ARN."""
        encoded_arn = urllib.parse.quote(arn, safe="")
        return (
            f"https://bedrock-agentcore.{self.region}.amazonaws.com"
            f"/runtimes/{encoded_arn}/invocations?qualifier=DEFAULT"
        )

    def _resolve_from_ssm(self) -> str:
        """Resolve runtime ARN from SSM and build the endpoint URL."""
        import subprocess

        ssm_key = (
            f"/{self.org_name}/mdaa/mcp-server/agentruntime/{self.org_name}-mdaa-mcp-server/arn"
        )
        result = subprocess.run(
            [
                "aws",
                "ssm",
                "get-parameter",
                "--name",
                ssm_key,
                "--query",
                "Parameter.Value",
                "--output",
                "text",
                "--region",
                self.region,
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )

        if result.returncode != 0:
            raise RuntimeError(
                f"Failed to resolve runtime ARN from SSM ({ssm_key}): {result.stderr}"
            )

        runtime_arn = result.stdout.strip()
        return self._build_url_from_arn(runtime_arn)


# ---------------------------------------------------------------------------
# HTTP Transport
# ---------------------------------------------------------------------------


def send_request_iam(
    url: str,
    payload: dict[str, Any],
    iam_auth: IAMAuthManager,
    session_id: str = "",
) -> tuple[dict[str, Any], str]:
    """Send a SigV4-signed request."""
    body = json.dumps(payload).encode("utf-8")

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if session_id:
        headers["Mcp-Session-Id"] = session_id

    try:
        signed_headers = iam_auth.sign_request(url, body, headers)
    except Exception as e:
        return {
            "jsonrpc": "2.0",
            "id": payload.get("id"),
            "error": {"code": -32000, "message": f"SigV4 signing failed: {e}"},
        }, session_id

    req = urllib.request.Request(url, data=body, headers=signed_headers, method="POST")
    return _do_http(req, payload, session_id)


def send_request_cognito(
    url: str,
    payload: dict[str, Any],
    token: str,
    session_id: str = "",
) -> tuple[dict[str, Any], str]:
    """Send a Bearer-token authenticated request."""
    body = json.dumps(payload).encode("utf-8")

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "Authorization": f"Bearer {token}",
    }
    if session_id:
        headers["Mcp-Session-Id"] = session_id

    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    return _do_http(req, payload, session_id)


def _do_http(
    req: urllib.request.Request,
    payload: dict[str, Any],
    session_id: str,
) -> tuple[dict[str, Any], str]:
    """Execute HTTP request and parse SSE/JSON response."""
    # Containment (B310): only permit HTTPS; reject file:/custom schemes so a
    # crafted runtime URL cannot read local files via urlopen.
    if not req.get_full_url().lower().startswith("https://"):
        raise ValueError(f"Refusing non-HTTPS runtime URL: {req.get_full_url()}")
    try:
        # scheme validated to be https above
        with urllib.request.urlopen(req, timeout=120) as resp:  # nosec B310
            raw = resp.read().decode("utf-8")
            new_session_id = resp.headers.get("Mcp-Session-Id", session_id)
    except urllib.error.HTTPError as e:
        error_body = e.read().decode("utf-8") if e.fp else ""
        return {
            "jsonrpc": "2.0",
            "id": payload.get("id"),
            "error": {
                "code": -32000,
                "message": f"HTTP {e.code}: {e.reason}",
                "data": error_body[:500],
            },
        }, session_id
    except Exception as e:
        return {
            "jsonrpc": "2.0",
            "id": payload.get("id"),
            "error": {"code": -32000, "message": str(e)},
        }, session_id

    # Parse SSE format (data: {...}\n) or plain JSON
    parsed_response = None
    for line in raw.splitlines():
        stripped = line.strip()
        if stripped.startswith("data: "):
            json_str = stripped[6:]
            try:
                parsed_response = json.loads(json_str)
            except json.JSONDecodeError:
                continue
        elif stripped.startswith("{"):
            try:
                parsed_response = json.loads(stripped)
            except json.JSONDecodeError:
                continue

    if parsed_response is None:
        parsed_response = {
            "jsonrpc": "2.0",
            "id": payload.get("id"),
            "error": {"code": -32000, "message": f"Unparseable response: {raw[:200]}"},
        }

    return parsed_response, new_session_id


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main():
    """Run the stdio-to-Streamable-HTTP MCP bridge."""
    auth_mode = os.environ.get("MDAA_AUTH_MODE", "iam").lower()
    endpoint = EndpointResolver()

    # Resolve endpoint eagerly to surface config errors at startup
    try:
        url = endpoint.get_url()
    except Exception as e:
        err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32000, "message": str(e)}}
        sys.stdout.write(json.dumps(err) + "\n")
        sys.stdout.flush()
        sys.exit(1)

    # Initialize auth
    iam_auth = None
    cognito_auth = None

    if auth_mode == "cognito":
        cognito_auth = CognitoAuthManager()
        sys.stderr.write(f"[mdaa-connector] Auth: Cognito | Endpoint: {url[:80]}...\n")
    else:
        iam_auth = IAMAuthManager()
        sys.stderr.write(f"[mdaa-connector] Auth: IAM SigV4 | Endpoint: {url[:80]}...\n")

    sys.stderr.flush()

    session_id = ""

    # Main loop: read JSON-RPC from stdin, forward to HTTP, write response to stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue

        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error"},
            }
            sys.stdout.write(json.dumps(err) + "\n")
            sys.stdout.flush()
            continue

        # Forward to remote server with appropriate auth
        if auth_mode == "cognito":
            try:
                token = cognito_auth.get_token()
            except Exception as e:
                err = {
                    "jsonrpc": "2.0",
                    "id": request.get("id"),
                    "error": {"code": -32000, "message": f"Auth failed: {e}"},
                }
                sys.stdout.write(json.dumps(err) + "\n")
                sys.stdout.flush()
                continue
            response, session_id = send_request_cognito(url, request, token, session_id)
        else:
            response, session_id = send_request_iam(url, request, iam_auth, session_id)

        # Notifications (no "id") don't expect a response back to the client.
        # Only write back if there's an id (it's a request, not a notification).
        if "id" in request:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
