# Deployment Guide

This guide covers deploying the Secure AI Foundations MCP Server in production environments, including AWS AgentCore Runtime compatibility.

## Table of Contents

- [Overview](#overview)
- [Transport Modes](#transport-modes)
- [AgentCore Runtime Compatibility](#agentcore-runtime-compatibility)
- [Docker Deployment](#docker-deployment)
- [Kubernetes Deployment](#kubernetes-deployment)
- [Architecture Considerations](#architecture-considerations)
- [Monitoring and Observability](#monitoring-and-observability)
- [Security Considerations](#security-considerations)
- [Troubleshooting](#troubleshooting)
- [Best Practices](#best-practices)

## Overview

The Secure AI Foundations MCP Server is designed for scalable deployment with support for multiple transport modes and AWS AgentCore Runtime compatibility.

### Transport Modes

| Mode | Use Case | AgentCore Compatible | Stateful Support | Default |
|------|----------|---------------------|------------------|---------|
| `stdio` | MCP clients (Kiro, Claude Desktop) | ❌ | N/A | ✅ |
| `http` | Production, AgentCore, testing | ✅ | ✅ (with `--stateful`) | ❌ |
| `streamable-http` | Production, AgentCore (recommended) | ✅ | ✅ (with `--stateful`) | ❌ |

**Note**: For AgentCore deployment with multi-turn interactions (elicitation), use the `--stateful` flag.

## AgentCore Runtime Compatibility

The server is designed for AWS AgentCore Runtime compatibility through stateless HTTP support, enabling scalable deployment in AWS agent orchestration services.

### Key Features

#### 1. Stateless HTTP Support

The server uses FastMCP's HTTP transport mode for AgentCore compatibility:

```python
# In app/config_server.py
mcp = FastMCP(name="Secure AI Foundations MCP", instructions="...")

# HTTP transports bind to loopback (127.0.0.1) by default and REFUSE to bind a
# routable interface unless --allow-non-local-http is passed. That opt-in is only
# for isolated, platform-authenticated runtimes such as AgentCore, which enforces
# a Cognito JWT authorizer and network isolation in front of the container. --stateful keeps session
# state for multi-turn elicitation (AgentCore isolates sessions via Mcp-Session-Id).
if mode in ["http", "streamable-http"]:
    mcp.run(transport=mode, host=host, port=port, stateless_http=not stateful, ...)
else:
    mcp.run(transport=mode)  # stdio: no network listener
```

> **Security posture:** stdio (local) is the default and recommended mode — it has no network
> listener. HTTP modes are loopback-only unless explicitly opted in. See
> [Security Considerations](#security-considerations).

**Benefits:**
- Stateful sessions for multi-turn interactions (elicitation)
- AgentCore Runtime handles session isolation automatically
- Container-ready architecture

#### 2. Environment-Based Configuration

All configuration can be provided via environment variables:

```bash
# Required
AWS_REGION=us-east-1

# Optional - LLM Configuration
MDAA_LLM_MODEL=claude-4.6-sonnet-20250514  # Default Bedrock model
MDAA_USE_LLM_ANALYZER=true                  # Use LLM for requirements analysis (default: true)

# Optional - Repository Configuration
MDAA_REPO_LOCATION=/path/to/secure-ai-foundations  # Local checkout to use instead of the GitHub download

# Optional - Logging
FASTMCP_LOG_LEVEL=INFO                      # Log level (DEBUG, INFO, WARNING, ERROR)
MDAA_LOG_DIR=/var/log/mdaa                  # Log directory (default: stderr)
```

#### 3. Structured Logging

Centralized logging configuration with environment control:
- File-based logging when `MDAA_LOG_DIR` is set
- Stderr logging by default
- Configurable log levels via `FASTMCP_LOG_LEVEL`

### Running for AgentCore

```bash
# AgentCore / container: bind a routable interface INSIDE the isolated,
# platform-authenticated runtime. --host 0.0.0.0 + --allow-non-local-http is
# required. The image's CMD binds loopback; infra/mdaa-mcp-runtime.yaml sets the
# equivalent MDAA_HTTP_HOST and MDAA_ALLOW_NON_LOCAL_HTTP variables.
python scripts/run_config_generator_server.py \
  --mode streamable-http \
  --host 0.0.0.0 \
  --allow-non-local-http \
  --port 8000 \
  --stateful

# For local testing (loopback only; no opt-in flag needed — 127.0.0.1 is the default)
python scripts/run_config_generator_server.py \
  --mode http \
  --port 8000

# With environment variables
export AWS_REGION=us-east-1
python scripts/run_config_generator_server.py \
  --mode streamable-http --host 0.0.0.0 --allow-non-local-http --port 8000 --stateful
```

> Running an HTTP mode with `--host 0.0.0.0` **without** `--allow-non-local-http` will cause the
> server to exit immediately with an error — this is intentional (see
> [Security Considerations](#security-considerations)).

**Stateful vs Stateless:**
- **Stateful (`--stateful`)**: Required for AgentCore deployment. Maintains session state for multi-turn interactions (elicitation workflows). AgentCore handles session isolation via `Mcp-Session-Id` header.
- **Stateless (default)**: Simpler for local testing with curl. Each request is independent, no session management.

The server automatically downloads the Secure AI Foundations repository from GitHub (main branch). For production, consider using `--repo-location` to specify a local repository path for faster startup.

**Testing the HTTP endpoint:**

The MCP endpoint at `http://localhost:8000/mcp` requires proper MCP protocol headers. You cannot test it with a regular browser GET request (it returns HTTP 400 in stateful mode and 405 in stateless mode).

Use the MCP Inspector or curl with proper headers:

```bash
# Using MCP Inspector (recommended)
npx @modelcontextprotocol/inspector python scripts/run_config_generator_server.py --mode streamable-http --port 8000 --stateful

# Or test with curl (stateless mode for simple testing)
python scripts/run_config_generator_server.py --mode http --port 8000

# List all tools
curl -s -X POST http://localhost:8000/mcp \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc": "2.0", "method": "tools/list", "id": 1}' \
  | grep '^data:' | sed 's/^data: //' | jq -r '.result.tools[] | .name'

# Call a tool
curl -s -X POST http://localhost:8000/mcp \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{
    "jsonrpc": "2.0",
    "method": "tools/call",
    "params": {
      "name": "analyze_requirements_tool",
      "arguments": {"requirements": "I need a data lake"}
    },
    "id": 2
  }' | grep '^data:' | sed 's/^data: //' | jq .
```

## Docker Deployment

### Building the Image

```bash
# Build the Docker image
docker build -t secure-ai-foundations-mcp .

# Build with specific tag
docker build -t secure-ai-foundations-mcp:v1.0.0 .
```

### Running the Container

**Basic run (HTTP mode):**

```bash
docker run -it --rm \
  -p 127.0.0.1:8000:8000 \
  -e MDAA_HTTP_HOST=0.0.0.0 \
  -e MDAA_ALLOW_NON_LOCAL_HTTP=true \
  -e AWS_REGION=us-east-1 \
  -v ~/.aws:/root/.aws:ro \
  -v $(pwd)/generated_config:/app/generated_config \
  secure-ai-foundations-mcp
```

**Background mode:**

```bash
docker run -d \
  --name secure-ai-foundations-mcp \
  -p 127.0.0.1:8000:8000 \
  -e MDAA_HTTP_HOST=0.0.0.0 \
  -e MDAA_ALLOW_NON_LOCAL_HTTP=true \
  -e AWS_REGION=us-east-1 \
  -v ~/.aws:/root/.aws:ro \
  -v $(pwd)/generated_config:/app/generated_config \
  secure-ai-foundations-mcp
```

**With custom log level:**

```bash
docker run -it --rm \
  -p 127.0.0.1:8000:8000 \
  -e MDAA_HTTP_HOST=0.0.0.0 \
  -e MDAA_ALLOW_NON_LOCAL_HTTP=true \
  -e AWS_REGION=us-east-1 \
  -e FASTMCP_LOG_LEVEL=DEBUG \
  -v ~/.aws:/root/.aws:ro \
  -v $(pwd)/generated_config:/app/generated_config \
  secure-ai-foundations-mcp
```

**Security Note:** AWS credentials are mounted as a read-only volume from `~/.aws` instead of being passed as environment variables. This prevents credentials from appearing in process listings or container logs.

**Network Note:** The image binds to loopback by default. `MDAA_HTTP_HOST=0.0.0.0` and `MDAA_ALLOW_NON_LOCAL_HTTP=true` let the server accept Docker's port forward; the `127.0.0.1:` prefix on the published port keeps the unauthenticated server unreachable from other hosts. Containers on the same Docker network, including every service in the same Compose project, can still reach it, so don't share that network with containers you don't trust.

### Docker Compose

Create `docker-compose.yml`:

```yaml
version: '3.8'

services:
  secure-ai-foundations-mcp:
    build: .
    image: secure-ai-foundations-mcp:latest
    container_name: secure-ai-foundations-mcp
    ports:
      - "127.0.0.1:8000:8000"
    environment:
      - MDAA_HTTP_HOST=0.0.0.0
      - MDAA_ALLOW_NON_LOCAL_HTTP=true
      - AWS_REGION=${AWS_REGION:-us-east-1}
      - MDAA_LLM_MODEL=${MDAA_LLM_MODEL:-claude-4.6-sonnet-20250514}
      - MDAA_USE_LLM_ANALYZER=${MDAA_USE_LLM_ANALYZER:-true}
      - FASTMCP_LOG_LEVEL=${FASTMCP_LOG_LEVEL:-INFO}
    volumes:
      # Mount AWS credentials securely (read-only)
      - ~/.aws:/root/.aws:ro
      # Persist generated configurations
      - ./generated_config:/app/generated_config
      # Optional: Persist logs
      - ./logs:/app/logs
    restart: unless-stopped
```

Run with:

```bash
# Start the service
docker-compose up -d

# View logs
docker-compose logs -f

# Stop the service
docker-compose down
```

## Kubernetes Deployment

> **Warning — no built-in authentication.** The Kubernetes manifests below expose the HTTP listener
> on the pod network only (the Service is `ClusterIP`). The server
> performs **no application-layer authentication**. Only deploy this way behind an authenticating
> front end you control (e.g. an ingress/API Gateway enforcing auth, or a service mesh with mTLS) and
> within a private network — otherwise the endpoint is unauthenticated. The recommended path for a
> managed, authenticated deployment is **AWS AgentCore Runtime** (Cognito JWT authorizer + network isolation); see the
> [AgentCore section](#agentcore-runtime-compatibility). The image's default `CMD` binds loopback; the
> Deployment below sets `MDAA_HTTP_HOST` and `MDAA_ALLOW_NON_LOCAL_HTTP` so the pod network can reach it. Every
> pod in the cluster can then connect, so apply the [NetworkPolicy](#networkpolicy) as well.

### Basic Deployment

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: secure-ai-foundations-mcp
  labels:
    app: secure-ai-foundations-mcp
spec:
  replicas: 1  # sessions live in one pod's memory; see Session State
  selector:
    matchLabels:
      app: secure-ai-foundations-mcp
  template:
    metadata:
      labels:
        app: secure-ai-foundations-mcp
    spec:
      containers:
      - name: server
        image: secure-ai-foundations-mcp:latest
        ports:
        - containerPort: 8000
          name: http
        env:
        - name: AWS_REGION
          value: "us-east-1"
        - name: FASTMCP_LOG_LEVEL
          value: "INFO"
        - name: MDAA_HTTP_HOST
          value: "0.0.0.0"  # required for pod-network reachability
        - name: MDAA_ALLOW_NON_LOCAL_HTTP
          value: "true"  # explicit opt-in; front with authenticating ingress
        resources:
          requests:
            memory: "256Mi"
            cpu: "250m"
          limits:
            memory: "512Mi"
            cpu: "500m"
        livenessProbe:
          tcpSocket:
            port: 8000
          initialDelaySeconds: 30
          periodSeconds: 10
        readinessProbe:
          tcpSocket:
            port: 8000
          initialDelaySeconds: 10
          periodSeconds: 5
```

### Service

```yaml
apiVersion: v1
kind: Service
metadata:
  name: secure-ai-foundations-mcp
spec:
  selector:
    app: secure-ai-foundations-mcp
  ports:
  - protocol: TCP
    port: 80
    targetPort: 8000
  type: ClusterIP
```

### NetworkPolicy

Allows only the authenticating front end to connect. Requires a network plugin that enforces NetworkPolicy.

```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: secure-ai-foundations-mcp
spec:
  podSelector:
    matchLabels:
      app: secure-ai-foundations-mcp
  policyTypes:
  - Ingress
  ingress:
  - from:
    - podSelector:
        matchLabels:
          app: <your-authenticating-front-end>  # add a namespaceSelector if it runs in another namespace
    ports:
    - protocol: TCP
      port: 8000
```

### ConfigMap for Environment Variables

```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: mdaa-config
data:
  AWS_REGION: "us-east-1"
  MDAA_LLM_MODEL: "claude-4.6-sonnet-20250514"
  MDAA_USE_LLM_ANALYZER: "true"
  FASTMCP_LOG_LEVEL: "INFO"
```

### Secret for Sensitive Data

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: mdaa-secrets
type: Opaque
stringData:
  # For AWS credentials, use IAM roles for service accounts (IRSA) instead
  # See: https://docs.aws.amazon.com/eks/latest/userguide/iam-roles-for-service-accounts.html
  # No secrets needed when using IAM roles
```

Reference in deployment:

```yaml
envFrom:
- configMapRef:
    name: mdaa-config
- secretRef:
    name: mdaa-secrets
```

## Architecture Considerations

### Session State

- The image's default command runs with `--stateful`, which keeps each MCP session in the memory of one server process. Run a single replica, or route every request with the same `Mcp-Session-Id` to the same replica; any other replica answers `404 Session not found`.
- Without `--stateful`, each request is independent, so any replica can serve it.

### Repository Caching

For production deployments:
- Server automatically downloads Secure AI Foundations repository from GitHub (main branch)
- Use `--repo-location` to specify local repository path for faster startup
- Consider mounting repository as read-only volume in containers
- Pre-build registry data for faster startup

### Performance Optimization

**Startup Time:**
- Pre-generate registry data: ~2-5 seconds
- With cached data: < 1 second
- First request: < 5 seconds

**Memory Usage:**
- Base: ~100MB
- With full knowledge base: ~150MB
- Per request overhead: minimal

**Scaling:**
- Stateless mode scales horizontally behind any load balancer
- Stateful mode needs session routing first (see [Session State](#session-state))

## Monitoring and Observability

### OpenTelemetry tracing (AgentCore)

The container image ships the AWS Distro for OpenTelemetry (`aws-opentelemetry-distro>=0.18.0`) and
launches the server via `opentelemetry-instrument` (see `Dockerfile` CMD), so AgentCore captures OTEL
spans/traces automatically. Auto-instrumentation covers the ASGI/HTTP layer with no app code changes.

- **Destination:** spans go to the runtime's **own** log group (`/aws/bedrock-agentcore/runtimes/<id>`,
  `spans` stream) — CMK-encrypted, PII-masked, and retention-scoped like the rest of the runtime's
  telemetry — not the account-shared `aws/spans` group. This is driven by
  `UNIFIED_TRACES_DESTINATION_ENABLED` (set to `"true"` in `infra/mdaa-mcp-runtime.yaml`; the Secure AI Foundations
  runtime module also grants the execution role `logs:PutResourcePolicy` on that log group).
- **Prerequisites:** CloudWatch Transaction Search enabled in the account (one-time) and tracing
  enabled on the runtime. ADOT `>=0.18.0` is required for the unified destination to take effect.
- **Privacy note:** spans stay in the customer's own account. Do not put raw requirements text or
  user-supplied values into custom span attributes — apply the same redaction used in
  `app/utils/logging_config.py`. Local stdio mode is not instrumented (the CMD wrapper is
  container-only).

### Logging

Configure logging for production:

```bash
# File-based logging
export MDAA_LOG_DIR=/var/log/mdaa
export FASTMCP_LOG_LEVEL=INFO

# Structured logging to stdout (for container logs)
unset MDAA_LOG_DIR
export FASTMCP_LOG_LEVEL=INFO
```

### Health Checks

The HTTP transport has no GET health endpoint. Check that the server accepts TCP connections on its port, as the image's `HEALTHCHECK` and the [Kubernetes probes](#basic-deployment) do.

### Metrics

Consider adding metrics collection:
- Request count and latency
- Tool invocation statistics
- Error rates
- Repository sync status

### Logging Best Practices

1. Use structured logging (JSON format)
2. Include correlation IDs for request tracing
3. Log at appropriate levels (INFO for production)
4. Avoid logging sensitive data
5. Use centralized log aggregation (CloudWatch, ELK, etc.)

## Security Considerations

### Deployment model

This server is designed to run **in the customer's own environment** — locally over stdio, or in the
customer's AWS account via AgentCore Runtime. It is **not** a hosted, multi-tenant service. It
accelerates use of the open-source Secure AI Foundations solution through configuration development and
troubleshooting.

### Authentication (required control, not optional)

The server performs **no application-layer authentication**. Its supported posture is:

- **stdio (default, recommended):** No network listener exists; the trust boundary is the local
  machine. Use this for IDE/CLI integration.
- **HTTP / streamable-http:** Binds to **loopback (`127.0.0.1`) only** by default. The server
  **refuses to start** on a non-loopback interface (e.g. `0.0.0.0`) unless `--allow-non-local-http`
  is passed. Loopback HTTP is intended for local development only.
- **AgentCore Runtime (enforced control for networked use):** Deploy the container to AWS Bedrock
  AgentCore in the customer's account. AgentCore enforces caller authentication via the deployment's **Cognito JWT authorizer** (`customJwtAuthorizer`, see
  `infra/mdaa-mcp-runtime.yaml`; inbound auth is JWT-only, not SigV4/IAM) and
  network isolation at the platform layer in front of the container. The container binds `0.0.0.0`
  (with `--allow-non-local-http`) only inside that isolated runtime.

Do **not** expose the HTTP listener directly to a network without a platform-layer authenticating
front end (AgentCore, or an authenticating reverse proxy / API Gateway you control). If your review
requires authentication implemented in the application layer itself (e.g. a `FastMCP`
`JWTVerifier`/OIDC verifier), that is a supported follow-up but is intentionally not enabled by
default, since the primary use case is local stdio and account-scoped AgentCore.

### Secrets Management

Use secure secret management:
- IAM roles for AWS credentials (preferred over access keys)
- Environment variables for non-sensitive config
- Never commit secrets to version control

### Network Security

- Deploy in private subnet
- Use security groups to restrict access
- Enable TLS/SSL for HTTPS
- Consider API Gateway for public access
- Implement rate limiting

### AWS IAM Roles

For AWS deployments, use IAM roles instead of access keys when possible. This provides better security and automatic credential rotation.

## Troubleshooting

### Server Won't Start

```bash
# Check port availability
lsof -i :8000

# Verify environment variables
env | grep -E "AWS_REGION|MDAA_|FASTMCP"

# Test with debug logging
FASTMCP_LOG_LEVEL=DEBUG python scripts/run_config_generator_server.py \
  --mode streamable-http
```

### Connection Issues

```bash
# Verify the server is listening (127.0.0.1 by default; 0.0.0.0 only with --allow-non-local-http)
netstat -an | grep 8000

# Test local connection
curl http://localhost:8000/mcp -X POST \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc": "2.0", "method": "tools/list", "id": 1}'

# Check firewall rules
sudo iptables -L
```

### Performance Issues

```bash
# Check memory usage
ps aux | grep run_config_generator_server

# Monitor logs for errors
tail -f /var/log/mdaa/config-server.log

# Profile startup time
time python scripts/run_config_generator_server.py --mode streamable-http
```

### Container Issues

```bash
# Check container logs
docker logs <container-id>

# Exec into container
docker exec -it <container-id> bash

# Check container resource usage
docker stats <container-id>
```

## Best Practices

### General

1. **Use streamable-http mode** for production deployments
2. **Pre-cache repository data** to reduce startup time
3. **Set appropriate log levels** (INFO for production, DEBUG for troubleshooting)
4. **Use environment variables** for configuration
5. **Implement health checks** for monitoring
6. **Enable structured logging** for observability
7. **Use secrets management** for sensitive data
8. **Test thoroughly** before production deployment
9. **Monitor performance** and scale as needed
10. **Keep dependencies updated** for security patches

### Container Best Practices

1. Use multi-stage builds to reduce image size
2. Run as non-root user
3. Use specific image tags (not `latest`)
4. Scan images for vulnerabilities
5. Set resource limits
6. Use health checks
7. Implement graceful shutdown

### Kubernetes Best Practices

1. Use namespaces for isolation
2. Set resource requests and limits
3. Configure horizontal pod autoscaling only when sessions are routed or stateless (see [Session State](#session-state))
4. Use pod disruption budgets
5. Implement network policies
6. Use secrets for sensitive data
7. Configure liveness and readiness probes

## Migration from Stdio Mode

If migrating from stdio mode to HTTP mode:

**Before (stdio):**
```bash
python scripts/run_config_generator_server.py --mode stdio
```

**After (HTTP):**
```bash
python scripts/run_config_generator_server.py --mode streamable-http --port 8000
```

**Client changes:**
- Update from stdio communication to HTTP requests
- Use MCP protocol over HTTP
- Handle HTTP status codes and errors
- Implement retry logic for transient failures

## Additional Resources

- [README.md](README.md) - Getting started guide
- [DEVELOPMENT.md](DEVELOPMENT.md) - Development documentation
- [FastMCP Documentation](https://github.com/jlowin/fastmcp)
- [MCP Specification](https://spec.modelcontextprotocol.io/)
- [AWS AgentCore Documentation](https://docs.aws.amazon.com/agentcore/)

## Future Enhancements

Planned improvements:
1. Health check endpoint (`/health`, `/ready`)
2. Metrics collection (Prometheus format)
3. Rate limiting for production use
4. Auto-scaling based on load
5. Circuit breaker pattern
6. Request tracing and correlation IDs

> **Note:** Authentication is **not** a future enhancement — it is a stated control (see
> [Security Considerations](#security-considerations)). The supported controls are stdio (no
> listener), loopback-only HTTP, and platform-layer Cognito JWT authentication via AgentCore. Application-layer auth
> (e.g. `FastMCP` `JWTVerifier`/OIDC) can be added as a follow-up if a specific networked deployment
> requires it, but it is intentionally off by default.
