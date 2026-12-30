# Secure AI Foundations MCP Server

An intelligent [Model Context Protocol (MCP)](https://spec.modelcontextprotocol.io/) server that provides AI-powered assistance for [Secure AI Foundations (Formerly MDAA)](https://github.com/aws/secure-ai-foundations) configuration generation, validation, and deployment.

## Overview

The Secure AI Foundations MCP helps technical teams with:

- **Natural Language Requirements Analysis** — Convert business requirements into technical specifications
- **Intelligent Starter Kit Recommendations** — Smart recommendations based on your specific needs
- **Automated Configuration Generation** — Generate complete, validated Secure AI Foundations configurations
- **Schema Search & Discovery** — Explore Secure AI Foundations module capabilities by keyword, property, field type, or placeholder
- **Knowledge Base Integration** — Real-time access to Secure AI Foundations repository data and documentation

## Architecture & Use Case

This MCP server is a **tool that accelerates the use of an open-source solution, Secure AI Foundations (Formerly MDAA)** through
configuration development and troubleshooting — **run inside a customer's own AWS account and local
environment, not offered as a hosted, multi-tenant service.**

**How it runs:**

- **Primary mode — stdio (local):** The server is launched by a compatible MCP client/IDE (Kiro,
  Claude Desktop, Cursor, Claude Code) as a local subprocess and communicates over stdio. In this
  mode there is **no network listener** and nothing to authenticate remotely — the trust boundary is
  the user's own machine, exactly as with any local CLI tool.
- **Optional HTTP mode (loopback):** For local development/testing the server can run over
  `http`/`streamable-http`, but it binds to **loopback (`127.0.0.1`) only** by default. It **refuses
  to bind a routable interface** (e.g. `0.0.0.0`) unless explicitly opted in with
  `--allow-non-local-http`, because it performs no application-layer authentication of its own.
- **Optional managed deployment — AWS AgentCore Runtime:** For team use the container can be deployed
  to AWS Bedrock AgentCore Runtime **within the customer's account**. The shipped runtime config
  (`infra/mdaa-mcp-runtime.yaml`) configures AgentCore to enforce caller authentication via a
  **Cognito JWT authorizer**, plus network isolation at the platform layer in front of the container;
  the container binds `0.0.0.0` only inside that isolated, platform-authenticated runtime. See
  [infra/README.md](infra/README.md).

**Identity & AWS access:** All AWS calls (Amazon Bedrock for requirements analysis) use the
**caller's own AWS credentials** from the local environment (or the account's IAM role under
AgentCore) via SigV4. The server does not store or broker credentials.

