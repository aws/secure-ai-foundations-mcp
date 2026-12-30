# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Configuration Generator Tool for Secure AI Foundations Configuration Server

This module generates Secure AI Foundations configurations by copying starter kits from the repository
and filling in user-provided values.
"""

import re
import shutil
from collections.abc import Callable, MutableMapping, MutableSequence
from datetime import datetime
from pathlib import Path
from typing import Any

from loguru import logger
from ruamel.yaml import YAML

from app.utils.config import is_valid_organization_name
from app.utils.repo_utils import (
    get_starter_kits_root,
    list_starter_kit_dirs,
    resolve_starter_kit_path,
)
from app.utils.utils import resolve_within_base
from app.utils.yaml_placeholders import (
    ANGLE_BRACKET_PATTERN,
    CANONICAL_TOKEN_PATTERN,
    find_placeholders,
    strip_yaml_comment,
)

# Backwards-compatible alias: this helper used to live here.
_strip_yaml_comment = strip_yaml_comment

# Canonical, exact-match (case-sensitive) mapping from generate_config
# parameters to the real <YOUR_*> placeholder tokens used across the Secure AI Foundations
# starter kit YAML files. These tokens were enumerated directly from
# mdaa/starter_kits (verified via grep). A single parameter may map to more
# than one token if kits spell it differently.
#
# The three Bedrock model tokens map by role, following genai_foundation/mdaa.yaml:
#   llm_model          -> <YOUR_BEDROCK_MODEL_ID>
#   kb_embedding_model -> <YOUR_BEDROCK_MODEL_ID_2>
#   kb_parsing_model   -> <YOUR_BEDROCK_MODEL_ID_3>
PARAM_TO_PLACEHOLDER_TOKENS: dict[str, list[str]] = {
    "organization": ["<YOUR_ORG_NAME>"],
    "vpc_id": ["<YOUR_VPC_ID>"],
    "subnet_id": ["<YOUR_SUBNET_ID>"],
    "subnet_id_1": ["<YOUR_SUBNET_ID_1>"],
    "subnet_id_2": ["<YOUR_SUBNET_ID_2>"],
    "subnet_id_3": ["<YOUR_SUBNET_ID_3>"],
    "datascience_team_name": ["<YOUR_DATASCIENCE_TEAM_NAME>"],
    "llm_model": ["<YOUR_BEDROCK_MODEL_ID>"],
    "kb_embedding_model": ["<YOUR_BEDROCK_MODEL_ID_2>"],
    "kb_parsing_model": ["<YOUR_BEDROCK_MODEL_ID_3>"],
}

# Inverse lookup (token -> canonical generate_config parameter name). Used by the
# requirements-advertising path so that get_starter_kit_requirements reports the
# SAME param names generate_config actually accepts, instead of re-deriving names
# from lowercased tokens.
TOKEN_TO_PARAM: dict[str, str] = {
    token: param for param, tokens in PARAM_TO_PLACEHOLDER_TOKENS.items() for token in tokens
}


async def generate_config(
    organization: str,
    starter_kit_name: str,
    environment: str = "dev",
    repo_location: str | None = None,
    output_dir: str = "generated_config",
    vpc_id: str = "",
    subnet_id: str = "",
    subnet_id_1: str = "",
    subnet_id_2: str = "",
    subnet_id_3: str = "",
    datascience_team_name: str = "",
    llm_model: str = "",
    kb_embedding_model: str = "",
    kb_parsing_model: str = "",
    user_values: dict[str, str] | None = None,
) -> dict[str, Any]:
    """
    Generate Secure AI Foundations configuration by copying a starter kit and filling in values.

    This function:
    1. Copies all files from the specified starter kit to the output directory
    2. Replaces organization name and other placeholders with provided values
    3. Returns status and deployment instructions

    Args:
        organization: Globally unique organization name (lowercase, alphanumeric with hyphens, max 20 chars)
        starter_kit_name: Name of the starter kit to use (from get_recommended_starter_kits)
        environment: Environment name (dev, staging, prod)
        repo_location: Path to Secure AI Foundations repository containing sample_configs
        output_dir: Directory to save generated configuration
        vpc_id: VPC ID for deployment
        subnet_id: Subnet ID for deployment
        subnet_id_1: First subnet ID for multi-AZ deployment
        subnet_id_2: Second subnet ID for multi-AZ deployment
        subnet_id_3: Third subnet ID for multi-AZ deployment
        datascience_team_name: Name of data science team
        llm_model: Bedrock LLM model ID
        kb_embedding_model: Knowledge base embedding model
        kb_parsing_model: Knowledge base parsing model
        user_values: Generic mapping of extra placeholder values for tokens that
            have no dedicated named parameter (e.g. {"YOUR_KMS_ARN": "arn:...",
            "kms_arn": "arn:..."}). Keys may be given as the full token
            (``<YOUR_KMS_ARN>``), the bare token (``YOUR_KMS_ARN``), the token
            without the ``YOUR_`` prefix (``KMS_ARN``), or a friendly name
            (``kms_arn``) — all are matched case/format-insensitively. The named
            parameters above remain as convenience aliases; anything not supplied
            is left in place and reported in ``required_user_inputs``.

    Returns:
        Dictionary with status, paths, and instructions
    """
    user_values = user_values or {}
    logger.info(f"Generating configuration for organization '{organization}'")
    logger.info(f"Using starter kit: {starter_kit_name}")

    try:
        # Validate organization name
        if not is_valid_organization_name(organization):
            error_msg = (
                f"Invalid organization name: '{organization}'. "
                f"Must be lowercase, alphanumeric with hyphens, max 20 chars. "
                f"Examples: 'acme-corp-2024', 'my-team-xyz'"
            )
            logger.error(error_msg)
            return _error_response(error_msg)

        # Validate repo location
        if not repo_location:
            return _error_response("Secure AI Foundations repository location not provided")

        # Locate the starter kits root (prefers <repo>/starter_kits)
        kits_root = get_starter_kits_root(repo_location)
        if kits_root is None:
            return _error_response(f"Starter kits not found under repository: {repo_location}")

        # Find the starter kit directory
        logger.info(f"Looking for starter kit: {starter_kit_name}")
        kit_path = resolve_starter_kit_path(repo_location, starter_kit_name)

        if not kit_path:
            available_kits = list_starter_kit_dirs(kits_root)
            return _error_response(
                f"Starter kit '{starter_kit_name}' not found. "
                f"Available: {', '.join(available_kits)}"
            )

        logger.info(f"Found starter kit at: {kit_path}")

        # Non-destructive generation: write each run into a fresh, timestamped
        # subdirectory under output_dir (e.g. generated_config/basic_datalake-
        # 20260827-140501/). This never clobbers prior generations or user
        # edits, and the layout matches the validator/diagnoser auto-detection
        # glob (generated_config/*/mdaa.yaml). A collision guard keeps runs
        # within the same second unique.
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        base_output = Path(output_dir) / f"{kit_path.name}-{timestamp}"
        output_path = base_output
        collision = 1
        while output_path.exists():
            output_path = Path(f"{base_output}-{collision}")
            collision += 1

        # Containment: organization/environment/starter_kit_name are interpolated
        # into the subdirectory name from untrusted tool arguments. Confirm the
        # final directory stays within the declared output_dir so a '..' segment
        # cannot redirect writes outside it (path traversal, CWE-22).
        try:
            resolve_within_base(output_path, [output_dir])
        except ValueError as e:
            return _error_response(f"Refusing to write outside output directory: {e}")

        output_path.mkdir(parents=True, exist_ok=True)
        logger.info(f"Writing generated config to fresh directory: {output_path}")

        logger.info(f"Copying starter kit files to: {output_path}")
        files_copied = _copy_directory(kit_path, output_path)

        logger.info(f"Copied {len(files_copied)} files")

        # Build placeholder values keyed by generate_config parameter name.
        # Only include parameters the user actually provided so that any
        # placeholder without a value is left untouched (not blanked).
        placeholder_values = {
            "organization": organization,
            "environment": environment,
        }

        if vpc_id:
            placeholder_values["vpc_id"] = vpc_id
        if subnet_id:
            placeholder_values["subnet_id"] = subnet_id
        if subnet_id_1:
            placeholder_values["subnet_id_1"] = subnet_id_1
        if subnet_id_2:
            placeholder_values["subnet_id_2"] = subnet_id_2
        if subnet_id_3:
            placeholder_values["subnet_id_3"] = subnet_id_3
        if datascience_team_name:
            placeholder_values["datascience_team_name"] = datascience_team_name
        if llm_model:
            placeholder_values["llm_model"] = llm_model
        if kb_embedding_model:
            placeholder_values["kb_embedding_model"] = kb_embedding_model
        if kb_parsing_model:
            placeholder_values["kb_parsing_model"] = kb_parsing_model

        # Apply placeholder values
        logger.info("Applying placeholder values...")
        placeholders_filled = _apply_placeholders(output_path, placeholder_values, user_values)

        # NOTE: Starter kits already ship correct, consistent role references
        # (roles.yaml + matching structured refs in module configs). We do NOT
        # rewrite them here - any rewrite could only corrupt already-correct
        # references (see custom_config_builder for the structural mechanism
        # used on the custom-build path).

        # Check for remaining placeholders across ALL copied YAML files.
        # Most <YOUR_*> tokens live in sub-config files (e.g. datalake/*.yaml),
        # so scanning only mdaa.yaml would falsely report completeness.
        remaining_placeholders = _find_remaining_placeholders(output_path)

        # Describe any still-unfilled tokens as structured required user inputs:
        # completeness keys off whether ANY canonical token remains,
        # not off a hardcoded parameter list, so every kit can report accurately.
        required_user_inputs = _describe_remaining(
            remaining_placeholders, organization, environment
        )

        # Build response
        if remaining_placeholders:
            message = f"⚠️  {len(remaining_placeholders)} placeholder(s) still need to be filled:\n"
            for item in required_user_inputs:
                message += f"   - {item['placeholder']}: {item['description']}\n"
            message += (
                f"\nRe-run generate_config with these values in user_values "
                f'(e.g. user_values={{"{required_user_inputs[0]["parameter"]}": "..."}}) '
                f"or edit the generated config files under {output_path}/ "
                f"(including sub-config files) before deploying."
            )
        else:
            message = (
                f"✅ Successfully generated complete configuration from '{starter_kit_name}'!\n\n"
                f"All placeholders have been filled. Configuration is ready to deploy.\n\n"
                f"📋 Next Step: Validation\n"
                f"The configuration will be validated using Secure AI Foundations CLI synth, which:\n"
                f"  • Downloads and verifies Secure AI Foundations modules\n"
                f"  • Resolves dependencies\n"
                f"  • Synthesizes CloudFormation templates\n"
                f"  • Validates against Secure AI Foundations schema\n\n"
                f"⚠️  Requirements:\n"
                f"  • Docker must be running (required by Secure AI Foundations CLI)\n"
                f"  • Node.js v20.x installed\n"
                f"  • This process may take 3-5 minutes for complex configurations"
            )

        deployment_instructions = _generate_deployment_instructions(
            output_dir=str(output_path),
            organization=organization,
            environment=environment,
            has_placeholders=len(remaining_placeholders) > 0,
            repo_location=repo_location,
            kit_path=kit_path,
        )

        return {
            "status": "success",
            "message": message,
            "starter_kit": starter_kit_name,
            "output_directory": str(output_path),
            "config_path": str(output_path / "mdaa.yaml"),
            "files_copied": len(files_copied),
            "placeholders_filled": placeholders_filled,
            "placeholders_remaining": len(remaining_placeholders),
            "remaining_placeholders": remaining_placeholders,
            "required_user_inputs": required_user_inputs,
            "needs_user_input": len(remaining_placeholders) > 0,
            "organization": organization,
            "environment": environment,
            "deployment_instructions": deployment_instructions,
        }

    except Exception as e:
        error_msg = f"Configuration generation failed: {str(e)}"
        logger.error(error_msg, exc_info=True)
        return _error_response(error_msg)


def _copy_directory(src: Path, dst: Path) -> list:
    """Copy all files from source to destination directory.

    Symlinks are skipped rather than followed: ``repo_location`` may
    be caller-influenced, and ``shutil.copy2`` on a symlink follows it,
    letting a planted link read/copy a file from outside the kit tree.
    """
    files_copied = []

    for item in src.rglob("*"):
        if item.is_symlink():
            logger.warning(f"Skipping symlink while copying starter kit: {item}")
            continue
        if item.is_file():
            rel_path = item.relative_to(src)
            dest_path = dst / rel_path
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, dest_path)
            files_copied.append(str(rel_path))
            logger.debug(f"Copied: {rel_path}")

    return files_copied


def _normalize_token_key(key: str) -> str:
    """Normalize a token/param key for case/format-insensitive matching.

    Strips non-alphanumerics and lowercases, so ``<YOUR_KMS_ARN>``, ``YOUR_KMS_ARN``,
    and ``your kms arn`` all collapse to the same key.
    """
    return re.sub(r"[^a-z0-9]", "", key.lower())


def _token_lookup_keys(token: str) -> list[str]:
    """Candidate normalized keys a user might supply for a ``<YOUR_*>`` token.

    For ``<YOUR_KMS_ARN>`` this yields normalized forms of the full token,
    ``YOUR_KMS_ARN``, ``KMS_ARN``, and the mapped friendly param name (if any).
    """
    inner = token.strip("<>")
    candidates = {token, inner}
    if inner.upper().startswith("YOUR_"):
        candidates.add(inner[len("YOUR_") :])
    param = TOKEN_TO_PARAM.get(token)
    if param:
        candidates.add(param)
    return [_normalize_token_key(c) for c in candidates]


# Control characters (including CR/LF/NUL) are rejected outright from any
# placeholder value (defense in depth): substitution below happens on
# PARSED YAML scalars rather than raw file text, so an embedded newline can no
# longer add a new top-level key by itself, but a value is still never a place
# to carry structural/control bytes.
_CONTROL_CHAR_PATTERN = re.compile(r"[\x00-\x1f]")


def _sanitize_placeholder_value(name: str, value: str) -> str | None:
    """Reject a placeholder value containing control characters.

    Returns the value unchanged if safe, or ``None`` (logging a warning) if
    it must be rejected, so the caller treats it as "not supplied" rather than
    silently truncating or substituting a bad value.
    """
    if value and _CONTROL_CHAR_PATTERN.search(value):
        logger.warning(f"Rejecting placeholder value for '{name}': contains control characters")
        return None
    return value


def _build_substitute_fn(
    placeholder_values: dict[str, str],
    norm_user: dict[str, str],
    org_value: str,
    env_value: str,
) -> Callable[[str], str]:
    """Build the per-scalar-value substitution function used by ``_apply_placeholders``."""

    def substitute(value: str) -> str:
        # Exact-match substitution of the canonical <YOUR_*> tokens that have
        # a dedicated named parameter.
        for param, tokens in PARAM_TO_PLACEHOLDER_TOKENS.items():
            param_value = placeholder_values.get(param, "")
            if not param_value:
                continue
            for token in tokens:
                if token in value:
                    value = value.replace(token, param_value)

        # Generic substitution: any remaining canonical <YOUR_*> token for which
        # a value was supplied via user_values (keyed by token, bare token, or a
        # friendly name).
        if norm_user:
            for token in set(re.findall(CANONICAL_TOKEN_PATTERN, value)):
                for key in _token_lookup_keys(token):
                    if key in norm_user:
                        value = value.replace(token, norm_user[key])
                        break

        # Backward-compatible organization handling for legacy spellings
        # (e.g. <organization>, <unique org name>). The canonical
        # <YOUR_ORG_NAME> token is already handled above.
        if org_value:
            value = re.sub(r"<unique org name>", org_value, value, flags=re.IGNORECASE)
            value = re.sub(r"<unique-org-name>", org_value, value, flags=re.IGNORECASE)
            value = re.sub(r"<organization>", org_value, value, flags=re.IGNORECASE)

        # Environment handling. Environments are not <YOUR_*> tokens in the
        # kits, but legacy configs may use <environment>/<env> placeholders.
        if env_value:
            value = re.sub(r"<environment>", env_value, value, flags=re.IGNORECASE)
            value = re.sub(r"<env>", env_value, value, flags=re.IGNORECASE)

        return value

    return substitute


def _substitute_in_scalars(node: Any, substitute: Callable[[str], str]) -> bool:
    """Walk a parsed YAML node, substituting matching tokens inside string
    scalar values only.

    Never re-parses the substituted text: a caller-supplied value is
    spliced into an existing scalar's *value*, so it cannot add or override
    sibling keys regardless of what characters it contains. Returns True if
    anything changed.
    """
    changed = False
    if isinstance(node, MutableMapping):
        for key in list(node.keys()):
            value = node[key]
            if isinstance(value, str):
                new_value = substitute(value)
                if new_value != value:
                    node[key] = new_value
                    changed = True
            elif _substitute_in_scalars(value, substitute):
                changed = True
    elif isinstance(node, MutableSequence):
        for idx, value in enumerate(node):
            if isinstance(value, str):
                new_value = substitute(value)
                if new_value != value:
                    node[idx] = new_value
                    changed = True
            elif _substitute_in_scalars(value, substitute):
                changed = True
    return changed


def _force_resolve_organization_key(node: Any, org_value: str) -> bool:
    """Replicate the legacy ``organization: <ANY_UNKNOWN_TOKEN>`` catch-all.

    Only the ``organization`` mapping key is force-resolved to ``org_value``
    when its value is still an unresolved ``<...>`` placeholder after the
    general substitution pass, matching prior behavior for kits that spell
    the token differently than the handled legacy forms.
    """
    if not org_value:
        return False
    changed = False
    if isinstance(node, MutableMapping):
        for key, value in node.items():
            if (
                key == "organization"
                and isinstance(value, str)
                and re.match(r"^<[^>]+>$", value.strip())
            ):
                node[key] = org_value
                changed = True
            elif isinstance(value, (MutableMapping, MutableSequence)):
                if _force_resolve_organization_key(value, org_value):
                    changed = True
    elif isinstance(node, MutableSequence):
        for item in node:
            if isinstance(item, (MutableMapping, MutableSequence)):
                if _force_resolve_organization_key(item, org_value):
                    changed = True
    return changed


def _apply_placeholders(
    output_path: Path,
    placeholder_values: dict[str, str],
    user_values: dict[str, str] | None = None,
) -> int:
    """Apply user-provided values to all YAML files (recursively).

    Substitution happens on PARSED scalar string values, never by
    splicing raw text into the file, so a value containing YAML-structural
    characters (e.g. an embedded newline that would otherwise start a new
    top-level key) cannot inject keys into the generated config. A file that
    fails to parse as YAML (e.g. a shell script under seed_code/) is skipped
    and left untouched, matching the previous degrade-gracefully behavior.

    Substitution is driven by the UNION of (a) the named convenience parameters
    (via PARAM_TO_PLACEHOLDER_TOKENS) and (b) the generic ``user_values`` mapping,
    so kits using tokens outside the 10 named ones can still be completed.
    Any token without a supplied value is left untouched (not blanked).
    """
    user_values = user_values or {}

    placeholder_values = {
        k: sanitized
        for k, v in placeholder_values.items()
        if (sanitized := _sanitize_placeholder_value(k, v)) is not None
    }
    user_values = {
        k: sanitized
        for k, v in user_values.items()
        if (sanitized := _sanitize_placeholder_value(k, v)) is not None
    }

    # Normalized user_values map for format-insensitive token matching.
    norm_user = {_normalize_token_key(k): v for k, v in user_values.items() if v}
    org_value = placeholder_values.get("organization", "")
    env_value = placeholder_values.get("environment", "")
    substitute = _build_substitute_fn(placeholder_values, norm_user, org_value, env_value)

    count = 0
    yaml_files = list(output_path.glob("**/*.yaml")) + list(output_path.glob("**/*.yml"))
    yaml_rt = YAML(typ="rt")
    yaml_rt.preserve_quotes = True

    for yaml_file in yaml_files:
        try:
            with open(yaml_file) as f:
                data = yaml_rt.load(f)
        except Exception as e:
            logger.debug(f"Skipping non-YAML or unparsable file {yaml_file}: {e}")
            continue

        if data is None:
            continue

        try:
            if isinstance(data, str):
                new_data = substitute(data)
                changed = new_data != data
                data = new_data
            else:
                changed = _substitute_in_scalars(data, substitute)
                if _force_resolve_organization_key(data, org_value):
                    changed = True
        except Exception as e:
            logger.warning(f"Could not apply placeholders to {yaml_file}: {e}")
            continue

        if changed:
            try:
                with open(yaml_file, "w") as f:
                    yaml_rt.dump(data, f)
                count += 1
                logger.info(f"Updated placeholders in: {yaml_file.name}")
            except Exception as e:
                logger.warning(f"Could not write updated {yaml_file}: {e}")

    return count


def _find_remaining_placeholders(output_path: Path) -> list[str]:
    """Scan copied config YAML files for unfilled canonical placeholder tokens.

    Only the canonical ``<YOUR_*>`` token shape is treated as an unfilled
    placeholder, and ``seed_code/`` build artifacts are skipped:
    those files contain shell parameter expansions and literal defaults such as
    ``${PIPELINE_BUCKET_NAME:-<not set>}`` that are NOT config placeholders and
    must not block the "complete" result. YAML comments are stripped first so
    commented-out example tokens are ignored. Returns a sorted, de-duplicated list.
    """
    yaml_files = [
        p
        for p in list(output_path.glob("**/*.yaml")) + list(output_path.glob("**/*.yml"))
        if "seed_code" not in p.relative_to(output_path).parts
    ]
    remaining: set[str] = set()

    for yaml_file in yaml_files:
        try:
            with open(yaml_file) as f:
                content = f.read()
        except Exception as e:
            logger.warning(f"Could not read {yaml_file}: {e}")
            continue

        remaining.update(find_placeholders(content, CANONICAL_TOKEN_PATTERN))

    return sorted(remaining)


def _describe_remaining(
    tokens: list[str], organization: str, environment: str
) -> list[dict[str, str]]:
    """Turn leftover ``<YOUR_*>`` tokens into structured required-user-input entries.

    Reuses the placeholder detector/example provider so each entry carries a
    friendly parameter name, a description, and an example value the caller can
    surface.
    """
    from app.validation.placeholder_resolver import (
        PlaceholderDetector,
        PlaceholderExampleProvider,
    )

    detector = PlaceholderDetector()
    provider = PlaceholderExampleProvider(organization, environment)

    described: list[dict[str, str]] = []
    for token in sorted(set(tokens)):
        detected = detector.detect_in_content(token)
        if detected:
            rec = provider.get_recommendation(detected[0])
            described.append(
                {
                    "placeholder": token,
                    "parameter": rec.parameter_name.lower(),
                    "description": rec.description,
                    "example": rec.example_value,
                }
            )
        else:
            name = token.strip("<>")
            described.append(
                {
                    "placeholder": token,
                    "parameter": _normalize_token_key(name) or name,
                    "description": f"Value for {token}",
                    "example": "",
                }
            )
    return described


def _read_doc_excerpt(doc_path: Path, max_lines: int = 150) -> tuple[str, bool]:
    """Read a documentation file, returning (text, was_truncated).

    Returns ("", False) if the file is missing or unreadable (logged at debug),
    so callers can degrade gracefully instead of erroring.
    """
    try:
        if not doc_path.is_file():
            logger.debug(f"Doc file not found, skipping: {doc_path}")
            return "", False
        lines = doc_path.read_text().splitlines()
    except Exception as e:  # noqa: BLE001 - degrade gracefully on any read error
        logger.debug(f"Could not read doc file {doc_path}: {e}")
        return "", False

    if len(lines) > max_lines:
        return "\n".join(lines[:max_lines]), True
    return "\n".join(lines), False


def _generate_deployment_instructions(
    output_dir: str,
    organization: str,
    environment: str,
    has_placeholders: bool,
    repo_location: str,
    kit_path: Path,
) -> str:
    """Generate deployment instructions sourced from the real Secure AI Foundations docs.

    Surfaces the resolved kit's own ``USAGE.md`` (trimmed if long) and points at
    the repo-root ``PREDEPLOYMENT.md`` / ``DEPLOYMENT.md``. The deploy commands
    are quoted verbatim from what the Secure AI Foundations repo documents
    (``npx @aws-mdaa/cli ...``) rather than invented. Missing docs are skipped.
    """

    # Get absolute paths - output_dir now includes the subfolder
    config_path = Path(output_dir).absolute() / "mdaa.yaml"
    repo_path = Path(repo_location).absolute()
    predeployment_doc = repo_path / "PREDEPLOYMENT.md"
    deployment_doc = repo_path / "DEPLOYMENT.md"
    usage_doc = kit_path / "USAGE.md"

    placeholder_warning = ""
    if has_placeholders:
        placeholder_warning = (
            f"\n⚠️  **Before deploying**, edit {config_path} to fill in the "
            f"remaining placeholders.\n"
        )

    instructions = f"""
