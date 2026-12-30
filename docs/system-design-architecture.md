# System Design & Architecture — Secure AI Foundations MCP Server

**Service:** Secure AI Foundations MCP Server | **Version:** 1.0 | **Updated:** 2026-12-22

## 1. Overview

An MCP server providing AI-powered Secure AI Foundations configuration generation. Converts natural language requirements into validated YAML configs via Amazon Bedrock (Claude). Does **not** deploy infrastructure or access customer AWS accounts.

## 2. Architecture Diagram with Trust Boundaries

```
┌─────────────────────────── TRUST BOUNDARY: User Environment ───────────────────────┐
│                                                                                     │
│  ┌─────────────┐    MCP Protocol     ┌──────────────────────────────────────────┐  │
│  │  IDE Client  │──(stdio or HTTP)──▶│         MCP SERVER (FastMCP)             │  │
│  │  Kiro/Claude │                     │                                          │  │
│  └─────────────┘                     │  Transport: stdio | http | streamable    │  │
│                                       │  Tools (18): analyze, generate, validate │  │
│                                       │  Engines: matching, deps, schema gen     │  │
│                                       │  Validation: in-process JSON-Schema      │  │
│                                       │  (always-on) + CDK synth when available  │  │
│                                       └──────┬──────────────┬──────────────┬─────┘  │
│                                              │              │              │         │
│                                              ▼              ▼              ▼         │
│                                       ┌──────────┐  ┌──────────┐  ┌────────────┐   │
│                                       │Filesystem│  │Subprocess│  │  Bedrock   │   │
│                                       │.cache/   │  │npx mdaa  │  │  (HTTPS)   │   │
│                                       │gen_config│  │cli synth │  │            │   │
│                                       └──────────┘  └──────────┘  └────────────┘   │
└─────────────────────────────────────────────────────────────────────────────────────┘
        │ HTTPS                                              │ HTTPS (SigV4)
        ▼                                                    ▼
┌───────────────┐                              ┌──────────────────────────┐
│ GitHub API    │                              │ AWS: Amazon Bedrock      │
│ (repo fetch)  │                              │ (Claude LLM inference)   │
└───────────────┘                              └──────────────────────────┘

DEPLOYMENT OPTION 2: AgentCore (Production)
┌────────────┐  stdio  ┌───────────────┐  HTTPS/JWT   ┌─────────────────────┐
│ IDE Client  │────────▶│ Local Connector│──────────────▶│ AgentCore Runtime   │
└────────────┘         └───────────────┘               │ (VPC, private subnet)│
                        Cognito JWT (Bearer)          │  └─MCP Container─┘  │
                                                        └─────────────────────┘
```

