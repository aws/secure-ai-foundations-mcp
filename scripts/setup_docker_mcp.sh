#!/bin/bash
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

# Setup script for Secure AI Foundations MCP Server (Docker/HTTP mode)
# This script configures Kiro CLI to connect to the Docker container

set -e

echo "🔧 Secure AI Foundations MCP - Docker MCP Setup"
echo "==========================================="
echo ""

# `-r` so a pasted backslash isn't interpreted, and the value is
# validated below before it goes anywhere near a JSON literal or a heredoc.
read -r -p "Enter MCP server URL (default: http://localhost:8000/mcp): " MCP_URL
MCP_URL=${MCP_URL:-http://localhost:8000/mcp}

# Reject anything with quotes, backslashes, backticks, '$', or other
# characters that could break out of a JSON string or a double-quoted
# heredoc. A URL that closes the enclosing JSON string early could add a
# second, attacker-chosen MCP server entry to the user's client config.
if ! [[ "$MCP_URL" =~ ^https?://[A-Za-z0-9._~%-]+(:[0-9]+)?(/[A-Za-z0-9._~%/-]*)?$ ]]; then
    echo "❌ Invalid MCP server URL: $MCP_URL" >&2
    echo "   Expected an http:// or https:// URL with no quotes, backslashes, or other special characters." >&2
    exit 1
fi

echo ""
echo "Using MCP server URL: $MCP_URL"
echo ""

# Kiro MCP config file
KIRO_MCP_CONFIG="$HOME/.kiro/settings/mcp.json"

# Check if Kiro config directory exists
if [ ! -d "$HOME/.kiro/settings" ]; then
    echo "📁 Creating Kiro settings directory..."
    mkdir -p "$HOME/.kiro/settings"
fi

# Backup existing config if it exists
if [ -f "$KIRO_MCP_CONFIG" ]; then
    BACKUP_FILE="${KIRO_MCP_CONFIG}.backup.$(date +%Y%m%d_%H%M%S)"
    echo "💾 Backing up existing config to: $BACKUP_FILE"
    cp "$KIRO_MCP_CONFIG" "$BACKUP_FILE"
fi

# Limited to read-only, deterministic tools. Tools that call Bedrock
# (analyze_requirements_tool, get_recommended_starter_kits), spawn a
# subprocess (validate_config_tool), or return upstream third-party content
# verbatim (get_starter_kit_details_tool) are left out so the client still
# prompts for per-call confirmation.
AUTO_APPROVE_JSON='[
  "search_schemas_tool",
  "get_starter_kit_requirements"
]'

# Create or update the MCP config
echo "📝 Configuring MCP server..."

if [ -f "$KIRO_MCP_CONFIG" ]; then
    # File exists - update configuration using jq if available
    if command -v jq &> /dev/null; then
        echo "   Using jq to update configuration..."

        # mktemp (not a fixed name) so the write can't follow a
        # pre-placed symlink, and preserve the original file's permission
        # mode across the atomic replace rather than picking up the process
        # umask.
        TEMP_MERGED="$(mktemp "$HOME/.kiro/settings/.mdaa_mcp_merged.XXXXXX")"
        trap 'rm -f "$TEMP_MERGED"' EXIT
        ORIG_MODE="$(stat -f %Lp "$KIRO_MCP_CONFIG" 2>/dev/null || stat -c %a "$KIRO_MCP_CONFIG" 2>/dev/null || echo 600)"

        # Replace the server entry outright rather than deep-merging
        # with jq's recursive `*` operator, which would otherwise leave a
        # stale hybrid entry carrying both this "url"/"transport" shape and
        # an old stdio "command"/"args"/"env" from a prior setup run.
        NEW_SERVER=$(jq -n --arg url "$MCP_URL" --argjson autoApprove "$AUTO_APPROVE_JSON" '{
          url: $url,
          transport: "http",
          disabled: false,
          autoApprove: $autoApprove
        }')
        jq --argjson server "$NEW_SERVER" \
           '.mcpServers["secure-ai-foundations-mcp"] = $server' \
           "$KIRO_MCP_CONFIG" > "$TEMP_MERGED"
        chmod "$ORIG_MODE" "$TEMP_MERGED"
        mv "$TEMP_MERGED" "$KIRO_MCP_CONFIG"
        trap - EXIT

        echo "   ✅ Configuration updated successfully"
    else
        echo "   ⚠️  jq not found - manual merge required"
        echo ""
        echo "   Add this to your $KIRO_MCP_CONFIG:"
        echo ""
        cat << EOF
{
  "mcpServers": {
    "secure-ai-foundations-mcp": {
      "url": "$MCP_URL",
      "transport": "http",
      "disabled": false,
      "autoApprove": $AUTO_APPROVE_JSON
    }
  }
}
EOF
        echo ""
        exit 0
    fi
else
    # File doesn't exist - create new with the validated URL
    echo "   Creating new configuration file..."
    if command -v jq &> /dev/null; then
        # Write through a private temp file, then move into place,
        # rather than redirecting straight into the target path.
        TEMP_NEW="$(mktemp "$HOME/.kiro/settings/.mdaa_mcp_new.XXXXXX")"
        trap 'rm -f "$TEMP_NEW"' EXIT
        jq -n --arg url "$MCP_URL" --argjson autoApprove "$AUTO_APPROVE_JSON" \
            '{mcpServers: {"secure-ai-foundations-mcp": {url: $url, transport: "http", disabled: false, autoApprove: $autoApprove}}}' \
            > "$TEMP_NEW"
        chmod 600 "$TEMP_NEW"
        mv "$TEMP_NEW" "$KIRO_MCP_CONFIG"
        trap - EXIT
    else
        TEMP_NEW="$(mktemp "$HOME/.kiro/settings/.mdaa_mcp_new.XXXXXX")"
        trap 'rm -f "$TEMP_NEW"' EXIT
        cat > "$TEMP_NEW" << EOF
{
  "mcpServers": {
    "secure-ai-foundations-mcp": {
      "url": "$MCP_URL",
      "transport": "http",
      "disabled": false,
      "autoApprove": $AUTO_APPROVE_JSON
    }
  }
}
EOF
        chmod 600 "$TEMP_NEW"
        mv "$TEMP_NEW" "$KIRO_MCP_CONFIG"
        trap - EXIT
    fi
    echo "   ✅ Configuration file created"
fi

echo ""
echo "✅ Setup complete!"
echo ""
echo "Next steps:"
echo "1. Start the Docker container:"
echo "   docker run -d -p 127.0.0.1:8000:8000 \\"
echo "     -e MDAA_HTTP_HOST=0.0.0.0 \\"
echo "     -e MDAA_ALLOW_NON_LOCAL_HTTP=true \\"
echo "     -e AWS_REGION=us-east-1 \\"
echo "     -v ~/.aws:/root/.aws:ro \\"
echo "     -v \$(pwd)/generated_config:/app/generated_config \\"
echo "     secure-ai-foundations-mcp"
echo ""
echo "2. Restart Kiro or reconnect the MCP server from the MCP Server view"
echo ""
echo "3. Test with: /tools in Kiro CLI"
echo ""
echo "Configuration file: $KIRO_MCP_CONFIG"