# Secure AI Foundations Configuration Deployment Instructions

## Configuration Details
- **Organization**: {organization}
- **Environment**: {environment}
- **Output Directory**: {output_dir}/
- **Config File**: {config_path}
{placeholder_warning}
## Deployment Steps

### 1. Review Configuration
```bash
cat {config_path}
```

### 2. Prepare your AWS accounts (Predeployment)
Before deploying any Secure AI Foundations modules, your target AWS account(s)/region(s) must be
CDK bootstrapped. Follow the repo's predeployment guide:

- **PREDEPLOYMENT.md**: {predeployment_doc}
"""

    predeployment_text, predeployment_truncated = _read_doc_excerpt(predeployment_doc)
    if predeployment_text:
        note = " (excerpt; see full file above)" if predeployment_truncated else ""
        instructions += f"""
<details><summary>⚠️ Third-party content from the upstream Secure AI Foundations repo's PREDEPLOYMENT.md{note} — not server-authored. Review any command before running it.</summary>

````````markdown
{predeployment_text}
````````
</details>
"""

    instructions += f"""
### 3. Deploy to AWS
Deployment uses the Secure AI Foundations CLI (`npx @aws-mdaa/cli`). Run `list` and `synth` to
preview what will be created, then `deploy`:

```bash
npx @aws-mdaa/cli list -c {config_path}
npx @aws-mdaa/cli synth -c {config_path}
npx @aws-mdaa/cli deploy -c {config_path}
```

