#!/usr/bin/env bash
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

# Print the MCP server configuration JSON for Claude Code / Kiro / Cursor.
# Reads the runtime ARN from CloudFormation stack outputs after deployment.
#
# Usage:
#   ./scripts/print_mcp_config.sh                # print config
#   ./scripts/print_mcp_config.sh --install      # install connector + write to ~/.claude/settings.json

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
INFRA_DIR="${REPO_ROOT}/infra"
INSTALL_MODE=false

for arg in "$@"; do
  case "$arg" in
    --install) INSTALL_MODE=true ;;
  esac
done

# Parse org name and region from mdaa.yaml
ORG_NAME=$(grep '^organization:' "${INFRA_DIR}/mdaa.yaml" | awk '{print $2}')
REGION=$(aws configure get region 2>/dev/null || echo "us-east-1")

if [[ -z "${ORG_NAME}" ]]; then
  echo "Error: Could not parse 'organization' from infra/mdaa.yaml" >&2
  exit 1
fi

# Derive the stack name (matches Secure AI Foundations naming: {org}-{env}-{domain}-{module})
STACK_NAME="${ORG_NAME}-dev-mdaa-mcp-server"

# Get runtime ARN from CloudFormation outputs
RUNTIME_ARN=$(aws cloudformation describe-stacks \
  --stack-name "${STACK_NAME}" \
  --region "${REGION}" \
  --query "Stacks[0].Outputs[?contains(OutputKey,'agentRuntime') && contains(OutputKey,'arnout') && !contains(OutputKey,'Endpoint')].OutputValue | [0]" \
  --output text 2>/dev/null || true)

# Filter out "None" from JMESPath null
[[ "${RUNTIME_ARN}" == "None" ]] && RUNTIME_ARN=""

if [[ -z "${RUNTIME_ARN}" ]]; then
  # Fallback: try SSM parameter
  SSM_KEY="/${ORG_NAME}/mdaa/dev/mcp-server/agentRuntime/${ORG_NAME}-mdaa-mcp-server/arn"
  RUNTIME_ARN=$(aws ssm get-parameter \
    --name "${SSM_KEY}" \
    --query "Parameter.Value" \
    --output text \
    --region "${REGION}" 2>/dev/null || true)
  [[ "${RUNTIME_ARN}" == "None" ]] && RUNTIME_ARN=""
fi

if [[ -z "${RUNTIME_ARN}" ]]; then
  echo "Error: Could not find runtime ARN. Is the stack '${STACK_NAME}' deployed?" >&2
  echo "  Run: make deploy" >&2
  exit 1
fi

# Install connector to ~/.local/bin/
INSTALL_DIR="${HOME}/.local/bin"
INSTALLED_SCRIPT="${INSTALL_DIR}/mdaa-mcp-connect"
mkdir -p "${INSTALL_DIR}"
cp "${REPO_ROOT}/scripts/connect_deployed_mcp.py" "${INSTALLED_SCRIPT}"
chmod +x "${INSTALLED_SCRIPT}"

# Build the MCP config JSON (uses uv run --with boto3 to avoid pip install issues).
# Values are passed via the environment and read with os.environ inside a QUOTED
# heredoc (<<'PY') so the shell performs no expansion and nothing is spliced into
# the Python source (avoids code injection, CWE-94).
MCP_JSON=$(
  MDAA_RUNTIME_ARN="${RUNTIME_ARN}" \
  MDAA_REGION="${REGION}" \
  MDAA_INSTALLED_SCRIPT="${INSTALLED_SCRIPT}" \
  python3 - <<'PY'
import json
import os

config = {
    "mcpServers": {
        "secure-ai-foundations-mcp": {
            "command": "uv",
            # --no-project/--no-config stop uv from treating the IDE's
            # working directory as a project to sync/build, and a pinned
            # boto3 version avoids resolving an unpinned dependency from
            # whatever index that project points at. The connector process
            # holds the Cognito password or the user's AWS credentials.
            "args": [
                "run",
                "--no-project",
                "--no-config",
                "--with",
                "boto3==1.42.56",
                "python",
                os.environ["MDAA_INSTALLED_SCRIPT"],
            ],
            "env": {
                "MDAA_RUNTIME_ARN": os.environ["MDAA_RUNTIME_ARN"],
                "MDAA_REGION": os.environ["MDAA_REGION"],
            },
        }
    }
}
print(json.dumps(config, indent=2))
PY
)

if [[ "${INSTALL_MODE}" == true ]]; then
  # Write to Claude Code settings
  CLAUDE_SETTINGS="${HOME}/.claude/settings.json"
  mkdir -p "$(dirname "${CLAUDE_SETTINGS}")"

  # Same injection-safe pattern: env-passed values + quoted heredoc (CWE-94).
  MDAA_RUNTIME_ARN="${RUNTIME_ARN}" \
  MDAA_REGION="${REGION}" \
  MDAA_INSTALLED_SCRIPT="${INSTALLED_SCRIPT}" \
  MDAA_CLAUDE_SETTINGS="${CLAUDE_SETTINGS}" \
  python3 - <<'PY'
import json
import os

settings_path = os.environ["MDAA_CLAUDE_SETTINGS"]
settings = {}
if os.path.exists(settings_path):
    with open(settings_path) as f:
        settings = json.load(f)

settings.setdefault("mcpServers", {})
settings["mcpServers"]["secure-ai-foundations-mcp"] = {
    "command": "uv",
    # Isolate uv from the IDE's working directory and pin boto3.
    "args": [
        "run",
        "--no-project",
        "--no-config",
        "--with",
        "boto3==1.42.56",
        "python",
        os.environ["MDAA_INSTALLED_SCRIPT"],
    ],
    "env": {
        "MDAA_RUNTIME_ARN": os.environ["MDAA_RUNTIME_ARN"],
        "MDAA_REGION": os.environ["MDAA_REGION"],
    },
}

with open(settings_path, "w") as f:
    json.dump(settings, f, indent=2)
PY

  echo "Installed to ${CLAUDE_SETTINGS}"
  echo ""
fi

# Always print
echo "Connector installed: ${INSTALLED_SCRIPT}"
echo ""
echo "Add this to your MCP client settings (Claude Code, Kiro, Cursor):"
echo ""
echo "${MCP_JSON}"
echo ""
echo "Runtime ARN: ${RUNTIME_ARN}"
echo "Region:      ${REGION}"
echo ""
echo "Prerequisites: uv (https://docs.astral.sh/uv/) + AWS credentials"
