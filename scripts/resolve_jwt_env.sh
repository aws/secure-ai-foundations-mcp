#!/usr/bin/env bash
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
#
# Print MDAA_JWT_ISSUER / MDAA_JWT_JWKS_URL / MDAA_JWT_AUDIENCE for the
# managed Cognito pool (`<organization>-pool`) so the rate limiter can key
# on the verified JWT subject. Prints empty values (IP-only limiting) when the
# pool does not exist yet, e.g. on the first deploy; re-run `make deploy` after.
set -euo pipefail

MODE="env"
if [ "${1:-}" = "--context" ]; then MODE="context"; shift; fi
ORG="${1:-mdaa-mcp-org}"
REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-$(aws configure get region 2>/dev/null || true)}}"

pool_id=""
client_id=""
if [ -n "$REGION" ]; then
  pool_id="$(aws cognito-idp list-user-pools --max-results 60 --region "$REGION" \
    --query "UserPools[?contains(Name, '${ORG}')].Id | [0]" --output text 2>/dev/null || true)"
  [ "$pool_id" = "None" ] && pool_id=""
  if [ -n "$pool_id" ]; then
    client_id="$(aws cognito-idp list-user-pool-clients --user-pool-id "$pool_id" --region "$REGION" \
      --query "UserPoolClients[0].ClientId" --output text 2>/dev/null || true)"
    [ "$client_id" = "None" ] && client_id=""
  fi
fi

issuer=""
jwks=""
if [ -n "$pool_id" ] && [ -n "$client_id" ]; then
  issuer="https://cognito-idp.${REGION}.amazonaws.com/${pool_id}"
  jwks="${issuer}/.well-known/jwks.json"
else
  client_id=""
fi

if [ "$MODE" = "context" ]; then
  printf '  jwt_issuer: "%s"\n  jwt_jwks_url: "%s"\n  jwt_audience: "%s"\n' "$issuer" "$jwks" "$client_id"
else
  printf 'MDAA_JWT_ISSUER=%s\nMDAA_JWT_JWKS_URL=%s\nMDAA_JWT_AUDIENCE=%s\n' "$issuer" "$jwks" "$client_id"
fi