**External network calls:** On first run in stdio/local mode the server fetches the public
[Secure AI Foundations repository](https://github.com/aws/secure-ai-foundations) from GitHub and caches
it locally; use `--repo-location` to point at a local checkout and skip this entirely. The published
container image **bakes the Secure AI Foundations repository in at build time**, so the runtime needs **no internet
egress**. The only other outbound calls are to **Amazon Bedrock** using the caller's credentials.

See [Security & Privacy](#security--privacy) for the full posture.

![Secure AI Foundations MCP Server architecture](docs/secure-ai-foundations-mcp-architecture.png)

For trust boundaries, protocols, authentication and data flow, see
[System Design & Architecture](docs/system-design-architecture.md). The configuration generation
flow is in [docs/secure-ai-foundations-mcp-config-flow.drawio](docs/secure-ai-foundations-mcp-config-flow.drawio)
(open it with [diagrams.net](https://app.diagrams.net)).

## Quick Start

### Prerequisites

- Python 3.12+
- [uv package manager](https://docs.astral.sh/uv/getting-started/installation/)
- AWS CLI configured with credentials
- Access to [AWS Bedrock](https://aws.amazon.com/bedrock/) models
- Docker (optional, for containerized deployment)

### Installation

```bash
# Clone the repository
git clone https://github.com/aws/secure-ai-foundations-mcp.git
cd secure-ai-foundations-mcp

# Ensure we are using the correct version of Python interpreter
uv venv --python 3.12

# To activate the virtual environment in your current shell perform this command
# Recommend setting this up to be automatic in your IDE (VSC or Pycharm)
source .venv/bin/activate

# Install dependencies using uv
uv sync
```

### Configure the MCP Server in your local machine

**One-line install (recommended):**

```json
{
  "mcpServers": {
    "secure-ai-foundations-mcp": {
      "command": "/path/to/secure-ai-foundations-mcp/.venv/bin/python",
      "args": [
        "/path/to/secure-ai-foundations-mcp/scripts/run_config_generator_server.py"
      ],
      "env": {
        "AWS_REGION": "us-east-1",
        "MDAA_LOG_DIR": "/tmp/mdaa-logs",
        "FASTMCP_LOG_LEVEL": "ERROR"
      },
      "autoApprove": [
        "get_starter_kit_requirements",
        "list_modules_tool",
        "get_schema_tool",
        "recommend_module_tool",
        "check_config_completeness_tool"
      ]
    }
  }
}
```

`autoApprove` is intentionally limited to read-only, deterministic tools. Tools that call
Bedrock (`analyze_requirements_tool`, `get_recommended_starter_kits`), spawn a subprocess
(`validate_config_tool`, which can run `npx @aws-mdaa/cli synth`), or return upstream
third-party content verbatim (`get_starter_kit_details_tool`) are left out so the client
still prompts for per-call confirmation before they run.

The server automatically downloads the Secure AI Foundations repository from GitHub on first startup and caches it in `.cache/`. To use a local repository instead, add `"--repo-location", "/path/to/secure-ai-foundations"` to the `args` array.

### Docker Deployment

```bash
# Build the image
docker build -t secure-ai-foundations-mcp .

# Create output directory for generated configurations
mkdir -p generated_config

# Run the container. The MDAA_* variables let the server accept Docker's port
# forward; keep the 127.0.0.1 prefix so other hosts can't reach it. Containers on
# the same Docker network still can, and the server has no authentication.
docker run -it --rm \
  -p 127.0.0.1:8000:8000 \
  -e MDAA_HTTP_HOST=0.0.0.0 \
  -e MDAA_ALLOW_NON_LOCAL_HTTP=true \
  -e AWS_REGION=us-east-1 \
  -v "$HOME/.aws:/root/.aws:ro" \
  -v "$(pwd)/generated_config:/app/generated_config" \
  secure-ai-foundations-mcp

# Verify the server is running (expect HTTP 400: a plain GET has no MCP session)
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8000/mcp

# For full interactive testing, use the MCP Inspector:
# npx @modelcontextprotocol/inspector
# Then connect to http://localhost:8000/mcp with "Streamable HTTP" transport,
# click "Initialize", then go to "Tools" tab and click "List Tools"
```

To configure Kiro CLI for Docker, run the setup script:

```bash
./scripts/setup_docker_mcp.sh
```

Or manually add this to `~/.kiro/settings/mcp.json`:

```json
{
  "mcpServers": {
    "secure-ai-foundations-mcp": {
      "url": "http://localhost:8000/mcp",
      "transport": "http",
      "disabled": false,
      "autoApprove": [
        "get_starter_kit_requirements",
        "list_modules_tool",
        "get_schema_tool",
        "recommend_module_tool",
        "check_config_completeness_tool"
      ]
    }
  }
}
```

### Deploy to AWS & Connect from Any IDE

For team/production use, deploy the MCP server to AWS Bedrock AgentCore Runtime and connect from Claude Code, Kiro, or Cursor — no local server needed.

See **[infra/README.md](infra/README.md)** for the full guide (deploy + connect).

## Usage

### Transport Modes

| Mode | Use Case | Command |
|------|----------|---------|
| `stdio` | MCP clients (Kiro, Claude Desktop) — default | `python scripts/run_config_generator_server.py` |
| `streamable-http` | Production, AgentCore, testing (recommended) | `python scripts/run_config_generator_server.py --mode streamable-http --port 8000` |
| `http` | Standard HTTP request-response (no streaming) | `python scripts/run_config_generator_server.py --mode http --port 8000` |

### Stateful vs Stateless Mode

For HTTP modes, you can control session management:

- **Stateless (default)**: Simple request-response, no session management. Best for local testing with curl.
- **Stateful (`--stateful` flag)**: Maintains session state for multi-turn interactions. Required for AgentCore deployment with elicitation workflows.

```bash
# Stdio mode (default)
python scripts/run_config_generator_server.py

# HTTP mode - stateless (for local curl testing)
python scripts/run_config_generator_server.py --mode http --port 8000

# HTTP mode - stateful (for AgentCore deployment with multi-turn interactions)
python scripts/run_config_generator_server.py --mode http --port 8000 --stateful

# Streamable HTTP mode - stateful (recommended for AgentCore)
python scripts/run_config_generator_server.py --mode streamable-http --port 8000 --stateful

# With a local secure-ai-foundations repository (skips GitHub download)
python scripts/run_config_generator_server.py --repo-location /path/to/secure-ai-foundations

# Debug with MCP Inspector
npx @modelcontextprotocol/inspector python scripts/run_config_generator_server.py
```

The server automatically downloads the Secure AI Foundations repository from GitHub on first startup and caches it locally.

### Testing with curl

For local testing in stateless mode, you can use curl to interact with the MCP server:

```bash
# Start server in stateless mode (no --stateful flag)
python scripts/run_config_generator_server.py --mode http --port 8000

# List all available tools
curl -s -X POST http://localhost:8000/mcp \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc": "2.0", "method": "tools/list", "id": 1}' \
  | grep '^data:' | sed 's/^data: //' | jq -r '.result.tools[] | .name'

# Response example
analyze_requirements_tool
get_recommended_starter_kits
get_starter_kit_requirements
get_starter_kit_details_tool
list_modules_tool
get_schema_tool
recommend_module_tool
generate_config_tool
generate_custom_config_tool
add_module_to_config_tool
remove_module_from_config_tool
check_config_completeness_tool
validate_config_tool
diagnose_config_tool

# Call a specific tool (example: analyze_requirements_tool)
curl -s -X POST http://localhost:8000/mcp \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{
    "jsonrpc": "2.0",
    "method": "tools/call",
    "params": {
      "name": "analyze_requirements_tool",
      "arguments": {
        "requirements": "I need a data lake for analytics"
      }
    },
    "id": 2
  }' | grep '^data:' | sed 's/^data: //' | jq .
```

**Note**: The server responds with Server-Sent Events (SSE) format. Use `grep '^data:'` to extract the JSON payload.

### Available MCP Tools

**Requirements → starter kit path:**

| Tool | Description |
|------|-------------|
| `analyze_requirements_tool` | Parse natural-language requirements into structured components |
| `get_recommended_starter_kits` | Starter kit recommendations with confidence scoring |
| `get_starter_kit_details_tool` | Full details for a specific starter kit |
| `get_starter_kit_requirements` | Required parameters (VPC, subnet, org, etc.) for a kit |

**Module discovery:**

| Tool | Description |
|------|-------------|
| `list_modules_tool` | Enumerate modules, optionally filtered by capability keyword |
| `get_schema_tool` | Normalized schema for one module (fields, types, placeholders) |
| `recommend_module_tool` | Ranked single-best module match for a freeform requirement |

**Config generation:**

| Tool | Description |
|------|-------------|
| `generate_config_tool` | Generate Secure AI Foundations configuration from a starter kit |
| `generate_custom_config_tool` | Build a custom mdaa.yaml from a module list |

**Config editing & checks:**

| Tool | Description |
|------|-------------|
| `add_module_to_config_tool` | Add a module (with deps) to an existing mdaa.yaml |
| `remove_module_from_config_tool` | Remove a module (refuses if dependents remain) |
| `check_config_completeness_tool` | Static pre-deploy check: missing fields + unresolved placeholders |
| `validate_config_tool` | Binary validation via Secure AI Foundations CLI synth |
| `diagnose_config_tool` | Structured error findings when synth fails |

### Example Workflow

```
# 1. Analyze requirements
"Analyze these requirements: We need a data platform for financial reporting with strict compliance controls"

# 2. Get starter kit recommendations
"Recommend starter kits for a business intelligence platform with self-service analytics"

# 3. Generate configuration
"Generate configuration for 'Basic Datalake' with organization 'acme-corp' in dev environment"

# 4. Validate
"Validate the generated configuration"
```

## Configuration

### Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `AWS_REGION` | Yes | — | AWS region for Bedrock access |
| `MDAA_LLM_MODEL` | No | `us.anthropic.claude-sonnet-5` | Primary Bedrock model |
| `MDAA_USE_LLM_ANALYZER` | No | `true` | Use LLM for requirements analysis |
| `FASTMCP_LOG_LEVEL` | No | `ERROR` | Log level (DEBUG, INFO, WARNING, ERROR) |
| `MDAA_LOG_DIR` | No | stderr | Directory for log files |

Create a `.env` file for local development (see `.env.example`):

```bash
AWS_REGION=us-east-1
FASTMCP_LOG_LEVEL=INFO
```

### GitHub Access

**No GitHub token is required.** The [Secure AI Foundations repository](https://github.com/aws/secure-ai-foundations)
is public, and the Docker image bakes it in at build time, so the deployed runtime makes
no GitHub calls at all. On first run in local/stdio mode the server fetches the public repo
anonymously (GitHub's unauthenticated API allows 60 requests/hour per IP; a fetch is ~2
requests, then cached under `.cache/`). If you ever hit that rate limit — e.g. many first-run
fetches from a shared IP — use a local checkout instead of fetching:

```bash
python scripts/run_config_generator_server.py --repo-location /path/to/secure-ai-foundations
```

### Repository Cache

The server caches the Secure AI Foundations repository and registry data locally:

```
.cache/mdaa_repo/       # Cloned Secure AI Foundations repository
.cache/registry_data/   # Generated module index, schemas, capability mappings
```

To force a fresh download:

```bash
rm -rf .cache
# Restart the MCP server to trigger re-download
```

## Performance

| Metric | Value |
|--------|-------|
| Startup time | 2–5 seconds |
| Memory usage | ~100 MB |
| First request | < 5 seconds |

## Troubleshooting

### Server fails to start
- Verify AWS credentials are configured (`aws sts get-caller-identity`)
- Check `AWS_REGION` environment variable is set
- Ensure Python 3.12+

### Model access errors
- Verify Bedrock model access in your AWS region
- Check IAM permissions for Bedrock

### Empty results or "no starter kits found"

1. Check if the repository was fetched:
   ```bash
   ls -la .cache/mdaa_repo/packages/starter-kits
   ```

2. Check if registry files were generated:
   ```bash
   ls -la .cache/registry_data/
   ```

3. Force refresh:
   ```bash
   rm -rf .cache
   # Restart the MCP server
   ```

4. Check logs:
   ```bash
   # If MDAA_LOG_DIR is set:
   tail -f /tmp/mdaa-logs/*.log
   ```

### Server not reflecting code changes
- Restart the MCP server after pulling updates
- Clear the cache if behavior seems stale
- Verify the MCP config points to the correct Python executable and script path

## Documentation

- [DEVELOPMENT.md](DEVELOPMENT.md) — Development setup, testing, debugging
- [DEPLOYMENT.md](DEPLOYMENT.md) — Production deployment, Docker, Kubernetes, AgentCore
- [CONTRIBUTING.md](CONTRIBUTING.md) — How to contribute

## Security & Privacy

**Deployment model.** This server is designed to run **in the customer's own environment** — locally
over stdio, or in the customer's AWS account via AgentCore Runtime. It is **not** a hosted,
multi-tenant service. See [Architecture & Use Case](#architecture--use-case).

**Authentication.**

- **stdio (default):** No network listener exists; the trust boundary is the local machine. This is
  the recommended mode for IDE/CLI use.
- **HTTP / streamable-http:** Binds to **loopback (`127.0.0.1`) only** by default. The server performs
  no application-layer authentication and will **refuse to start** on a non-loopback interface unless
  `--allow-non-local-http` is passed. That opt-in is intended solely for isolated,
  platform-authenticated runtimes.
- **AgentCore Runtime:** Caller authentication (the shipped runtime config configures a
  **Cognito JWT authorizer**, `infra/mdaa-mcp-runtime.yaml`) and network isolation are enforced by
  the AgentCore platform in front of the container. This is the enforced control for any networked
  deployment.

**AWS credentials & least privilege.** AWS operations use the caller's own credentials (locally) or
the account's IAM role (under AgentCore) via SigV4 — the server never stores or brokers credentials.
Scope the role to the minimum required (Amazon Bedrock invoke for the configured model). Prefer
temporary credentials (IAM Identity Center / role assumption) over long-lived access keys. When using
Docker locally, mount `~/.aws` read-only rather than passing keys as environment variables.

**External network calls.** In local mode the server fetches the public Secure AI Foundations repository from GitHub on
first run and caches it (`--repo-location` skips this); the container image bakes the repo in at build
time and needs no runtime internet egress. The only other outbound calls are to Amazon Bedrock using
the caller's credentials.

**Data handling / privacy.** Requirements text you provide and Secure AI Foundations repository/schema content are sent
to your configured Amazon Bedrock model to analyze requirements and assist configuration. Generated
configurations are written locally (`generated_config/`). You are responsible for understanding your
AI/model provider's data-handling practices and for ensuring use complies with your organization's
security and privacy requirements — particularly when requirements text or configurations contain
sensitive information.

**Reporting security issues.** See
[CONTRIBUTING.md](CONTRIBUTING.md#security-issue-notifications).

## License

This project is licensed under the Apache License 2.0. See the [LICENSE](LICENSE) file for details.

## Acknowledgments

Built with:
- [FastMCP](https://github.com/jlowin/fastmcp) — MCP server framework
- [Strands Agents](https://strandsagents.com/) — Agentic AI framework
- [AWS Bedrock](https://aws.amazon.com/bedrock/) — LLM platform
- [Secure AI Foundations](https://github.com/aws/secure-ai-foundations) (Formerly MDAA) — the open-source framework this server generates configurations for
