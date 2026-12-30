# Secure AI Foundations MCP Server — AWS Deployment

Deploy the Secure AI Foundations MCP as an MCP server on [AWS Bedrock AgentCore Runtime](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-mcp.html).

> **Authentication:** This deployment enforces **JWT authorization** via a **managed Cognito
> user pool** (created and hardened by the runtime module — no pre-existing IdP needed). Callers
> present a Cognito ID token. MFA is `required` (TOTP) and users are admin-created; see
> [Provision a user](#provision-a-cognito-user-first-time) and [Connect](#connect-from-your-ide).


## Prerequisites

- AWS CLI configured with credentials
- AWS CDK bootstrapped: `cdk bootstrap aws://<account>/<region>`
- Docker running
- VPC with 2 private subnets (different AZs) + a security group — `make deploy`
  verifies the two subnets you configure are actually in different AZs
  (`scripts/validate_subnet_azs.sh`) and refuses to proceed otherwise

## Deploy

### 1. Configure

Edit `infra/mdaa.yaml` with your environment:

```yaml
context:
  docker_context_path: /absolute/path/to/secure-ai-foundations-mcp
  security_group_id: sg-XXXXXXXXXXXXXXXXX
  subnet_id_1: subnet-XXXXXXXXXXXXXXXXX
  subnet_id_2: subnet-XXXXXXXXXXXXXXXXX
```

### 2. Deploy

```bash
make deploy
```

### 3. Get MCP config for your IDE

```bash
make mcp-config
```

Or deploy + auto-configure Claude Code in one step:

```bash
make mcp-install
```

## Bedrock content guardrail + model invocation logging (required, `make deploy` does this for you)

`make deploy` deploys, in order: (1) `infra/bedrock-guardrail.yaml` — an Amazon
Bedrock Guardrail (profanity, content filters, PII/credential redaction,
denied topics) applied to every model invocation — then (2)
`infra/bedrock-model-invocation-logging.yaml` — Bedrock model invocation
logging to a dedicated, CMK-encrypted CloudWatch Logs log group, plus an
alarm on guardrail interventions observed in that log stream — then (3) the
MCP server runtime itself.

`infra/mdaa-mcp-runtime.yaml` reads the guardrail's id/version via an SSM
dynamic reference (`{{resolve:ssm:/mdaa-mcp/bedrock-guardrail-id}}`) that
`infra/bedrock-guardrail.yaml` publishes — there is nothing to copy/paste, and
if the guardrail stack hasn't been deployed yet, deploying the runtime stack
**fails closed** (SSM parameter not found) instead of silently running
without a guardrail. **Verify this resolved correctly**: after `make deploy`,
confirm the running container's `MDAA_BEDROCK_GUARDRAIL_ID` environment
variable is a real guardrail id, not the literal `{{resolve:ssm:...}}` string
— this depends on the `@aws-mdaa/bedrock-agentcore-runtime` module forwarding
`environmentVariables` string values through to the synthesized
CloudFormation template unmodified (the standard CDK behavior, but confirm
with `cdk synth` output if you've customized the module).

To deploy these two stacks manually (e.g. to re-run just one of them):

```bash
aws cloudformation deploy \
  --template-file infra/bedrock-guardrail.yaml \
  --stack-name mdaa-mcp-bedrock-guardrail \
  --capabilities CAPABILITY_NAMED_IAM

aws cloudformation deploy \
  --template-file infra/bedrock-model-invocation-logging.yaml \
  --stack-name mdaa-mcp-bedrock-model-invocation-logging \
  --capabilities CAPABILITY_NAMED_IAM
```

Subscribe an operator email/Slack integration to the `GuardrailAlarmTopicArn`
output of the guardrail stack — it receives both the direct guardrail-metric
alarm and the invocation-log-based alarm from the logging stack.

## Provision a Cognito user (first time)

The managed pool has **self sign-up disabled** (admin-created users only). For each user, the
deployer creates an account and sets a permanent password so the connector's `USER_PASSWORD_AUTH`
flow returns a TOTP MFA challenge, which the connector answers (set `MDAA_COGNITO_MFA_CODE` or enter the code on the terminal). Get `USER_POOL_ID` from
`make mcp-config` or SSM:

```bash
aws cognito-idp admin-create-user \
  --user-pool-id "$USER_POOL_ID" \
  --username user@example.com \
  --message-action SUPPRESS

aws cognito-idp admin-set-user-password \
  --user-pool-id "$USER_POOL_ID" \
  --username user@example.com \
  --password 'REPLACE-with-strong-password' \
  --permanent
```

`admin-set-user-password --permanent` also clears the initial `FORCE_CHANGE_PASSWORD` state, so the
connector authenticates without an interactive reset. The pool ships `mfa: required` (TOTP), so each
user must enroll an authenticator once before first use: sign in with `initiate-auth`, then call
`associate-software-token` and `verify-software-token` with the returned session (or enroll via a
`hostedUi` block in `mdaa-mcp-runtime.yaml`). Until enrolled, authentication returns an `MFA_SETUP`
challenge and no token.

## Connect from Your IDE

Anyone on the team can connect to a deployed server — no repo clone needed. You'll need the
**runtime ARN**, **user-pool ID**, and **client ID** from whoever deployed it (`make mcp-config`),
plus a Cognito username and password (see [Provision a Cognito user](#provision-a-cognito-user-first-time)).

> These steps are written for **macOS** (Keychain via `security`, `~/.zshrc`). On Linux/Windows, use
> your OS secret store and shell profile instead. The env vars are the same.

### Step 1 — Download the connector

The connector process holds your Cognito password and ends up wielding your AWS credentials, so
fetch it from a pinned, reviewed ref — never from a mutable branch like `main`. Set `MDAA_CONNECTOR_REF`
to the tag or commit SHA of the release you're deploying (ask whoever deployed the server, or check
`git tag`/`git log` in this repo):

```bash
mkdir -p ~/.local/bin
MDAA_CONNECTOR_REF="<pinned-tag-or-commit-sha>"
curl -o ~/.local/bin/mdaa-mcp-connect \
  "https://raw.githubusercontent.com/aws/secure-ai-foundations-mcp/${MDAA_CONNECTOR_REF}/scripts/connect_deployed_mcp.py"
chmod +x ~/.local/bin/mdaa-mcp-connect
```

### Step 2 — Save your password (once)

Store it in the macOS Keychain and export it from your shell profile, so it never lives in the config file:

```bash
security add-generic-password -a you@example.com -s mdaa-mcp -w        # paste password when prompted
echo 'export MDAA_COGNITO_PASSWORD=$(security find-generic-password -a you@example.com -s mdaa-mcp -w)' >> ~/.zshrc
```

### Step 3 — Add the server to your IDE, then restart it

Add this to your MCP settings file — Claude Code `~/.claude.json`, Kiro `~/.kiro/settings/mcp.json`,
Cursor `~/.cursor/mcp.json` — filling in the ARN, pool, client, and username:

```json
{
  "mcpServers": {
    "secure-ai-foundations-mcp": {
      "command": "uv",
      "args": ["run", "--with", "boto3", "python", "/YOUR/HOME/.local/bin/mdaa-mcp-connect"],
      "env": {
        "MDAA_RUNTIME_ARN": "arn:aws:bedrock-agentcore:us-east-1:ACCOUNT:runtime/YOUR_RUNTIME_ID",
        "MDAA_REGION": "us-east-1",
        "MDAA_AUTH_MODE": "cognito",
        "MDAA_USER_POOL_ID": "us-east-1_XXXXXXXXX",
        "MDAA_COGNITO_CLIENT_ID": "XXXXXXXXXXXXXXXXXXXXXXXXXX",
        "MDAA_COGNITO_USER": "you@example.com",
        "MDAA_COGNITO_PASSWORD": "${MDAA_COGNITO_PASSWORD}"
      }
    }
  }
}
```

**Fully quit and reopen your IDE** (don't just reconnect) so it picks up the new `MDAA_COGNITO_PASSWORD`.
That's it — the connector logs in and refreshes tokens automatically, so you won't re-authenticate.

> Seeing "Incorrect username or password"? Your IDE was launched before the env var existed — quit and
> reopen it from a fresh terminal.

## Configuration Files

| File | Purpose |
|------|---------|
| `mdaa.yaml` | Organization, region, VPC/subnet context variables |
| `mdaa-mcp-runtime.yaml` | Runtime settings (container, env vars, auth, endpoint) |
| `tags.yaml` | Resource tags |
| `package.json` / `package-lock.json` | Pinned `@aws-mdaa/cli`; must match `MDAA_CLI_VERSION` (Makefile) and `mdaa_version` (`mdaa.yaml`). `make deploy` runs `npm ci --ignore-scripts` then the local `mdaa` binary |

### Supply-chain pins, model region, guardrail revision, alarms

- **Supply-chain pins:** bump `@aws-mdaa/cli` by editing `package.json`, running `npm install --package-lock-only --ignore-scripts`, and updating `MDAA_CLI_VERSION` and `mdaa_version`; `make check-mdaa-pins` fails on drift.
- **Guardrail revision:** the guardrail version Description embeds a hash of `bedrock-guardrail.yaml` (`PolicyContentHash`, passed by `make deploy`); policy edits republish automatically. Redeploy the runtime stack afterwards (done by `make deploy`).
- **Model region:** default model is a `us.` cross-region profile and needs explicit sign-off; use `make deploy MDAA_LLM_MODEL=<in-Region model id>` for in-Region processing.
- **Alarms:** `bedrock-model-invocation-logging.yaml` alarms on Bedrock invocation count and token usage by the runtime role (log-derived, scoped by `RuntimeRoleNameFragment`; thresholds are parameters, verify the role-name fragment against a real invocation log record after first deploy).
- **VPC flow logs:** this repo does not create the VPC; enable flow logs on the VPC that owns `subnet_id_1` / `subnet_id_2`.

## Cleanup

```bash
cd infra && npm ci --ignore-scripts && ./node_modules/.bin/mdaa destroy
```

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `TransactionSearchConfig AlreadyExists` | Add `enableTransactionSearch: false` to `mdaa-mcp-runtime.yaml` |
| Docker build fails | Verify Docker is running and `docker_context_path` is absolute |
| Stack stuck in `ROLLBACK_COMPLETE` | `aws cloudformation delete-stack --stack-name <name>` then re-deploy |
| CDK asset upload fails | Run `cdk bootstrap aws://<account>/<region>` |
| Runtime not responding | Check CloudWatch logs, verify security group allows outbound traffic |
