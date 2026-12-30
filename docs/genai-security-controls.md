# GenAI Security Controls

This document describes the security controls implemented for GenAI functionality in the Secure AI Foundations MCP.

## AI Data Processing Disclosure

The Secure AI Foundations MCP uses Amazon Bedrock to power three features:
1. **Requirements Analysis** — Natural language infrastructure requirements are analyzed by an LLM to extract structured AWS service mappings.
2. **Policy Generation** — IAM policies are generated using an LLM with few-shot examples from vetted sample configurations.
3. **Architecture Diagram Analysis** — Architecture diagram images are analyzed by a multimodal LLM call to extract requirements.

### What data is sent to Bedrock
- User-provided requirements text (natural language descriptions)
- **Architecture diagram images** (`analyze_architecture_diagram_tool`), sent as multimodal input, unredacted
- Role type names, AWS service names, and trust principal identifiers
- Context descriptions for policy generation
- Free-text prompt content is sent as-is (not redacted) — only server-side *logs* of this content are redacted, not the Bedrock request itself

### What data is NOT sent
- AWS credentials (never read or attached by the server)
- Account IDs are **not** programmatically added or stripped: because free-text prompt content is sent unredacted, any account ID, ARN or other identifier a user types into their requirements text **will** be sent to Bedrock (and recorded in the invocation log below). Only server-side *logs* are redacted. Do not paste account IDs or secrets into prompts if that is unacceptable.
- Existing configuration files
- Generated output is not sent back to Bedrock for training

