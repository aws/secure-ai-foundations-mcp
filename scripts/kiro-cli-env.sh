#!/bin/bash
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

# Source this file: source kiro-cli-env.sh

REGION="${REGION:?Set REGION env var (e.g. us-east-1)}"
ORG_NAME="${ORG_NAME:?Set ORG_NAME env var}"
USER="${USER:?Set USER env var (e.g. testuser)}"
PASSWORD="${PASSWORD:?Set PASSWORD env var}"

# Resolve runtime ARN from SSM
RUNTIME_ARN=$(aws ssm get-parameter \
  --name "/${ORG_NAME}/mdaa/mcp-server/agentruntime/${ORG_NAME}-mdaa-mcp-server/arn" \
  --query 'Parameter.Value' --output text --region "${REGION}")

# Pass the SSM-sourced value through the environment rather than
# interpolating it into `python3 -c` source — a single quote in the value
# would otherwise end the string literal and run the remainder as Python in
# this shell, which holds the Cognito password and the operator's AWS
# credentials. The embedded script also validates the value looks like an
# ARN before encoding it.
ENCODED_ARN=$(RUNTIME_ARN="${RUNTIME_ARN}" python3 -c "
import os
import re
import sys
import urllib.parse

runtime_arn = os.environ['RUNTIME_ARN']
if not re.match(r'^arn:[A-Za-z0-9_-]+:[A-Za-z0-9_-]+:[A-Za-z0-9_-]*:[0-9]*:.+$', runtime_arn):
    sys.stderr.write(f'Resolved value does not look like an ARN: {runtime_arn!r}\n')
    sys.exit(1)
print(urllib.parse.quote(runtime_arn, safe=''))
")

# Resolve Cognito client
USER_POOL_ID=$(aws cognito-idp list-user-pools \
  --max-results 20 --region "${REGION}" \
  --query "UserPools[?Name=='${ORG_NAME}-pool'].Id" --output text)

CLIENT_ID=$(aws cognito-idp list-user-pool-clients \
  --user-pool-id "${USER_POOL_ID}" --region "${REGION}" \
  --query 'UserPoolClients[0].ClientId' --output text)

# Get a fresh JWT token. `--cli-input-json` must receive the request
# on stdin (file:///dev/stdin), not as a CLI argument — an argv element is
# visible to other local users on this host via /proc/<pid>/cmdline or `ps`,
# and that would expose PASSWORD. The JSON itself is built with python's
# json module (not printf/string interpolation) so embedded quotes in the
# password cannot break out of the JSON structure.
AUTH_PARAMS_JSON=$(MDAA_COGNITO_USERNAME="${USER}" MDAA_COGNITO_PASSWORD="${PASSWORD}" MDAA_COGNITO_CLIENT_ID="${CLIENT_ID}" python3 -c "
import json
import os

print(json.dumps({
    'ClientId': os.environ['MDAA_COGNITO_CLIENT_ID'],
    'AuthFlow': 'USER_PASSWORD_AUTH',
    'AuthParameters': {
        'USERNAME': os.environ['MDAA_COGNITO_USERNAME'],
        'PASSWORD': os.environ['MDAA_COGNITO_PASSWORD'],
    },
}))
")

export MDAA_JWT_TOKEN=$(printf '%s' "${AUTH_PARAMS_JSON}" | aws cognito-idp initiate-auth \
  --region "${REGION}" \
  --cli-input-json file:///dev/stdin \
  --query 'AuthenticationResult.IdToken' --output text)
unset AUTH_PARAMS_JSON

# Build full endpoint URL
export MDAA_ENDPOINT_URL="https://bedrock-agentcore.${REGION}.amazonaws.com/runtimes/${ENCODED_ARN}/invocations?qualifier=DEFAULT"

echo "✓ Secure AI Foundations env vars set (token expires in 1 hour)"
