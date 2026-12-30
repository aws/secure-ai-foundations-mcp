# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

.PHONY: install lint format type-check test clean pre-commit deploy mcp-config mcp-install help sbom check-mdaa-pins check-source-headers

# Pinned version of the first-party @aws-mdaa/cli package used by `make deploy`.
# Deploy MUST resolve an explicit, immutable version rather than a mutable
# registry tag: a bare `npx @aws-mdaa/cli` fetches-and-executes whatever the
# `latest` tag resolves to at invocation time, with no lockfile or checksum
# enforcement (CWE-829 / CWE-1357, Living-Off-The-Pipeline untrusted fetch).
# Bump this to the exact released version you intend to deploy with.
# the version is ALSO pinned (with integrity hashes) in
# infra/package.json + infra/package-lock.json, and as `mdaa_version` in
# infra/mdaa.yaml. `make deploy` installs from the lockfile (`npm ci
# --ignore-scripts`) and runs the local binary; `check-mdaa-pins` fails the
# deploy if the pins drift apart. Bump all of them together.
MDAA_CLI_VERSION ?= 1.9.0

# the upstream repo ref baked into the image is pinned to an
# immutable commit SHA (tag v1.9.0), resolved with
#   git ls-remote https://github.com/aws/secure-ai-foundations.git refs/tags/v1.9.0
# Keep in sync with the Dockerfile MDAA_REPO_REF default.
# pragma: allowlist nextline secret
MDAA_REPO_REF ?= e6ee4a70253024daacfcb21a576b273925da63c8

# content hash of the guardrail template, passed to the guardrail stack
# so the published GuardrailVersion is re-published whenever the policy changes.
GUARDRAIL_POLICY_HASH := $(shell shasum -a 256 infra/bedrock-guardrail.yaml 2>/dev/null | cut -c1-16)

# Bedrock model id/profile. Default remains the us. cross-region
# inference profile (requests may be processed in any US region); set to an
# in-Region model id (e.g. anthropic.claude-sonnet-4-6) to keep processing
# in-Region. Keeping the default requires explicit sign-off (see
# docs/genai-security-controls.md). Exported to infra/mdaa-mcp-runtime.yaml.
MDAA_LLM_MODEL ?= us.anthropic.claude-sonnet-5

SBOM_OUT ?= artifacts/sbom/cyclonedx-sbom.json

help:
	@echo "Available commands:"
	@echo "  make install      - Install development dependencies"
	@echo "  make deploy       - Deploy MCP server to AWS (via Secure AI Foundations)"
	@echo "  make mcp-config   - Print MCP client config JSON (after deploy)"
	@echo "  make mcp-install  - Deploy + auto-configure Claude Code"
	@echo "  make lint         - Run all linters (ruff, mypy, bandit)"
	@echo "  make format       - Format code with ruff"
	@echo "  make type-check   - Run mypy type checking"
	@echo "  make pre-commit   - Run pre-commit checks on all files"
	@echo "  make test         - Run pytest"
	@echo "  make sbom         - Generate CycloneDX SBOM + check source headers"
	@echo "  make clean        - Remove cache and generated files"

install:
	@echo "Installing dependencies..."
	uv sync
	@echo "Setting up pre-commit hooks..."
	@uv run pre-commit install 2>/dev/null || echo "⚠ Pre-commit hooks not installed (custom git hooks path detected). Run manually: uv run pre-commit run --all-files"
	@echo "✓ Development environment ready"

lint:
	@echo "Running ruff..."
	@uv run ruff format --check .
	@uv run ruff check .
	@echo "Running mypy..."
	@uv run mypy app ingestion scripts
	@echo "Running bandit (gate: medium+; tests excluded)..."
	@uvx bandit==1.9.4 -q -ll -r app ingestion scripts -x tests
	@echo "Reporting bandit LOW findings (non-blocking, tests excluded)..."
	@uvx bandit==1.9.4 -q --exit-zero -r app ingestion scripts -x tests | grep -E "^(>> Issue|   Location)" || true

format:
	@echo "Running ruff fix..."
	@uv run ruff format .
	@uv run ruff check --fix .