For the complete set of CLI actions, filtering options, and troubleshooting, see
the repo deployment guide:

- **DEPLOYMENT.md**: {deployment_doc}

## Post-Deployment Usage
"""

    usage_text, usage_truncated = _read_doc_excerpt(usage_doc)
    if usage_text:
        note = " (excerpt; see full file at " + str(usage_doc) + ")" if usage_truncated else ""
        instructions += f"""
<details><summary>⚠️ Third-party content from this starter kit's USAGE.md{note} — not server-authored. Review any command before running it.</summary>

````````markdown
{usage_text}
````````
</details>
"""
    else:
        instructions += (
            "\nThis starter kit does not ship a USAGE.md; refer to its README.md "
            f"under {kit_path} for post-deployment steps.\n"
        )

    instructions += """
## Important Notes
- Ensure AWS credentials are configured
- Review AWS costs before deploying
- Test in dev environment first
"""

    return instructions.strip()


def _error_response(error_msg: str) -> dict[str, Any]:
    """Create an error response"""
    return {
        "status": "error",
        "message": error_msg,
        "deployment_instructions": "",
        "output_directory": "",
        "config_path": "",
        "files_copied": 0,
        "placeholders_filled": 0,
        "placeholders_remaining": 0,
    }


async def get_starter_kit_requirements(starter_kit_name: str, repo_location: str) -> dict[str, Any]:
    """
    Get the required configuration parameters for a specific starter kit.

    Args:
        starter_kit_name: Name of the starter kit
        repo_location: Path to Secure AI Foundations repository

    Returns:
        Dictionary with placeholder information
    """
    try:
        kits_root = get_starter_kits_root(repo_location)
        if kits_root is None:
            return {
                "status": "error",
                "message": f"Starter kits not found under repository: {repo_location}",
            }

        # Find the starter kit
        kit_path = resolve_starter_kit_path(repo_location, starter_kit_name)

        if not kit_path:
            available_kits = list_starter_kit_dirs(kits_root)
            return {
                "status": "error",
                "message": f"Starter kit '{starter_kit_name}' not found",
                "available_kits": available_kits,
            }

        # Read the mdaa.yaml file to find placeholders
        config_file = kit_path / "mdaa.yaml"
        if not config_file.exists():
            return {
                "starter_kit": starter_kit_name,
                "message": "This starter kit has no configuration file",
                "placeholders": [],
            }

        with open(config_file) as f:
            content = f.read()

        # Find all <...> placeholders, ignoring commented-out example tokens:
        # a token that appears only inside a `#` comment is
        # documentation, not a parameter the user can supply.
        matches = find_placeholders(content, ANGLE_BRACKET_PATTERN)

        # Remove organization placeholders (we handle those automatically)
        org_placeholders = {"unique org name", "unique-org-name", "organization", "org"}
        env_placeholders = {"environment", "env"}

        placeholders = []
        seen = set()

        for match in matches:
            normalized = match.lower().strip()

            # Prefer the canonical generate_config parameter name for known
            # tokens so an agent reading these requirements passes the exact keys
            # generate_config accepts. Fall back to a derived name otherwise.
            canonical_param = TOKEN_TO_PARAM.get(f"<{match}>")

            # Skip organization and environment placeholders
            if (
                canonical_param == "organization"
                or normalized in org_placeholders
                or normalized in env_placeholders
            ):
                continue

            param_name = canonical_param or normalized.replace(" ", "_").replace("-", "_")

            # Skip duplicates (keyed by the resolved param name)
            if param_name in seen:
                continue

            seen.add(param_name)

            # Add description based on the canonical param name (with a fallback)
            description = _get_placeholder_description(param_name, normalized)

            placeholders.append(
                {
                    "name": param_name,
                    "placeholder": f"<{match}>",
                    "description": description,
                    "required": True,
                    "original": match,
                }
            )

        if not placeholders:
            return {
                "starter_kit": starter_kit_name,
                "message": "This starter kit has no additional configuration requirements beyond organization and environment.",
                "placeholders": [],
            }

        return {
            "starter_kit": starter_kit_name,
            "message": f"This starter kit requires {len(placeholders)} configuration parameter(s).",
            "placeholders": placeholders,
            "instructions": "Provide these values when calling generate_config_tool to automatically fill in all placeholders.",
        }

    except Exception as e:
        logger.error(f"Error getting starter kit requirements: {e}", exc_info=True)
        return {"status": "error", "message": f"Failed to get requirements: {str(e)}"}


def _get_placeholder_description(param_name: str, fallback_key: str = "") -> str:
    """Get a human-readable description for a canonical generate_config parameter.

    Keyed by the canonical parameter name (e.g. ``vpc_id``) so descriptions stay
    aligned with the param names advertised to callers. Falls back to a generic
    description for tokens that have no canonical mapping.
    """
    descriptions = {
        "vpc_id": "VPC ID where resources will be deployed (e.g., vpc-12345678)",
        "subnet_id": "Subnet ID for resource deployment (e.g., subnet-12345678)",
        "subnet_id_1": "First subnet ID for multi-AZ deployment",
        "subnet_id_2": "Second subnet ID for multi-AZ deployment",
        "subnet_id_3": "Third subnet ID for multi-AZ deployment",
        "datascience_team_name": "Name of the data science team (e.g., ds-team-alpha)",
        "llm_model": "Bedrock LLM model ID (e.g., anthropic.claude-3-5-sonnet-20240620-v1:0)",
        "kb_embedding_model": "Knowledge base embedding model (e.g., amazon.titan-embed-text-v2:0)",
        "kb_parsing_model": "Knowledge base parsing model "
        "(e.g., anthropic.claude-3-5-sonnet-20240620-v1:0)",
    }

    return descriptions.get(param_name, f"Value for {fallback_key or param_name}")
