# Contributing to Secure AI Foundations MCP Server

Thank you for your interest in contributing! We welcome contributions from the community and are grateful for every pull request, bug report, and feature suggestion.

## Table of Contents

- [Code of Conduct](#code-of-conduct)
- [Security Issue Notifications](#security-issue-notifications)
- [Reporting Bugs and Feature Requests](#reporting-bugs-and-feature-requests)
- [Finding Contributions to Work On](#finding-contributions-to-work-on)
- [Getting Started](#getting-started)
- [Development Setup](#development-setup)
- [Contribution Workflow](#contribution-workflow)
- [Code Style Guidelines](#code-style-guidelines)
- [Testing Guidelines](#testing-guidelines)
- [Updating the MCP Server](#updating-the-mcp-server)
- [Licensing](#licensing)

## Code of Conduct

This project has adopted the [Amazon Open Source Code of Conduct](https://aws.github.io/code-of-conduct). For more information, see the [Code of Conduct FAQ](https://aws.github.io/code-of-conduct-faq) or contact [opensource-codeofconduct@amazon.com](mailto:opensource-codeofconduct@amazon.com) with any questions or comments.

## Security Issue Notifications

If you discover a potential security issue, please notify AWS Security via our [vulnerability reporting page](https://aws.amazon.com/security/vulnerability-reporting/). Please do **not** create a public GitHub issue for security vulnerabilities.

## Reporting Bugs and Feature Requests

Use the [GitHub issue tracker](https://github.com/aws/secure-ai-foundations-mcp/issues) to report bugs or suggest features.

Before filing an issue, check the open and recently closed issues to make sure it hasn't already been reported. Include as much of this as you can:

- A reproducible test case or series of steps
- The version or commit of the code you are using
- Any modifications you've made that are relevant to the bug
- Anything unusual about your environment or deployment

## Finding Contributions to Work On

Existing issues are a good place to find something to work on, especially those labeled `help wanted`.

## Getting Started

See [DEVELOPMENT.md](DEVELOPMENT.md) for complete setup instructions including prerequisites, environment configuration, running tests, and debugging tools.

## Development Setup

[Fork the repository](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/working-with-forks/fork-a-repo) on GitHub, then:

```bash
# Clone your fork and install
git clone https://github.com/<your-username>/secure-ai-foundations-mcp.git
cd secure-ai-foundations-mcp
git remote add upstream https://github.com/aws/secure-ai-foundations-mcp.git
uv sync

# Set up pre-commit hooks (recommended)
uv run pre-commit install
```

## Contribution Workflow

Before you start:

- Check the open and recently merged pull requests to make sure someone else hasn't already addressed the problem.
- Open an issue to discuss any significant work first, so your time isn't wasted.

### 1. Create a Feature Branch

Start from the latest `main`:

```bash
git fetch upstream
git checkout -b feature/your-feature-name upstream/main
```

Branch naming conventions:
- `feature/` — New features
- `fix/` — Bug fixes
- `docs/` — Documentation updates
- `refactor/` — Code refactoring
- `test/` — Test additions

### 2. Make Your Changes

- Focus on the specific change you are contributing; reformatting unrelated code makes it hard to review
- Write clean, readable code following the project style
- Add tests for new features and bug fixes
- Update documentation as needed

### 3. Run Linters and Fix Issues

```bash
# Auto-fix formatting
make format

# Check for remaining issues
make lint
```

`make format` runs `ruff format` (code formatter) and `ruff check --fix` (auto-fixes imports, unused variables).
`make lint` runs `ruff format --check`, `ruff check` (linting), `mypy` (type checking) and `bandit` (security checks).

Fix any remaining issues manually, then verify:

```bash
make lint
```

### 4. Test Your Changes

```bash
# Run all tests
make test

# Run with coverage
pytest --cov=app --cov=ingestion --cov-report=html
```

See [DEVELOPMENT.md](DEVELOPMENT.md) for more testing options.

### 5. Commit Your Changes

Follow [Conventional Commits](https://www.conventionalcommits.org/):

```bash
git commit -m "feat: add support for custom module configurations"
git commit -m "fix: resolve placeholder mapping issue"
git commit -m "docs: update API documentation"
```

| Prefix | Purpose |
|--------|---------|
| `feat:` | New feature |
| `fix:` | Bug fix |
| `docs:` | Documentation changes |
| `test:` | Test changes |
| `refactor:` | Code refactoring |
| `chore:` | Maintenance tasks |

### 6. Push and Create a Pull Request

Push the branch to your fork:

```bash
git push origin feature/your-feature-name
```

[Create a pull request](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/proposing-changes-to-your-work-with-pull-requests/creating-a-pull-request-from-a-fork) against `main` with:
- A clear title describing the change
- A detailed description of what and why
- References to related issues
- Test results

Watch for automated CI failures on the pull request, and stay involved in the conversation.

## Code Style Guidelines

### Python

- Follow PEP 8
- Line length: 100 characters
- Use type hints for function signatures
- Write docstrings for public functions and classes
- Use f-strings for string formatting

```python
from typing import Optional

def analyze_requirements(
    requirements: str,
    context: Optional[dict[str, str]] = None,
) -> dict[str, list[str]]:
    """Analyze natural language requirements and extract structured information.

    Args:
        requirements: Natural language description of requirements.
        context: Optional additional context for analysis.

    Returns:
        Dictionary containing extracted use cases and capabilities.

    Raises:
        ValueError: If requirements are empty.
    """
    if not requirements.strip():
        raise ValueError("Requirements cannot be empty")

    return {"use_cases": [], "capabilities": []}
```

### Tests

- Use descriptive test names
- Follow Arrange-Act-Assert pattern
- One assertion per test when possible
- Use fixtures for common setup

```python
def test_analyze_requirements_with_valid_input():
    # Arrange
    requirements = "We need a data lake for analytics"

    # Act
    result = analyze_requirements(requirements)

    # Assert
    assert "use_cases" in result
    assert len(result["use_cases"]) > 0
```

## Testing Guidelines

- Write tests for all new features
- Maintain test coverage above 80%
- Use descriptive test names
- Mock external dependencies (AWS services, LLM calls)
- Test edge cases: success, failure, and boundary conditions

```bash
# Run specific test file
pytest tests/app/tools/test_config_generator.py

# Run tests matching a pattern
pytest -k "test_requirements"

# Stop on first failure
pytest -x
```

## Pull Request Checklist

- [ ] All tests pass locally (`make test`)
- [ ] Code passes linting (`make lint`)
- [ ] Type checking passes (`make type-check`)
- [ ] Documentation is updated for user-facing changes
- [ ] Commit messages follow Conventional Commits
- [ ] No merge conflicts
- [ ] Self-review completed

## Review Process

Reviewers will check:
- Code quality and style
- Test coverage and quality
- Documentation completeness
- Performance implications
- Security considerations
- Backward compatibility

## Project Structure

```
secure-ai-foundations-mcp/
├── app/                       # Runtime MCP server
│   ├── config_server.py       # Main server implementation
│   ├── tools/                 # MCP tool implementations
│   ├── engines/               # Core logic (matching, generation, resolution)
│   ├── validation/            # Schema and placeholder validation
│   ├── utils/                 # Utilities and helpers
│   └── prompts/               # Prompt templates
├── scripts/                   # Utility and setup scripts
├── tests/                     # Test suite
├── generated_config/          # Output directory for generated configs
└── docs/                      # Architecture diagrams
```

## Adding a New MCP Tool

1. Create the tool implementation in `app/tools/`:

```python
# app/tools/my_new_tool.py
async def my_new_tool(param: str) -> dict:
    """Tool implementation."""
    return {"result": "success"}
```

2. Register the tool in `app/config_server.py`:

```python
@mcp.tool()
async def my_new_tool_mcp(param: str) -> dict:
    """Tool description for MCP clients."""
    return await my_new_tool(param)
```

3. Add tests in `tests/`
4. Update README.md with tool documentation

## Updating the MCP Server

When you update the MCP server code, follow these steps to ensure your changes take effect:

### 1. Pull Latest Changes
```bash
cd /path/to/secure-ai-foundations-mcp
git pull upstream main
```

### 2. Update Dependencies (if requirements changed)
```bash
uv sync
```

### 3. Verify Update
Test that the server is running with updated code:
```
Ask: "What tools are available?" or use /tools command in Kiro
```

### 4. Clear Cache (if needed)
If you're still seeing old behavior, clear the cache:
```bash
rm -rf .cache
```

## Licensing

See the [LICENSE](LICENSE) file for this project's licensing. We will ask you to confirm the licensing of your contribution in the pull request template.

### Copyright notices

If you or your employer want a copyright notice for your contribution, add a line to the [NOTICE](NOTICE) file in the form `Portions Copyright <year> <Contributor Company>.` rather than adding a separate header to each file.

### New dependencies

A new third-party dependency must use a license compatible with Apache-2.0. The `license-check` pre-commit hook rejects copyleft licenses; add the dependency to [THIRD-PARTY-NOTICE.md](THIRD-PARTY-NOTICE.md) in the same pull request.