Component diagram: [secure-ai-foundations-mcp-architecture.png](secure-ai-foundations-mcp-architecture.png).
Configuration generation flow: [secure-ai-foundations-mcp-config-flow.drawio](secure-ai-foundations-mcp-config-flow.drawio) (open with [diagrams.net](https://app.diagrams.net)).

## 3. Network Protocols

| Source | Destination | Protocol | Port | Auth | Purpose |
|--------|-------------|----------|------|------|---------|
| IDE | MCP Server (stdio) | stdin/stdout | N/A | None (IPC) | Default tool calls |
| IDE | MCP Server (HTTP) | HTTP/1.1+SSE | 8000 | **None** | Testing/Docker |
| MCP Server | Amazon Bedrock | HTTPS TLS 1.2+ | 443 | SigV4 | LLM inference |
| MCP Server | GitHub API | HTTPS TLS 1.2+ | 443 | Optional token | Repo download |
| MCP Server | Subprocess | Process spawn | N/A | Same user | CDK synth validation |
| Connector | AgentCore | HTTPS TLS 1.2+ | 443 | Cognito JWT (Bearer; JWT-only authorizer) | Remote invocation |

## 4. Exposed Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/mcp` (HTTP mode only) | POST | JSON-RPC 2.0 MCP endpoint. SSE response. Methods: `tools/list`, `tools/call` |

AgentCore: No direct endpoints. Access via the AgentCore invocation endpoint with a Cognito JWT bearer token (JWT-only authorizer).

## 5. Authentication & Authorization

| Mode | Auth | Authz | AWS Creds |
|------|------|-------|-----------|
| **stdio** (default) | None (local IPC) | OS-level (only local user) | Environment/~/.aws |
| **HTTP** | ⚠️ None | ⚠️ None — any network client | Environment/mounted ~/.aws |
| **AgentCore** | Cognito JWT (customJwtAuthorizer; inbound is JWT-only, no SigV4/IAM) | Valid JWT for the deployment's Cognito user pool/client | Managed task role (outbound Bedrock calls use SigV4) |

**Bedrock access (all modes):** `bedrock:InvokeModel` on `anthropic.claude-*`
**AgentCore inbound auth:** Cognito JWT authorizer (see `infra/mdaa-mcp-runtime.yaml`); no IAM SigV4 on the inbound path

## 6. Data Flow

**Startup:** Fetch Secure AI Foundations repo (GitHub HTTPS) → extract to `.cache/` → build indexes → listen.

**Request processing:**
1. User NL requirements → MCP Server
2. Server → Bedrock (HTTPS/SigV4): LLM analysis → structured JSON
3. Server: local module matching, dependency resolution, YAML generation
4. Server → filesystem: write `generated_config/mdaa.yaml`
5. Server: validation is **hybrid**. An in-process JSON-Schema validator (no
   subprocess, no egress) is the **always-on gate** — it validates every module
   config against its schema in every deployment. When the toolchain is present,
   the server ALSO runs `npx @aws-mdaa/cli synth` (subprocess, 5min timeout) as a
   best-effort authoritative check; where it is unavailable (e.g. AgentCore) synth
   is reported as skipped, not failed.
6. Server → User: results/validated config

**Data classification:**

| Data | Persistence | Transmission |
|------|-------------|--------------|
| User requirements (NL) | Not stored | Sent to Bedrock (HTTPS) |
| Generated configs (YAML) | Local filesystem | Returned to IDE |
| Secure AI Foundations source (public OSS) | .cache/ | GitHub HTTPS |
| AWS credentials | Never stored by service | SDK SigV4 (never logged) |

## 7. Security-Relevant Components

### 7.1 HTTP Endpoint (No Auth)
**Risk:** Unauthenticated access enables tool invocation, Bedrock resource abuse.
**Mitigations:** Default is stdio (no listener). HTTP mode binds `127.0.0.1` and refuses a non-loopback bind unless `--allow-non-local-http` (or `MDAA_ALLOW_NON_LOCAL_HTTP=true`) is set. On AgentCore, the platform enforces Cognito JWT auth and VPC isolation in front of the container.

### 7.2 Subprocess (CDK Synth)
**Risk:** Executes `npx @aws-mdaa/cli synth` with server privileges. Crafted configs could trigger malicious CDK code.
**Mitigations:** 5-min timeout; only file path passed (no shell injection); output captured.

### 7.3 Prompt Injection (LLM)
**Risk:** Adversarial NL input could generate insecure configs (permissive IAM, public buckets).
**Mitigations:** CDK synth validates before deployment; completeness checker flags gaps; user deploys separately.

### 7.4 GitHub Fetch
**Risk:** Downloading repo content over the network could be tampered with in transit.
**Mitigations:** TLS certificate verification is always on (`ssl.create_default_context()`) and cannot be disabled. A trusted interception proxy's CA can be added with `MDAA_GITHUB_CA_BUNDLE` (or `SSL_CERT_FILE` / `REQUESTS_CA_BUNDLE`), and the server logs a warning when one is used. Each sync downloads the tarball for the commit SHA it resolves, and the container image bakes in a pinned commit (`MDAA_REPO_REF`). Optional authenticated requests.

## 8. Compliance

| Requirement | Status |
|-------------|--------|
| Encryption in transit | ✅ HTTPS/TLS 1.2+ for all external comms |
| Encryption at rest | N/A — cache is public OSS; no sensitive persistent data |
| Authentication | ⚠️ HTTP mode: none (loopback-only by default). AgentCore: Cognito JWT. stdio: local. |
| Audit logging | Partial — Loguru file logs; CloudWatch in AgentCore |
| Input validation | Partial — YAML structure checked; NL passed to LLM unsanitized |

## 9. Recommendations

1. Only point `MDAA_GITHUB_CA_BUNDLE` at a CA bundle you trust; it changes the trust anchor for the upstream repository fetch
2. Add auth to HTTP mode if used beyond localhost (API key or mTLS)
3. Sandbox CDK synth subprocess (container/seccomp)
4. Add rate limiting to HTTP endpoint
5. Structured audit logging for all tool invocations

## 10. Security

### 10.1 Data Protection

**In Transit:** All external communications use HTTPS with TLS 1.2+ (Bedrock via SigV4, GitHub API, AgentCore invocations). stdio mode uses local IPC with no network exposure.

**At Rest:** Generated configs stored on local filesystem (EBS-encrypted in AgentCore). Policy cache contains non-sensitive IAM templates. No customer credentials, secrets, or PII stored.

**Data sent to Bedrock:** User requirements text (sent unredacted; it may incidentally contain AWS account IDs or ARNs if the user typed them), role type names, AWS service names, trust principals. Not sent by the server: AWS credentials, existing configs, generated output. When model-invocation logging is deployed, prompts/responses are retained in CloudWatch Logs for 3653 days (see docs/genai-security-controls.md).

**Data retention:** Amazon Bedrock does not store inputs/outputs for model training via API. Set `MDAA_AI_OPT_OUT=true` to disable all AI processing. (The Bedrock invocation-log group is retained separately; see above.)

### 10.2 Authentication & Authorization

| Mode | Auth | Authz |
|------|------|-------|
| stdio (default) | OS process isolation | Local user only |
| AgentCore (production) | Cognito JWT (JWT-only authorizer) | Valid JWT for the deployment's Cognito user pool/client |
| HTTP (testing) | None | Not for production use |

Runtime workload role scoped to `bedrock:InvokeModel` on approved models only. No cross-account access. No infrastructure deployment capability.

### 10.3 Network Security

Production deployment (AgentCore): private VPC subnets, no public IP, security group restricts ingress, Secure AI Foundations repo baked into image at build time (no egress required at runtime).

### 10.4 Input Validation & GenAI Security

- Prompt injection detection (10 pattern categories) — malicious input blocked, falls back to deterministic analysis
- Input length limits: requirements 10K chars, role type 100 chars, services 50 max
- Output security validation: generated IAM policies checked against dangerous action blocklist before return
- Andon Cord kill switch: `MDAA_GENAI_ENABLED=false` disables all GenAI; per-feature toggles available
- Model rollback capability via `MDAA_LLM_FALLBACK_MODEL`

See [genai-security-controls.md](genai-security-controls.md) for full details and runbook.

### 10.5 Logging & Monitoring

**Logged:** Tool invocations, LLM call metadata, validation results, security events (injection attempts, policy failures).

**NOT logged:** Full user text (truncated to 100 chars), AWS credentials, ARNs (redacted), email addresses, full policy documents.

**Automated redaction:** Account IDs, ARNs, access keys, credentials, and emails stripped from all log output.

**AgentCore:** CloudWatch Logs for application logs; CloudTrail records all `InvokeRuntime` calls with caller identity.

### 10.6 Secrets Management

No long-lived credentials used. All AWS access via IAM roles with automatic STS rotation. No secrets in source code, env files, or images. Optional GitHub PAT provided at deploy time via environment variable (public repo — not required).

### 10.7 Vulnerability Management

- Python dependencies pinned via `uv.lock`; container base `python:3.13-slim`
- Secure AI Foundations repo pinned to git ref at build time
- ECR image scanning enabled
- No EOL software in dependency chain

### 10.8 Incident Response

Emergency GenAI disable: set `MDAA_GENAI_ENABLED=false`. Service continues with deterministic fallbacks. See [genai-security-controls.md](genai-security-controls.md) for full runbook.

## 11. Technology Stack

Python 3.12+ (container image: 3.13) | FastMCP | Strands Agents | Boto3 | Pydantic | PyYAML | AWS CDK (infra) | Docker
