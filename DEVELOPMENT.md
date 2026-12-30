# Development Guide

This guide covers development workflows, testing, debugging, and contributing to the Secure AI Foundations MCP Server.

## Table of Contents

- [Development Setup](#development-setup)
- [Project Structure](#project-structure)
- [Running Tests](#running-tests)
- [Running Locally](#running-locally)
- [Docker Development](#docker-development)
- [Contributing](#contributing)
- [Troubleshooting](#troubleshooting)

## Development Setup

### Prerequisites

- Python 3.10 or higher
- [uv package manager](https://docs.astral.sh/uv/getting-started/installation/)
- Git
- AWS CLI configured with credentials
- Access to AWS Bedrock models

### Initial Setup

1. Clone the repository:
```bash
git clone https://github.com/aws/secure-ai-foundations-mcp.git
cd secure-ai-foundations-mcp
```

2. Install dependencies:
```bash
uv sync
```

3. Set up pre-commit hooks (optional but recommended):
```bash
uv run pre-commit install
```

### Environment Variables

The server can be configured using environment variables:

```bash
# AWS Configuration
export AWS_REGION=us-east-1              # AWS region for Bedrock and other services
# AWS credentials should be configured via ~/.aws/credentials or IAM roles
# DO NOT export AWS_ACCESS_KEY_ID or AWS_SECRET_ACCESS_KEY in scripts

# GitHub Configuration (optional)
export GITHUB_TOKEN=ghp_xxxxx            # GitHub token for higher rate limits

# Logging Configuration
export FASTMCP_LOG_LEVEL=INFO            # FastMCP log level (DEBUG, INFO, WARNING, ERROR)
export MDAA_LOG_DIR=/path/to/logs        # Optional: redirect logs to files instead of stderr
```

Create a `.env` file for local development:

```bash
# .env
AWS_REGION=us-east-1
FASTMCP_LOG_LEVEL=INFO
```

The server will automatically load `.env` files using python-dotenv and download the Secure AI Foundations repository from GitHub.


## Project Structure

```
secure-ai-foundations-mcp/
├── app/                        # Runtime MCP server
│   ├── config_server.py       # Main MCP server implementation
│   ├── tools/                 # MCP tool implementations
│   │   ├── requirements.py    # Requirements analysis
│   │   ├── starter_kits.py    # Starter kit recommendations
│   │   ├── config_generator.py # Configuration generation
│   │   ├── config_validator.py # Configuration validation
│   │   └── starter_kit_details.py # Starter kit details
│   ├── validation/            # Schema and placeholder validation
│   │   └── placeholder_resolver.py
│   ├── utils/                 # Utilities
│   │   ├── logger.py
│   │   ├── helpers.py
│   │   └── requirements_analyzer.py
│   └── prompts/               # MCP prompt templates
│       ├── loader.py
│       ├── mdaa_assistant.md
│       └── get_started.md
├── ingestion/                 # Offline Secure AI Foundations repo parsing
│   ├── module_index.py        # Module discovery and indexing
│   ├── schema_manager.py      # Schema parsing and normalization
│   ├── capability_mapper.py   # Capability-to-module mapping
│   ├── placeholder_mapper.py  # Placeholder detection and mapping
│   ├── module_registry.py     # Module lookup and registry files
│   └── github_sync.py         # Upstream repository download
├── registry_data/             # Generated JSON artifacts
│   ├── module_index.json      # (generated at runtime)
│   ├── normalized_schemas.json # (generated at runtime)
│   ├── capability_mapping.json # (generated at runtime)
│   └── placeholder_mapping.json # (generated at runtime)
├── scripts/                   # Utility scripts
│   ├── run_config_generator_server.py # Server startup script
│   └── setup_config_generator_mcp.py  # MCP configuration setup
├── tests/                     # Test suite
│   ├── app/                   # Unit tests for app/, ingestion/ and scripts/
│   └── test_prompts/          # Prompt templates for manual testing
└── docs/                      # Additional documentation
```

## Running Tests

### Basic Test Commands

```bash
# Run all tests
pytest

# Run with verbose output
pytest -v

# Run specific test file
pytest tests/app/tools/test_config_generator.py

# Run specific test function
pytest tests/app/tools/test_config_generator.py::test_generate_config_invalid_organization

# Run tests matching a pattern
pytest -k "test_requirements"

# Stop on first failure
pytest -x

# Show local variables in tracebacks
pytest -l
```

### Coverage Reports

```bash
# Run with coverage
pytest --cov=app --cov=ingestion

# Generate HTML coverage report
pytest --cov=app --cov=ingestion --cov-report=html

# View coverage report
open htmlcov/index.html  # macOS
xdg-open htmlcov/index.html  # Linux
```

### Test Categories

```bash
# Run what CI runs
pytest -m "not integration"

# Run only the tests that need the Secure AI Foundations CLI and repository
pytest -m integration
```

### Continuous Testing

```bash
# Watch for changes and re-run tests
pytest-watch

# Or use pytest-xdist for parallel execution
pytest -n auto
```

## Running Locally

### Command-Line Interface

The server provides both argparse and click-based CLI interfaces:

```bash
# View all available options
python scripts/run_config_generator_server.py --help

# Or using the click interface directly
python -m app.config_server --help
```

Available options:
- `--mode`: Transport mode (stdio, http, streamable-http) - default: stdio
- `--port`: Port for HTTP modes - default: 8000
- `--repo-location`: Path to local Secure AI Foundations repository (optional, auto-downloads from GitHub)
- `--github-token`: GitHub token for higher rate limits (optional)
- `--is-local`: Run in local mode (disables remote features)

### Running the MCP Server

The server supports multiple transport modes for different use cases.

#### Transport Modes Overview

| Mode | Use Case | Port Required | Default |
|------|----------|---------------|---------|
| `stdio` | MCP clients (Kiro, Claude Desktop) | No | ✅ |
| `streamable-http` | Production, AgentCore, testing (recommended) | Yes | ❌ |
| `http` | Standard HTTP request-response (no streaming) | Yes | ❌ |

#### Stdio Mode (default, for MCP Clients)

Use stdio mode when integrating with MCP clients like Kiro or Claude Desktop. This is the default mode:

```bash
# Default mode (stdio)
python scripts/run_config_generator_server.py

# Explicitly specify stdio mode
python scripts/run_config_generator_server.py --mode stdio

# With local Secure AI Foundations repository (optional)
python scripts/run_config_generator_server.py --repo-location /path/to/secure-ai-foundations

# With environment variables
export AWS_REGION=us-east-1
python scripts/run_config_generator_server.py

# With debug logging
FASTMCP_LOG_LEVEL=DEBUG python scripts/run_config_generator_server.py
```

The server automatically downloads the Secure AI Foundations repository from GitHub if not found locally.

#### HTTP Mode (for Testing and Development)

Use HTTP or streamable-http mode for direct API access, testing, and development:

```bash
# Streamable HTTP mode (AgentCore compatible, recommended)
python scripts/run_config_generator_server.py --mode streamable-http --port 8000

# Standard HTTP mode (no streaming)
python scripts/run_config_generator_server.py --mode http --port 8000

# With local Secure AI Foundations repository (optional)
python scripts/run_config_generator_server.py \
  --mode streamable-http \
  --repo-location /path/to/secure-ai-foundations \
  --port 8000

# With custom port
python scripts/run_config_generator_server.py --mode streamable-http --port 8080

# With debug logging
FASTMCP_LOG_LEVEL=DEBUG python scripts/run_config_generator_server.py \
  --mode streamable-http \
  --port 8000
```

Test the HTTP server:

```bash
# List available tools (using MCP protocol)
curl -X POST http://localhost:8000/mcp \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc": "2.0", "method": "tools/list", "id": 1}'

# Call a tool
curl -X POST http://localhost:8000/mcp \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{
    "jsonrpc": "2.0",
    "method": "tools/call",
    "params": {
      "name": "analyze_requirements_tool",
      "arguments": {
        "requirements": "I need a data lake for customer analytics"
      }
    },
    "id": 2
  }'

# Automated test script
python scripts/test_http_mode.py --port 8000
```

**Note**: The MCP endpoint requires proper MCP protocol headers. Accessing `http://localhost:8000/mcp` in a browser returns HTTP 400 in stateful mode and 405 in stateless mode. Use the MCP Inspector or curl with proper headers for testing.

### Using MCP Inspector for Debugging

The MCP Inspector provides a web-based interface for testing and debugging MCP servers:

```bash
# Set required environment variables
export AWS_REGION=us-east-1

# Run the inspector with the config server
npx @modelcontextprotocol/inspector \
  uv run scripts/run_config_generator_server.py

# With custom timeout for long-running operations
AWS_REGION=us-east-1 MCP_SERVER_REQUEST_TIMEOUT=180000 npx @modelcontextprotocol/inspector \
  uv \
  --directory /path/to/secure-ai-foundations-mcp \
  run \
  scripts/run_config_generator_server.py \
  --repo-location \
  /path/to/secure-ai-foundations
```

The inspector provides:
- **Tool Testing**: Test individual MCP tools with custom inputs
- **Protocol Validation**: Verify MCP protocol compliance
- **Response Debugging**: Inspect server responses and error messages
- **Connection Testing**: Validate server startup and initialization
- **Schema Inspection**: View tool schemas and parameter requirements

For more details, see the [official MCP inspector documentation](https://modelcontextprotocol.io/docs/tools/inspector#python).

### AgentCore Runtime Compatibility

The server is configured for AWS AgentCore Runtime compatibility when running in HTTP modes:

**Key Features:**
- `stateless_http=False` enables stateful sessions for multi-turn interactions (elicitation)
- AgentCore Runtime provides session isolation via `Mcp-Session-Id` header
- Streamable HTTP transport (required by AWS AgentCore)

**Running for AgentCore:**

```bash
# Streamable HTTP mode (recommended for AgentCore)
python scripts/run_config_generator_server.py \
  --mode streamable-http \
  --port 8000

# HTTP mode also works (standard request-response, no streaming)
python scripts/run_config_generator_server.py \
  --mode http \
  --port 8000

# With environment configuration
export AWS_REGION=us-east-1
python scripts/run_config_generator_server.py --mode streamable-http --port 8000
```

**Deployment Considerations:**
- Binds to `127.0.0.1` by default; in a container, set `MDAA_HTTP_HOST=0.0.0.0` and `MDAA_ALLOW_NON_LOCAL_HTTP=true` and publish the port on `127.0.0.1` only
- Default port 8000, configurable via `--port`
- Supports environment-based configuration
- Automatically downloads Secure AI Foundations repository from GitHub
- Graceful degradation when repository unavailable

For more details, see [DEPLOYMENT.md](DEPLOYMENT.md).

### Testing with Kiro CLI

```bash
# Start Kiro CLI
kiro-cli chat

# List available tools
/tools

# Test a tool
analyze requirements: "I need a data lake for customer analytics"
```

### Manual Testing

```bash
# Test server startup with uv
uv run --directory . scripts/run_config_generator_server.py --help

# Or with python
python scripts/run_config_generator_server.py --help

# Test configuration setup
python scripts/setup_config_generator_mcp.py

# Validate imports
python -c "from app.config_server import main; print('✓ Imports successful')"
```

## Docker Development

### Building the Image

```bash
# Build the Docker image
docker build -t secure-ai-foundations-mcp .

# Build with specific tag
docker build -t secure-ai-foundations-mcp:dev .

# Build with no cache
docker build --no-cache -t secure-ai-foundations-mcp .
```

### Running the Container

```bash
# Run with environment variables
docker run -p 127.0.0.1:8000:8000 \
  -e MDAA_HTTP_HOST=0.0.0.0 \
  -e MDAA_ALLOW_NON_LOCAL_HTTP=true \
  -e AWS_REGION=us-east-1 \
  -v ~/.aws:/root/.aws:ro \
  -v $(pwd)/outputs:/app/outputs \
  secure-ai-foundations-mcp

# Run with .env file
docker run -p 127.0.0.1:8000:8000 \
  -e MDAA_HTTP_HOST=0.0.0.0 \
  -e MDAA_ALLOW_NON_LOCAL_HTTP=true \
  --env-file .env \
  -v $(pwd)/outputs:/app/outputs \
  secure-ai-foundations-mcp

# Run interactively
docker run -it --rm \
  -e AWS_REGION=us-east-1 \
  secure-ai-foundations-mcp bash
```

### Docker Compose

Create `docker-compose.yml`:

```yaml
version: '3.8'

services:
  mcp-server:
    build: .
    ports:
      - "127.0.0.1:8000:8000"
    environment:
      - MDAA_HTTP_HOST=0.0.0.0
      - MDAA_ALLOW_NON_LOCAL_HTTP=true
      - AWS_REGION=${AWS_REGION}
      - FASTMCP_LOG_LEVEL=INFO
    volumes:
      - ~/.aws:/root/.aws:ro
      - ./outputs:/app/outputs
      - ./registry_data:/app/registry_data
```

Run with:

```bash
docker-compose up
```

## Contributing

### Workflow

1. Create a feature branch:
```bash
git checkout -b feature/your-feature-name
```

2. Make your changes and add tests

3. Run tests and linting:
```bash
pytest
ruff check .
mypy app/
```

4. Commit your changes:
```bash
git add .
git commit -m "feat: add your feature description"
```

5. Push and create a pull request:
```bash
git push origin feature/your-feature-name
```

### Commit Message Convention

Follow [Conventional Commits](https://www.conventionalcommits.org/):

- `feat:` - New feature
- `fix:` - Bug fix
- `docs:` - Documentation changes
- `test:` - Test changes
- `refactor:` - Code refactoring
- `chore:` - Maintenance tasks

### Code Style

- Follow PEP 8 style guide
- Use type hints for function signatures
- Write docstrings for public functions and classes
- Keep functions focused and small
- Add comments for complex logic

### Testing Guidelines

- Write tests for all new features
- Maintain test coverage above 80%
- Use descriptive test names
- Follow AAA pattern (Arrange, Act, Assert)
- Mock external dependencies

### Pull Request Checklist

- [ ] Tests pass locally
- [ ] Code is linted and formatted
- [ ] Type checking passes
- [ ] Documentation is updated
- [ ] Commit messages follow convention
- [ ] PR description explains changes

## Troubleshooting

### Common Issues

#### Import Errors

```bash
# Reinstall dependencies
uv sync
```

#### Test Failures

```bash
# Clear pytest cache
pytest --cache-clear

# Run with verbose output
pytest -vv

# Check for import issues
python -c "import app.config_server"
```

#### MCP Server Won't Start

```bash
# Check Python version
python --version  # Should be 3.10+

# Verify dependencies
uv run pip list | grep fastmcp

# Test imports
uv run python -c "from app.config_server import main"
```

#### Registry Files Not Generated

```bash
# Ensure repo-location is provided
python scripts/run_config_generator_server.py

# Check registry_data directory
ls -la registry_data/

# Check logs for errors
FASTMCP_LOG_LEVEL=DEBUG python scripts/run_config_generator_server.py
```

## Additional Resources

- [FastMCP Documentation](https://github.com/jlowin/fastmcp)
- [MCP Specification](https://spec.modelcontextprotocol.io/)
- [Secure AI Foundations Repository](https://github.com/aws/secure-ai-foundations)
- [Kiro CLI Documentation](https://docs.aws.amazon.com/kiro/)
- [AWS Bedrock Documentation](https://docs.aws.amazon.com/bedrock/)

## Getting Help

- Check existing issues on the repository
- Review this development guide
- Ask in team chat or discussions
- Open a new issue with detailed information