### Data retention
Amazon Bedrock does not store or use customer inputs/outputs for model training when invoked via the API. See [AWS Bedrock Data Privacy](https://docs.aws.amazon.com/bedrock/latest/userguide/data-protection.html).

**Separately**, when the Bedrock model-invocation-logging stack (`infra/bedrock-model-invocation-logging.yaml`) is deployed, every Bedrock request/response this server makes — including full prompt text and diagram images — is also delivered to a dedicated CloudWatch Logs log group (`/mdaa-mcp/bedrock/model-invocations`) and retained there for **3653 days (~10 years; `RetentionInDays: 3653`, log group `DeletionPolicy: Retain`)** — this is longer than a 365-day minimum; lower `RetentionInDays` in the template if a shorter retention is required, encrypted with a customer-managed KMS key. This is independent of, and in addition to, Bedrock's own no-training-use policy above. Anyone with read access to that log group (or the KMS key) can read up to 3653 days of prompt/image history, including any unredacted account IDs or identifiers that appeared in prompt text. Confirm this retention and access scope is acceptable before deploying that stack.

## AI Opt-Out Policy

To disable all AI data processing, set:
```bash
export MDAA_AI_OPT_OUT=true
```

When opt-out is enabled:
- No data is sent to Amazon Bedrock
- Requirements analysis uses deterministic regex-based parsing
- Policy generation falls back to template-based generation
- All features continue to work with reduced capability

This aligns with [AWS AI Opt-Out Policy](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_policies_ai-opt-out.html) for services operating under Scenario 1 (service account calls second AWS service).

## Andon Cord System

The Secure AI Foundations MCP implements an Andon Cord pattern for emergency disable of GenAI features.

### Environment Variables (Kill Switches)

| Variable | Default | Description |
|----------|---------|-------------|
| `MDAA_GENAI_ENABLED` | `true` | **Global kill switch** — disables ALL GenAI functionality |
| `MDAA_GENAI_POLICY_GENERATION_ENABLED` | `true` | Disables LLM-based policy generation only |
| `MDAA_GENAI_REQUIREMENTS_ANALYSIS_ENABLED` | `true` | Disables LLM-based requirements analysis only |
| `MDAA_AI_OPT_OUT` | `false` | Honors AI opt-out — no data sent to AI services |
| `MDAA_LLM_MODEL` | `anthropic.claude-sonnet-4-6` | Active Bedrock model |
| `MDAA_LLM_FALLBACK_MODEL` | `anthropic.claude-haiku-4-5-20251001` | Fallback model for rollback |

### Model region / data residency

The shipped default (`us.anthropic.claude-sonnet-5`, in `infra/mdaa-mcp-runtime.yaml` via `make deploy`'s `MDAA_LLM_MODEL`) is a **`us.` cross-region inference profile**: Bedrock may process a request in any US region in that profile, not only the deployment region. **Keeping this default requires explicit data-residency sign-off** (record it in the ASR; do not assume approval). For in-Region processing, deploy with an in-Region model id (no `us.`/`eu.`/`apac.`/`global.` prefix), e.g.:

```bash
make deploy MDAA_LLM_MODEL=anthropic.claude-sonnet-4-6
```

Confirm the model is enabled in the account/Region and that the runtime role's `bedrock:InvokeModel` scope covers it. The `global.` profile is broader still and must not be used without separate sign-off.

### Guardrail policy changes and runtime redeploy

`make deploy` passes a hash of `infra/bedrock-guardrail.yaml` as `PolicyContentHash`, which is embedded in the guardrail version Description, so any policy edit publishes a new guardrail version automatically (no manual "Policy revision" bump). The runtime reads the version from SSM only at deploy time, so the same `make deploy` then redeploys the runtime stack to pick it up; if you deploy the guardrail stack by hand, pass `--parameter-overrides PolicyContentHash=<sha256 prefix>` and redeploy the runtime afterwards.

### Disabling GenAI

**Full disable (all GenAI features off):**
```bash
export MDAA_GENAI_ENABLED=false
```

**Disable only policy generation:**
```bash
export MDAA_GENAI_POLICY_GENERATION_ENABLED=false
```

**Disable only requirements analysis:**
```bash
export MDAA_GENAI_REQUIREMENTS_ANALYSIS_ENABLED=false
```

### Model Rollback

To switch to a different model:
```bash
export MDAA_LLM_MODEL=anthropic.claude-haiku-4-5-20251001
```

The system supports runtime model switching via the `GenAIConfig.switch_model()` and `GenAIConfig.rollback_model()` APIs.

### Behavior When Disabled

When GenAI is disabled, the application continues to function:
- **Requirements analysis** falls back to regex/heuristic pattern matching
- **Policy generation** raises an error with a clear message directing users to manual policy creation
- **All other MCP tools** (config generation, validation, module discovery) work normally without GenAI

## Input Validation & Prompt Injection Protection

All user inputs are sanitized before being embedded in LLM prompts:

### Protections Applied
1. **Length limits** — Inputs are truncated to prevent token exhaustion attacks
2. **Prompt injection detection** — Known injection patterns are detected and blocked
3. **Code injection prevention** — JavaScript, Python, and shell injection sequences are escaped
4. **Character allowlisting** — Role types and service names restricted to safe character sets

### Input Limits

| Field | Max Length | Allowed Characters |
|-------|-----------|-------------------|
| Requirements text | 10,000 chars | All (with injection detection) |
| Role type | 100 chars | `[a-zA-Z0-9\-_]` |
| Service name | 64 chars | `[a-zA-Z0-9\-_.]` |
| Services count | 50 max | N/A |
| Trust principal | 256 chars | All (with injection detection) |
| Context | 2,000 chars | All (with injection detection) |

## Output Security Validation

Generated IAM policies are validated against security baselines before being returned:

### Blocked Actions
Policies containing any of these actions are rejected:
- `iam:*`, `sts:*`, `*:*`
- `iam:CreateUser`, `iam:CreateRole`, `iam:AttachRolePolicy`
- `iam:PutRolePolicy`, `iam:CreatePolicy`, `iam:DeleteRole`
- `organizations:*`, `account:*`
- Wildcard actions on sensitive services (iam, sts, organizations, kms)

### Warnings
Policies with overly broad resources (`*`) generate warnings in logs.

## Secure Logging

- AWS account IDs are redacted from server-side application logs (`redact_for_logging()`). This does **not** apply to the Bedrock request itself or to the Bedrock model-invocation log group, which store unredacted prompt text that may contain account IDs
- ARNs are replaced with `***ARN_REDACTED***`
- Access keys, credentials, and email addresses are redacted
- Error messages returned to users contain no internal architecture details
- Full prompt text is NOT logged; only metadata and truncated previews

## Runbook: Responding to GenAI Security Incidents

### Scenario: Unexpected model behavior detected

1. **Pull the Andon Cord**: Set `MDAA_GENAI_ENABLED=false` in the deployment environment and restart the server (the env var is read at startup, not polled live)
2. **Verify disabled**: Check logs for the startup line `GenAI effective state: enabled=False, ai_opt_out=...` — this is logged once per process start by `GenAIConfig.__init__`. (Note: the `disable_genai()` method and its "GenAI DISABLED (Andon Cord pulled)" message exist in code but have no caller anywhere in this codebase today — do not expect to see that specific message; it is not what the live kill switch emits.)
3. **Investigate**: Review recent logs for anomalous patterns
4. **Roll back model** (if model-specific): Set `MDAA_LLM_MODEL` to the fallback model and restart (model switching also requires a restart — there is no live `switch_model()`/`rollback_model()` call path wired up today)
5. **Re-enable**: Once resolved, set `MDAA_GENAI_ENABLED=true` and restart

### Scenario: Prompt injection detected

1. Logs will show "Prompt injection pattern detected in user input"
2. The request is automatically blocked and falls back to deterministic processing
3. Review the request metadata (without the full prompt) to assess intent
4. No manual intervention required unless patterns are systematic

### Scenario: Generated policy contains dangerous permissions

1. The policy is automatically rejected before caching or returning to user
2. Logs will show "Generated policy failed security check" with the violation
3. Review the role type and services that triggered the generation
4. Consider adding the pattern to the blocked actions list if recurring