type-check:
	@uv run mypy app ingestion scripts

pre-commit:
	@echo "Running pre-commit checks..."
	@uv run pre-commit run --all-files

test:
	@uv run pytest tests/ -v

# fail if the @aws-mdaa/cli pin differs across Makefile, package.json,
# the lockfile and mdaa.yaml.
check-mdaa-pins:
	@pkg=$$(sed -n 's/.*"@aws-mdaa\/cli": *"\([^"]*\)".*/\1/p' infra/package.json | head -1); \
	lock=$$(grep -A1 '"node_modules/@aws-mdaa/cli"' infra/package-lock.json | sed -n 's/.*"version": *"\([^"]*\)".*/\1/p'); \
	cfg=$$(sed -n 's/^mdaa_version: *"\{0,1\}\([^" #]*\).*/\1/p' infra/mdaa.yaml); \
	if [ "$$pkg" != "$(MDAA_CLI_VERSION)" ] || [ "$$lock" != "$(MDAA_CLI_VERSION)" ] || [ "$$cfg" != "$(MDAA_CLI_VERSION)" ]; then \
		echo "MDAA CLI pin mismatch: Makefile=$(MDAA_CLI_VERSION) package.json=$$pkg lockfile=$$lock mdaa.yaml=$$cfg" >&2; exit 1; fi; \
	echo "MDAA CLI pins consistent: $(MDAA_CLI_VERSION)"

# every first-party source file must carry the SPDX/copyright header.
check-source-headers:
	@missing=$$(git ls-files 'app/*.py' 'ingestion/*.py' 'scripts/*.py' 'scripts/*.sh' 'infra/*.yaml' Dockerfile Makefile | while read -r f; do \
		head -5 "$$f" | grep -q "SPDX-License-Identifier" || echo "$$f"; done); \
	if [ -n "$$missing" ]; then echo "Files missing SPDX/copyright header:" >&2; echo "$$missing" >&2; exit 1; fi; \
	echo "Source headers present"

sbom: check-source-headers
	@./scripts/generate_sbom.sh $(SBOM_OUT)
	@echo "CycloneDX SBOM: $(SBOM_OUT)"

deploy: check-mdaa-pins
	@echo "Validating subnet AZ coverage..."
	@./scripts/validate_subnet_azs.sh
	@echo "Deploying Bedrock Guardrail (content/PII/denied-topics policy + alerting)..."
	aws cloudformation deploy \
		--template-file infra/bedrock-guardrail.yaml \
		--stack-name mdaa-mcp-bedrock-guardrail \
		--parameter-overrides PolicyContentHash=$(GUARDRAIL_POLICY_HASH) \
		--capabilities CAPABILITY_NAMED_IAM
	@echo "Deploying Bedrock model invocation logging..."
	aws cloudformation deploy \
		--template-file infra/bedrock-model-invocation-logging.yaml \
		--stack-name mdaa-mcp-bedrock-model-invocation-logging \
		--capabilities CAPABILITY_NAMED_IAM
	@echo "Deploying MCP server to AWS..."
	cd infra && npm ci --ignore-scripts && \
		MDAA_LLM_MODEL=$(MDAA_LLM_MODEL) ./node_modules/.bin/mdaa deploy
	@echo ""
	@echo "NOTE: a guardrail policy change publishes a new version, but the runtime reads the"
	@echo "version via SSM only at deploy time -- the runtime stack deploy above picks it up."
	@echo "Deployment complete! Run 'make mcp-config' to get your MCP client config."

jwt-context:
	@./scripts/resolve_jwt_env.sh --context

mcp-config:
	@./scripts/print_mcp_config.sh

mcp-install: deploy
	@./scripts/print_mcp_config.sh --install

clean:
	@echo "Cleaning cache and generated files..."
	@find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name ".mypy_cache" -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name ".ruff_cache" -exec rm -rf {} + 2>/dev/null || true
	@find . -type f -name "*.pyc" -delete 2>/dev/null || true
	@rm -rf .coverage htmlcov/ 2>/dev/null || true
	@echo "✓ Cleanup complete"
