# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

# Use Python 3.13 slim image.
# Pulled from the AWS-owned ECR Public Docker Hub mirror (not docker.io) to meet
# the "no external container images" security bar and avoid Docker Hub pull throttling.
FROM public.ecr.aws/docker/library/python:3.13-slim

# Install system dependencies
# curl: Required for health checks and HTTP operations
# git: Used to bake the Secure AI Foundations repo into the image (avoids GitHub fetch at runtime,
#      which would otherwise require VPC egress that AgentCore VPC mode lacks).
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    git \
    && rm -rf /var/lib/apt/lists/*

# Pre-fetch the Secure AI Foundations repository so the runtime doesn't need internet egress at startup.
# Pin to a specific ref for reproducible builds (override with --build-arg MDAA_REPO_REF=...).
# Only keep the directories the app actually reads: packages/ (includes starter-kits),
# schemas/ (top-level schemas), and README.md. Everything else is stripped to keep the
# image small.
# pinned to an immutable commit SHA (release tag v1.9.0), not a mutable
# tag or the `main` branch. Resolve a new one with:
#   git ls-remote https://github.com/aws/secure-ai-foundations.git refs/tags/<tag>
# Must correspond to MDAA_CLI_VERSION (Makefile) and ingestion/github_sync.py's
# DEFAULT_BRANCH. Bump all together when adopting a newer release.
ARG MDAA_REPO_REF=e6ee4a70253024daacfcb21a576b273925da63c8
# The build fails unless the ref is a full 40-hex commit SHA and the checked-out
# HEAD equals it (a tag/branch name would be mutable).
RUN git clone https://github.com/aws/secure-ai-foundations.git /tmp/mdaa_repo && \
    cd /tmp/mdaa_repo && \
    echo "${MDAA_REPO_REF}" | grep -Eq '^[0-9a-f]{40}$' && \
    git checkout ${MDAA_REPO_REF} && \
    test "$(git rev-parse HEAD)" = "${MDAA_REPO_REF}" && cd / && \
    mkdir -p /opt/mdaa_repo && \
    cp -r /tmp/mdaa_repo/packages /opt/mdaa_repo/ && \
    cp -r /tmp/mdaa_repo/schemas /opt/mdaa_repo/ && \
    cp /tmp/mdaa_repo/README.md /opt/mdaa_repo/ && \
    rm -rf /tmp/mdaa_repo && \
    find /opt/mdaa_repo -type d \( \
      -name node_modules -o \
      -name dist -o \
      -name coverage -o \
      -name __pycache__ -o \
      -name .nyc_output -o \
      -name test -o \
      -name tests -o \
      -name __snapshots__ \
    \) -prune -exec rm -rf {} + && \
    find /opt/mdaa_repo -type f \( \
      -name '*.test.ts' -o \
      -name '*.test.js' -o \
      -name '*.spec.ts' -o \
      -name '*.spec.js' -o \
      -name '*.snap' -o \
      -name '*.map' -o \
      -name '*.tsbuildinfo' \
    \) -delete
ENV MDAA_REPO_LOCATION=/opt/mdaa_repo

# Generated configs must land in a writable path. WORKDIR /app is root-owned and
# the container runs as the non-root mcp-server user, so the default relative
# "generated_config" (resolved under /app) is not creatable. Point generation at
# the .cache tree, which is created and chowned to mcp-server below.
ENV MDAA_OUTPUT_DIR=/app/.cache/generated_config

# Install uv from PyPI
RUN pip install --no-cache-dir uv==0.12.5

# Set working directory
WORKDIR /app

# Copy dependency files first for better caching
COPY pyproject.toml uv.lock ./

# Install production dependencies only (no dev group)
RUN uv sync --frozen --no-dev --no-install-project

# Copy source code
COPY app/ ./app/
COPY ingestion/ ./ingestion/
COPY scripts/ ./scripts/

# Install the project itself
RUN uv sync --frozen --no-dev

# Create non-root service user and set ownership
RUN useradd --system --no-create-home --shell /usr/sbin/nologin mcp-server && \
    mkdir -p /app/.cache/registry_data /app/.cache/mdaa_repo /app/.cache/generated_config && \
    chown -R mcp-server:mcp-server /app/.cache /opt/mdaa_repo

# Set Python path
ENV PYTHONPATH=/app

# Run as non-root user
USER mcp-server

# Expose the default FastMCP port
EXPOSE 8000

# Liveness check: confirm the server is accepting connections on the MCP port.
# Uses the venv python (no extra deps) rather than curl, since the streamable-http
# transport has no plain GET health endpoint.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["/app/.venv/bin/python", "-c", "import socket; socket.create_connection(('127.0.0.1', 8000), 2).close()"]

# Default command - run python directly from the venv, NOT via `uv run`.
# `uv run` re-syncs deps at startup and may try to reach PyPI; AgentCore VPC has no
# internet egress, so that hangs silently and the container produces no logs.
# Using the venv python directly skips uv entirely at runtime.
#
# The default CMD deliberately binds LOOPBACK (no --host 0.0.0.0,
# no --allow-non-local-http). This server performs no application-layer auth, so the
# image must NOT auto-expose the network on an arbitrary runtime. Non-loopback
# exposure is opt-in via env supplied by the DEPLOYMENT, not baked into the image:
# the AgentCore runtime config (infra/mdaa-mcp-runtime.yaml) sets MDAA_HTTP_HOST=0.0.0.0
# and MDAA_ALLOW_NON_LOCAL_HTTP=true, and AgentCore enforces Cognito JWT + VPC network
# isolation in front of the container. Running this exact image anywhere else keeps the
# safe loopback default (refuses external bind). For local/IDE use, run over stdio.
# opentelemetry-instrument wrapper: AgentCore captures OTEL spans (auto-instruments ASGI/HTTP).
CMD ["/app/.venv/bin/opentelemetry-instrument", "/app/.venv/bin/python", "scripts/run_config_generator_server.py", "--mode", "streamable-http", "--port", "8000", "--stateful"]
