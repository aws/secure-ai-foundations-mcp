#!/usr/bin/env bash
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

# Quick setup script for Secure AI Foundations MCP Server.
# Adds the server to your user-level Kiro MCP config (~/.kiro/settings/mcp.json).
#
# Usage:
#   ./scripts/setup_mcp.sh              # Uses current directory
#   ./scripts/setup_mcp.sh /path/to/repo # Uses specified repo path
#
# Prerequisites:
#   - Python 3.12+ with uv installed
#   - Run 'uv sync' first to install dependencies
#   - AWS credentials configured (for Bedrock access)

set -euo pipefail

REPO_ROOT="${1:-$(cd "$(dirname "$0")/.." && pwd)}"
SCRIPT_PATH="${REPO_ROOT}/scripts/run_config_generator_server.py"
VENV_PYTHON="${REPO_ROOT}/.venv/bin/python"
CONFIG_PATH="${HOME}/.kiro/settings/mcp.json"

# Validate paths
if [[ ! -f "${SCRIPT_PATH}" ]]; then
  echo "❌ Server script not found: ${SCRIPT_PATH}"
  echo "   Are you running this from the secure-ai-foundations-mcp repo?"
  exit 1
fi

if [[ ! -f "${VENV_PYTHON}" ]]; then
  echo "⚠️  Virtual environment not found at ${VENV_PYTHON}"
  echo "   Running 'uv sync' to set up dependencies..."
  (cd "${REPO_ROOT}" && uv sync)
fi

# Create config directory if needed
mkdir -p "$(dirname "${CONFIG_PATH}")"

# Merge into the config (creating it if absent). Values are passed via the
# environment and read with os.environ inside a QUOTED heredoc (<<'PY'), so the
# shell performs no expansion and nothing is spliced into the Python source.
# This avoids code injection (CWE-94) if a path contains quotes/newlines.
MDAA_VENV_PYTHON="${VENV_PYTHON}" \
MDAA_SCRIPT_PATH="${SCRIPT_PATH}" \
MDAA_CONFIG_PATH="${CONFIG_PATH}" \
python3 - <<'PY'
import json
import os

config_path = os.environ["MDAA_CONFIG_PATH"]
# Default to a per-user log directory rather than the shared,
# world-creatable /tmp/mdaa-logs, where another local user could pre-create
# or read the directory under a permissive umask.
log_dir = os.path.join(os.path.expanduser("~"), ".local", "state", "mdaa-mcp", "logs")
server_entry = {
    "command": os.environ["MDAA_VENV_PYTHON"],
    "args": [os.environ["MDAA_SCRIPT_PATH"]],
    "env": {
        "AWS_REGION": "us-east-1",
        "MDAA_LOG_DIR": log_dir,
        "FASTMCP_LOG_LEVEL": "ERROR",
    },
    "disabled": False,
    # Limited to read-only, deterministic tools. Tools that call Bedrock
    # (analyze_requirements_tool, get_recommended_starter_kits), spawn a
    # subprocess (validate_config_tool), or return upstream third-party
    # content verbatim (get_starter_kit_details_tool) are left out so the
    # client still prompts for per-call confirmation.
    "autoApprove": [
        "get_starter_kit_requirements",
        "list_modules_tool",
        "get_schema_tool",
        "recommend_module_tool",
        "check_config_completeness_tool",
    ],
}

try:
    with open(config_path) as f:
        config = json.load(f)
    existed = True
except FileNotFoundError:
    config = {}
    existed = False

config.setdefault("mcpServers", {})
config["mcpServers"]["secure-ai-foundations-mcp"] = server_entry

with open(config_path, "w") as f:
    json.dump(config, f, indent=2)

print(f"✓ {'Updated existing' if existed else 'Created new'} config: {config_path}")
PY

echo ""
echo "✅ Secure AI Foundations MCP Server configured!"
echo ""
echo "   Python:  ${VENV_PYTHON}"
echo "   Script:  ${SCRIPT_PATH}"
echo "   Config:  ${CONFIG_PATH}"
echo ""
echo "Next steps:"
echo "  1. Restart Kiro (or reconnect MCP servers from the command palette)"
echo "  2. The server auto-downloads the Secure AI Foundations repo on first use (~5s)"
echo "  3. Try: 'I need a data lake with S3 and Athena'"
echo ""
echo "Available tools:"
echo "  • analyze_requirements_tool    - Parse requirements into components"
echo "  • get_recommended_starter_kits - Find matching starter kits"
echo "  • list_modules_tool            - Browse all Secure AI Foundations modules"
echo "  • get_schema_tool              - Get schema for any module"
echo "  • recommend_module_tool        - Find best module for a need"
echo "  • generate_config_tool         - Generate config from starter kit"
echo "  • generate_custom_config_tool  - Build custom config from modules"
echo "  • validate_config_tool         - Validate via CDK synth"
