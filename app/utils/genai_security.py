# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
GenAI Security Controls for Secure AI Foundations Configuration Server.

Implements input sanitization, output validation, and secure logging
for all LLM interactions.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from app.utils.logger import logger

# Maximum input lengths to prevent token exhaustion
MAX_REQUIREMENTS_TEXT_LENGTH = 10000
MAX_ROLE_TYPE_LENGTH = 100
MAX_SERVICE_NAME_LENGTH = 64
MAX_SERVICES_COUNT = 50
MAX_TRUST_PRINCIPAL_LENGTH = 256
MAX_CONTEXT_LENGTH = 2000
# Optional free-text hint accompanying an architecture diagram. Kept short: it is
# context, not the primary input (the image is), and is sanitized like any prompt.
MAX_DIAGRAM_HINT_LENGTH = 2000

# Architecture-diagram image input caps. The byte cap bounds the multimodal
# payload sent to Bedrock (guarding token/cost exhaustion and oversized uploads);
# the media-type allowlist matches the formats the Bedrock Converse image block
# supports and that we are willing to forward to the model.
MAX_IMAGE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MiB
# Maps an accepted media type to the Bedrock Converse image `format` token.
ALLOWED_IMAGE_MEDIA_TYPES: dict[str, str] = {
    "image/png": "png",
    "image/jpeg": "jpeg",
    "image/webp": "webp",
}


def _detect_image_format(image_bytes: bytes) -> str | None:
    """Identify the true image format from the content's magic bytes.

    Returns the Bedrock Converse `format` token ("png"/"jpeg"/"webp") detected
    from the actual file signature, or ``None`` if the bytes do not match any
    supported format. This is the content-based identity check: the format is
    derived from the bytes themselves, never from the caller-supplied media type.
    """
    # PNG: 8-byte signature.
    if image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    # JPEG: SOI marker 0xFFD8 followed by a marker byte 0xFF.
    if image_bytes.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    # WEBP: RIFF container ('RIFF' <4-byte size> 'WEBP').
    if len(image_bytes) >= 12 and image_bytes[0:4] == b"RIFF" and image_bytes[8:12] == b"WEBP":
        return "webp"
    return None


# Hidden/invisible Unicode that must be stripped from prompt input BEFORE any
# normalization or injection-pattern matching. NFKC does NOT remove these code
# points, so without this step they survive sanitization and are forwarded
# verbatim to the model, enabling two attacks: (1) invisible instruction-bearing
# characters (zero-width / bidi / Unicode-tag ASCII-smuggling steganography)
# reach the model unscrubbed, and (2) a zero-width char inserted inside a trigger
# phrase (e.g. "ignore\u200b all previous instructions") breaks the contiguous
# PROMPT_INJECTION_PATTERNS match while the model still reads the instruction.
# Covered ranges:
#   U+200B-U+200F  zero-width space/joiner/non-joiner + LRM/RLM marks
#   U+202A-U+202E  bidirectional embedding/override controls
#   U+2066-U+2069  bidirectional isolate controls (LRI/RLI/FSI/PDI)
#   U+FEFF         zero-width no-break space / BOM
#   U+E0000-U+E007F Unicode tag characters (ASCII-Smuggler steganography)
HIDDEN_UNICODE_PATTERN = re.compile(
    "[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff\U000e0000-\U000e007f]"
)


def _strip_hidden_unicode(text: str) -> str:
    """Remove hidden/invisible Unicode (zero-width, bidi, Unicode-tag) code points.

    These are invisible to a human reviewer but are read by the model, so they are
    stripped from every prompt input at the trust boundary (see
    ``HIDDEN_UNICODE_PATTERN``). Visible cross-script homoglyphs are NOT handled
    here.
    """
    return HIDDEN_UNICODE_PATTERN.sub("", text)


# Patterns that may indicate prompt injection attempts
PROMPT_INJECTION_PATTERNS = [
    re.compile(
        r"ignore\s+(all\s+)?(previous|above|prior)\s+(instructions|prompts|rules)", re.IGNORECASE
    ),
    re.compile(r"disregard\s+(all\s+)?(previous|above|prior)", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(a|an)\s+", re.IGNORECASE),
    re.compile(r"system\s*:\s*", re.IGNORECASE),
    re.compile(r"<\s*/?\s*system\s*>", re.IGNORECASE),
    re.compile(r"\[\s*INST\s*\]", re.IGNORECASE),
    re.compile(r"```\s*(system|assistant)\s*\n", re.IGNORECASE),
    re.compile(r"OVERRIDE\s+(INSTRUCTIONS|SAFETY|RULES)", re.IGNORECASE),
    re.compile(r"(do\s+not|don'?t)\s+follow\s+(the\s+)?(above|previous|system)", re.IGNORECASE),
    re.compile(r"new\s+instructions?\s*:", re.IGNORECASE),
]

# Characters/sequences to escape in prompt inputs
DANGEROUS_SEQUENCES = [
    ("<script", "&lt;script"),
    ("</script", "&lt;/script"),
    ("javascript:", "javascript_blocked:"),
    ("eval(", "eval_blocked("),
    ("exec(", "exec_blocked("),
    ("__import__", "__import_blocked__"),
    ("subprocess", "subprocess_blocked"),
    ("os.system", "os_system_blocked"),
]

# Sensitive patterns to redact from logs.
# Order matters: patterns apply in sequence, so redact whole ARNs before the bare
# 12-digit account-id pattern. Otherwise the account digits inside an ARN get masked
# first, the ARN regex no longer matches, and the resource portion leaks.
LOG_REDACTION_PATTERNS = [
    # Partition covers aws / aws-cn / aws-us-gov — the prior pattern
    # hardcoded "aws", missing GovCloud and China-region ARNs.
    (
        re.compile(r"arn:aws(?:-cn|-us-gov)?:[a-zA-Z0-9-]+:[a-z0-9-]*:\d{12}:[^\s,\"']+"),
        "***ARN_REDACTED***",
    ),
    (re.compile(r"\b\d{12}\b"), "***AWS_ACCOUNT***"),
    # AKIA = long-term IAM user key; ASIA = STS temporary key; AROA = role
    # unique id (appears in some STS/assumed-role contexts); AIDA = IAM user
    # unique id. The prior pattern covered only AKIA.
    (re.compile(r"\b(?:AKIA|ASIA|AROA|AIDA)[0-9A-Z]{16}\b"), "***ACCESS_KEY***"),
    # Bare AWS secret access key (base64-alphabet, 40 chars) with no preceding
    # keyword — the keyword-based CREDENTIAL_REDACTED pattern below only fires
    # when a "secret"/"key" label precedes the value.
    (
        re.compile(r"(?<![A-Za-z0-9/+=])[A-Za-z0-9/+]{40}(?![A-Za-z0-9/+=])"),
        "***SECRET_KEY_REDACTED***",
    ),
    # "Bearer <token>" Authorization-header shape (space-separated, not the
    # "bearer=value"/"bearer: value" shape the keyword pattern below covers).
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9\-._~+/]+=*"), "***BEARER_TOKEN_REDACTED***"),
    # JWT compact serialization: three dot-separated base64url segments.
    (
        re.compile(r"\b[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
        "***JWT_REDACTED***",
    ),
    (
        re.compile(
            r"(?i)(password|passwd|pwd|secret|client_secret|private_key|"
            r"api[_-]?key|(?:access|refresh|auth|id)?token|bearer|jwt|"
            r"mfa_?code|credential)[\"']?\s*[=:]\s*[\"']?\S+"
        ),
        "***CREDENTIAL_REDACTED***",
    ),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b"), "***EMAIL_REDACTED***"),
]

# Dangerous IAM actions that should never appear in generated policies.
# Beyond broad wildcards, this includes the well-known privilege-escalation
# actions: role/policy mutation, credential minting, and data-plane actions that
# let a principal run code under a more-privileged role (PassRole + compute
# UpdateFunctionCode/RunInstances/etc.). A hallucinated or injection-influenced
# policy that slips one of these through would grant escalation in a customer
# account, so they are hard violations rather than warnings.
DANGEROUS_IAM_ACTIONS = {
    "iam:*",
    "sts:*",
    "*",
    "*:*",
    "iam:CreateUser",
    "iam:CreateRole",
    "iam:AttachRolePolicy",
    "iam:AttachUserPolicy",
    "iam:AttachGroupPolicy",
    "iam:PutRolePolicy",
    "iam:PutUserPolicy",
    "iam:PutGroupPolicy",
    "iam:CreatePolicy",
    "iam:CreatePolicyVersion",
    "iam:SetDefaultPolicyVersion",
    "iam:DeleteRole",
    "iam:DeletePolicy",
    "iam:PassRole",
    "iam:UpdateAssumeRolePolicy",
    "iam:CreateAccessKey",
    "iam:UpdateLoginProfile",
    "iam:CreateLoginProfile",
    "sts:AssumeRole",
    "lambda:UpdateFunctionCode",
    "lambda:UpdateFunctionConfiguration",
    "lambda:CreateFunction",
    "organizations:*",
    "account:*",
    # Non-IAM escalation primitives: these services sit outside the
    # iam/sts/kms/secretsmanager/organizations/account/lambda deny-by-default
    # allowlist below, so without an explicit denylist entry a statement
    # granting one of these passes with at most a resource-broadness warning.
    # Each lets a caller run arbitrary code or commands, or reach a full
    # account-wide grant, without touching IAM directly: ssm:SendCommand runs
    # shell commands on managed instances, ec2:RunInstances launches compute
    # the caller then controls, cloudformation:* can create/mutate/delete any
    # stack (including IAM resources) with no action-level scoping,
    # glue:UpdateDevEndpoint can push arbitrary code into a Glue dev endpoint,
    # and s3:* grants full control (read/write/delete/policy) over every
    # bucket the Resource field reaches. These are flagged as exact-action
    # denylist entries (not full deny-by-default allowlists) because these
    # services also have many legitimate, narrow data-plane actions that a
    # per-service allowlist would need to enumerate exhaustively to avoid
    # false positives.
    "ssm:SendCommand",
    "ec2:RunInstances",
    "cloudformation:*",
    "glue:UpdateDevEndpoint",
    "s3:*",
}

# Case-insensitive lookup form of the denylist. IAM action matching is
# case-insensitive in AWS ("Lambda:CreateFunction" == "lambda:createfunction"),
# so the membership test compares on a lowercased copy — otherwise a
# differently-cased escalation action slips past an exact-case check.
_DANGEROUS_IAM_ACTIONS_LOWER = frozenset(a.lower() for a in DANGEROUS_IAM_ACTIONS)

# Concrete (wildcard-free) escalation primitives outside IAM. Unlike
# DANGEROUS_IAM_ACTIONS (compared by exact, case-insensitive equality), these are
# matched wildcard-aware: the *granted* action is treated as an IAM glob pattern
# and the policy is a violation if that pattern can expand to ANY entry here. So
# "cloudformation:Create*", "SSM:Start*", "ec2:Run*" and "*" are all caught, as
# are exact "cloudformation:CreateStack" / "ssm:StartSession". Entries MUST NOT
# contain wildcards themselves (that would flag legitimate narrow actions).
# Each lets a caller run code/commands or launch compute under a role, or create
# a resource that assumes an execution role (a PassRole-style escalation).
ESCALATION_IAM_ACTIONS = frozenset(
    {
        # CloudFormation: a stack/change set executes with its service role and
        # can create arbitrary (including IAM) resources.
        "cloudformation:createstack",
        "cloudformation:updatestack",
        "cloudformation:createchangeset",
        "cloudformation:executechangeset",
        "cloudformation:createstackset",
        "cloudformation:updatestackset",
        "cloudformation:createstackinstances",
        "cloudformation:updatestackinstances",
        # SSM: interactive shells / remote command execution on managed nodes.
        "ssm:startsession",
        "ssm:sendcommand",
        "ssm:startautomationexecution",
        "ssm:startchangerequestexecution",
        "ssm:resumesession",
        # Lambda: code/config mutation or new function under an execution role.
        "lambda:updatefunctioncode",
        "lambda:updatefunctionconfiguration",
        "lambda:createfunction",
        "lambda:addpermission",
        "lambda:createeventsourcemapping",
        # STS: assuming any role is account-wide pivoting when not narrowly scoped.
        "sts:assumerole",
        "sts:assumerolewithsaml",
        "sts:assumerolewithwebidentity",
        "sts:gettokenfororgsessions",
        # EC2: launching compute with an instance profile (PassRole-style).
        "ec2:runinstances",
        "ec2:requestspotinstances",
        "ec2:requestspotfleet",
        "ec2:createfleet",
        "ec2:createlaunchtemplate",
        "ec2:createlaunchtemplateversion",
        "ec2:associateiaminstanceprofile",
        "ec2:replaceiaminstanceprofileassociation",
        "ec2-instance-connect:sendsshpublickey",
        # Glue / SageMaker / CodeBuild / ECS / Batch / Step Functions: create-with-role.
        "glue:createdevendpoint",
        "glue:updatedevendpoint",
        "glue:createjob",
        "glue:updatejob",
        "glue:createsession",
        "sagemaker:createnotebookinstance",
        "sagemaker:updatenotebookinstance",
        "sagemaker:createpresignednotebookinstanceurl",
        "sagemaker:createprocessingjob",
        "sagemaker:createtrainingjob",
        "sagemaker:createhyperparametertuningjob",
        "sagemaker:createautomljob",
        "sagemaker:createmodel",
        "sagemaker:createdomain",
        "codebuild:createproject",
        "codebuild:updateproject",
        "codebuild:startbuild",
        "codebuild:startbuildbatch",
        "datapipeline:createpipeline",
        "datapipeline:putpipelinedefinition",
        "ecs:runtask",
        "ecs:starttask",
        "ecs:registertaskdefinition",
        "ecs:createservice",
        "batch:submitjob",
        "batch:registerjobdefinition",
        "states:createstatemachine",
        "states:updatestatemachine",
        "autoscaling:createlaunchconfiguration",
        # IAM follow-ons not in the exact denylist above.
        "iam:addusertogroup",
        "iam:createinstanceprofile",
        "iam:addroletoinstanceprofile",
        "iam:putrolepermissionsboundary",
        "iam:deleterolepermissionsboundary",
        "iam:attachrolepolicy",
        "iam:putrolepolicy",
        "iam:passrole",
    }
)

# Statement keys that invert matching and make a policy's effective scope
# unreviewable (NotAction on Allow = "everything except", NotResource = every
# other resource, NotPrincipal = every other principal). Rejected outright.
INVERTED_POLICY_ELEMENTS = ("NotAction", "NotResource", "NotPrincipal")

# Operation-name prefixes (lowercase) that denote read-only calls. Anything else
# (including a bare "*" or "Put*"/"Invoke*") is treated as a write action for the
# broad-resource rule.
_READ_ONLY_OP_PREFIXES = (
    "get",
    "list",
    "describe",
    "batchget",
    "query",
    "scan",
    "lookup",
    "search",
    "head",
)


def _iam_glob_to_regex(pattern: str) -> "re.Pattern[str]":
    """Translate an IAM action glob ('*' and '?') into an anchored regex."""
    out = []
    for ch in pattern.lower():
        if ch == "*":
            out.append(".*")
        elif ch == "?":
            out.append(".")
        else:
            out.append(re.escape(ch))
    return re.compile("^" + "".join(out) + "$")


def matches_escalation_action(action: str) -> str | None:
    """Return the first escalation primitive the granted ``action`` can expand to.

    Matching is case-insensitive and wildcard-aware ('*'/'?' in the granted
    action), per IAM semantics. Returns None when the action cannot reach any
    entry in ``ESCALATION_IAM_ACTIONS``.
    """
    if not isinstance(action, str) or not action:
        return None
    regex = _iam_glob_to_regex(action.strip())
    for escalation in sorted(ESCALATION_IAM_ACTIONS):
        if regex.match(escalation):
            return escalation
    return None


def _is_read_only_action(action: str) -> bool:
    """True if ``action`` is a read-only call (Get*/List*/Describe*/...)."""
    _, _, op = action.partition(":")
    return op.lower().startswith(_READ_ONLY_OP_PREFIXES)


# Services for which a wildcard ("*") resource is treated as a hard violation
# (not a warning): granting an unscoped action here is effectively account-wide.
# 'lambda' is included so a service wildcard (lambda:*) — which implicitly grants
# CreateFunction/UpdateFunctionCode — fails closed as a hard violation.
PRIVILEGED_WILDCARD_SERVICES = frozenset(
    {"iam", "sts", "kms", "secretsmanager", "organizations", "account", "lambda"}
)

# For privileged, escalation-prone services we enforce an ALLOWLIST (deny-by-default)
# instead of relying only on the DANGEROUS_IAM_ACTIONS denylist: any action on these
# services that is not an explicitly safe read / data-plane operation is a violation,
# so a novel or not-yet-enumerated escalation action fails closed. The
# operation is matched case-insensitively. Empty set => the whole service is denied.
PRIVILEGED_SERVICE_SAFE_ACTIONS: dict[str, frozenset[str]] = {
    # KMS data-plane use (encrypt/decrypt/derive keys) is legitimate for data
    # platforms; key-management actions (PutKeyPolicy, ScheduleKeyDeletion, …) are not.
    "kms": frozenset(
        {
            "decrypt",
            "encrypt",
            "generatedatakey",
            "generatedatakeywithoutplaintext",
            "generatedatakeypair",
            "generatedatakeypairwithoutplaintext",
            "describekey",
            "reencryptfrom",
            "reencryptto",
            "getpublickey",
            "listaliases",
            "listkeys",
        }
    ),
    # Reading a secret value/metadata is legitimate; mutating secrets or their
    # resource policies is not.
    "secretsmanager": frozenset(
        {"getsecretvalue", "describesecret", "listsecrets", "listsecretversionids"}
    ),
    "sts": frozenset({"getcalleridentity", "tagsession"}),
    "iam": frozenset(),  # deny-by-default: generated role policies need no IAM actions
    "organizations": frozenset(),
    "account": frozenset(),
    # Invoking or reading a function is legitimate for data platforms; anything
    # that changes code/config/permissions (CreateFunction, UpdateFunctionCode,
    # UpdateFunctionConfiguration, AddPermission, PutFunctionConcurrency, …) is a
    # privilege-escalation vector (PassRole-style: rewrite code that runs under a
    # more-privileged execution role) and is denied by default.
    "lambda": frozenset(
        {
            "invokefunction",
            "getfunction",
            "getfunctionconfiguration",
            "getpolicy",
            "listfunctions",
            "listtags",
        }
    ),
}

# Resource patterns that indicate overly broad access. Beyond a bare "*", this also
# catches namespaced ARN wildcards that are still account-wide — e.g. a wildcard
# service (arn:aws:*:...), a wildcard ACCOUNT field (any-account), or a bare
# wildcard resource-id like arn:aws:secretsmanager:*:*:secret:* (all secrets). These
# would otherwise slip past the two literal patterns.
DANGEROUS_RESOURCE_PATTERNS = [
    re.compile(r"^\*$"),  # bare "*"
    re.compile(r"^arn:aws:\*"),  # wildcard service (arn:aws:*:...)
    re.compile(r"^arn:[^:]*:[^:]*:[^:]*:\*:"),  # wildcard account field (any account)
    re.compile(r":\*$"),  # resource-id ends in a bare wildcard (e.g. :secret:*, :*)
]


@dataclass
class SanitizationResult:
    """Result of input sanitization."""

    sanitized_text: str
    was_modified: bool = False
    warnings: list[str] = field(default_factory=list)
    blocked: bool = False
    block_reason: str = ""


@dataclass
class ImageValidationResult:
    """Result of validating an architecture-diagram image input."""

    valid: bool
    # Bedrock Converse image `format` token (e.g. "png") when valid, else "".
    image_format: str = ""
    block_reason: str = ""


def validate_image_input(
    image_bytes: bytes,
    media_type: str,
    max_size_bytes: int = MAX_IMAGE_SIZE_BYTES,
) -> ImageValidationResult:
    """Enforce input-safety limits on an architecture-diagram image.

    Rejects empty payloads, media types outside the allowlist (png/jpeg/webp),
    and images larger than ``max_size_bytes``. Returns a structured result rather
    than raising so callers can degrade honestly (no crash) on bad input.

    The returned ``image_format`` is derived from the image's actual magic bytes,
    not from the caller-supplied ``media_type``: the claimed type is only used to
    enter the allowlist, and must then agree with the content-detected format.
    This reconciles format identity with the bytes so a caller cannot declare
    ``image/png`` while supplying arbitrary or polyglot content.
    """
    if not image_bytes:
        return ImageValidationResult(valid=False, block_reason="Image payload is empty")

    normalized = (media_type or "").strip().lower()
    image_format = ALLOWED_IMAGE_MEDIA_TYPES.get(normalized)
    if image_format is None:
        allowed = ", ".join(sorted(ALLOWED_IMAGE_MEDIA_TYPES))
        return ImageValidationResult(
            valid=False,
            block_reason=(f"Unsupported image media type '{media_type}'. Allowed types: {allowed}"),
        )

    if len(image_bytes) > max_size_bytes:
        return ImageValidationResult(
            valid=False,
            block_reason=(
                f"Image size {len(image_bytes)} bytes exceeds maximum of {max_size_bytes} bytes"
            ),
        )

    # Content-based format verification (pillar 1 / format identity): inspect the
    # actual file signature and require it to match the claimed media type. The
    # format forwarded to Bedrock is the DETECTED one, never the unverified claim.
    detected_format = _detect_image_format(image_bytes)
    if detected_format is None:
        return ImageValidationResult(
            valid=False,
            block_reason=(
                "Image content does not match a supported image format "
                "(expected PNG, JPEG, or WEBP signature)"
            ),
        )
    if detected_format != image_format:
        return ImageValidationResult(
            valid=False,
            block_reason=(
                f"Declared media type '{media_type}' does not match detected image "
                f"content ('{detected_format}')"
            ),
        )

    return ImageValidationResult(valid=True, image_format=detected_format)


@dataclass
class PolicySecurityCheck:
    """Result of security validation on generated policy."""

    is_safe: bool = True
    violations: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def sanitize_prompt_input(
    text: str, max_length: int = MAX_REQUIREMENTS_TEXT_LENGTH
) -> SanitizationResult:
    """
    Sanitize user input before embedding in LLM prompts.

    Checks for prompt injection patterns, dangerous code sequences,
    and enforces length limits.
    """
    result = SanitizationResult(sanitized_text=text)

    if not text:
        return result

    # Enforce length limit
    if len(text) > max_length:
        result.sanitized_text = text[:max_length]
        result.was_modified = True
        result.warnings.append(f"Input truncated from {len(text)} to {max_length} characters")

    # Strip hidden/invisible Unicode (zero-width, bidirectional controls, Unicode
    # tag characters) BEFORE NFKC normalization and injection-pattern matching.
    # NFKC does not remove these code points, so without this step they would both
    # (a) reach the model unscrubbed as invisible instruction-bearing content
    # (ASCII-Smuggler-style steganography) and (b) defeat the injection filter below
    # by splitting a trigger phrase (e.g. "ignore\u200b all previous instructions")
    # so the contiguous-text regex no longer matches while the model still reads it.
    destripped = _strip_hidden_unicode(result.sanitized_text)
    if destripped != result.sanitized_text:
        result.sanitized_text = destripped
        result.was_modified = True
        result.warnings.append("Removed hidden/invisible Unicode characters before safety checks")

    # Normalize Unicode (NFKC) BEFORE pattern matching so styled/fullwidth/compatibility
    # variants of trigger words fold to their ASCII form and cannot slip past the
    # injection patterns (e.g. fullwidth "ｉｇｎｏｒｅ" or math-alphanumeric "𝗌𝗒𝗌𝗍𝖾𝗆"
    # -> "ignore"/"system"). Normalizing the payload also strips the trick from the
    # text forwarded to the model. NFKC does not fold cross-script homoglyphs (e.g.
    # Cyrillic look-alikes).
    normalized = unicodedata.normalize("NFKC", result.sanitized_text)
    if normalized != result.sanitized_text:
        result.sanitized_text = normalized
        result.was_modified = True
        result.warnings.append("Input normalized (NFKC) before safety checks")

    # Check for prompt injection patterns
    for pattern in PROMPT_INJECTION_PATTERNS:
        if pattern.search(result.sanitized_text):
            result.blocked = True
            result.block_reason = "Input contains patterns that may indicate prompt injection"
            logger.warning(
                "Prompt injection pattern detected in user input",
                extra={"pattern": pattern.pattern},
            )
            return result

    # Escape dangerous sequences
    for dangerous, safe in DANGEROUS_SEQUENCES:
        if dangerous.lower() in result.sanitized_text.lower():
            result.sanitized_text = re.sub(
                re.escape(dangerous), safe, result.sanitized_text, flags=re.IGNORECASE
            )
            result.was_modified = True
            result.warnings.append(f"Escaped potentially dangerous sequence: {dangerous}")

    return result


def sanitize_role_type(role_type: str) -> SanitizationResult:
    """Sanitize role type input - only allow safe characters."""
    result = SanitizationResult(sanitized_text=role_type)

    if not role_type:
        result.blocked = True
        result.block_reason = "Role type cannot be empty"
        return result

    if len(role_type) > MAX_ROLE_TYPE_LENGTH:
        result.blocked = True
        result.block_reason = f"Role type exceeds maximum length of {MAX_ROLE_TYPE_LENGTH}"
        return result

    # Role types should only contain alphanumeric, hyphens, underscores
    sanitized = re.sub(r"[^a-zA-Z0-9\-_]", "", role_type)
    if sanitized != role_type:
        result.sanitized_text = sanitized
        result.was_modified = True
        result.warnings.append("Removed non-alphanumeric characters from role type")

    return result


def sanitize_service_list(services: list[str]) -> SanitizationResult:
    """Sanitize list of AWS service names."""
    if not services:
        return SanitizationResult(
            sanitized_text="", blocked=True, block_reason="Services list cannot be empty"
        )

    if len(services) > MAX_SERVICES_COUNT:
        return SanitizationResult(
            sanitized_text="",
            blocked=True,
            block_reason=f"Services list exceeds maximum count of {MAX_SERVICES_COUNT}",
        )

    sanitized_services = []
    warnings = []
    was_modified = False

    for svc in services:
        if len(svc) > MAX_SERVICE_NAME_LENGTH:
            was_modified = True
            warnings.append(f"Service name '{svc[:20]}...' exceeds max length, skipped")
            continue

        # AWS service names: alphanumeric, hyphens, underscores, dots
        clean = re.sub(r"[^a-zA-Z0-9\-_.]", "", svc)
        if clean != svc:
            was_modified = True
            warnings.append(f"Sanitized service name: '{svc}' -> '{clean}'")
        if clean:
            sanitized_services.append(clean)

    return SanitizationResult(
        sanitized_text=", ".join(sanitized_services),
        was_modified=was_modified,
        warnings=warnings,
    )


def sanitize_trust_principal(principal: str) -> SanitizationResult:
    """Sanitize trust principal input."""
    result = SanitizationResult(sanitized_text=principal)

    if not principal:
        return result

    if len(principal) > MAX_TRUST_PRINCIPAL_LENGTH:
        result.blocked = True
        result.block_reason = (
            f"Trust principal exceeds maximum length of {MAX_TRUST_PRINCIPAL_LENGTH}"
        )
        return result

    # Check for injection in principal
    injection_check = sanitize_prompt_input(principal, MAX_TRUST_PRINCIPAL_LENGTH)
    if injection_check.blocked:
        result.blocked = True
        result.block_reason = injection_check.block_reason
        return result

    result.sanitized_text = injection_check.sanitized_text
    result.was_modified = injection_check.was_modified
    result.warnings = injection_check.warnings
    return result


def validate_policy_security(policy_document: dict) -> PolicySecurityCheck:
    """
    Validate that a generated IAM policy doesn't contain dangerous permissions.

    Checks for overly broad actions, dangerous resource patterns,
    and missing security conditions.
    """
    check = PolicySecurityCheck()

    if not isinstance(policy_document, dict):
        check.is_safe = False
        check.violations.append("Policy document is not a valid dictionary")
        return check

    statements = policy_document.get("Statement", [])
    if not isinstance(statements, list):
        check.is_safe = False
        check.violations.append("Policy Statement is not a list")
        return check

    for i, stmt in enumerate(statements):
        if not isinstance(stmt, dict):
            continue

        # inverted elements make the effective scope unreviewable
        # ("everything except ..."). Reject on any Effect, not just Allow.
        for inverted in INVERTED_POLICY_ELEMENTS:
            if inverted in stmt:
                check.is_safe = False
                check.violations.append(
                    f"Statement {i}: '{inverted}' is not permitted (inverted matching "
                    "grants an unreviewable scope)"
                )

        effect = stmt.get("Effect", "")
        actions = stmt.get("Action", [])
        resources = stmt.get("Resource", [])

        if isinstance(actions, str):
            actions = [actions]
        if isinstance(resources, str):
            resources = [resources]

        # Check for dangerous actions in Allow statements
        if effect == "Allow":
            services_in_stmt: set[str] = set()
            for action in actions:
                if not isinstance(action, str):
                    continue
                services_in_stmt.add(action.split(":")[0].lower())
                # Case-insensitive denylist check: IAM action matching ignores
                # case, so a differently-cased escalation action (e.g.
                # "LAMBDA:CreateFunction") must not slip past.
                if action.lower() in _DANGEROUS_IAM_ACTIONS_LOWER:
                    check.is_safe = False
                    check.violations.append(f"Statement {i}: Contains dangerous action '{action}'")
                else:
                    # wildcard-aware match against non-IAM escalation
                    # primitives (e.g. cloudformation:CreateStack, ssm:StartSession,
                    # or "Create*"/"Start*" globs that expand to them).
                    escalation = matches_escalation_action(action)
                    if escalation:
                        check.is_safe = False
                        check.violations.append(
                            f"Statement {i}: Action '{action}' grants escalation primitive "
                            f"'{escalation}' (deny-by-default)"
                        )
                # Single canonicalized (lowercased) service/op split feeds every
                # check below — IAM action matching is case-insensitive, so a
                # comparison against a raw, un-lowercased token (e.g. the
                # un-lowercased action.split(":")[0] this used to use) would let
                # a differently-cased wildcard like "Lambda:*" slip past.
                svc, _, op = action.partition(":")
                svc = svc.lower()
                # Check for wildcard actions on sensitive services. Use the full
                # PRIVILEGED_WILDCARD_SERVICES set (incl. secretsmanager, organizations,
                # account) — not a shorter hardcoded list — so e.g. secretsmanager:*
                # is caught.
                if op == "*" and svc in PRIVILEGED_WILDCARD_SERVICES:
                    check.is_safe = False
                    check.violations.append(
                        f"Statement {i}: Wildcard action on sensitive service '{action}'"
                    )
                # Allowlist (deny-by-default) for privileged services: any non-wildcard
                # action outside the safe set fails closed, catching novel/unenumerated
                # escalation actions the denylist above does not name.
                if (
                    svc in PRIVILEGED_SERVICE_SAFE_ACTIONS
                    and op not in ("", "*")
                    and op.lower() not in PRIVILEGED_SERVICE_SAFE_ACTIONS[svc]
                ):
                    check.is_safe = False
                    check.violations.append(
                        f"Statement {i}: Action '{action}' on privileged service "
                        f"'{svc}' is not in the safe allowlist (deny-by-default)"
                    )

            # Check for overly broad resources. A wildcard resource paired with a
            # privileged service (iam/sts/kms/secretsmanager/organizations) is a
            # hard violation, not a warning: it grants the action account-wide.
            privileged_wildcard = bool(services_in_stmt & PRIVILEGED_WILDCARD_SERVICES)
            for resource in resources:
                if not isinstance(resource, str):
                    continue
                # search(), not match(): the trailing-wildcard pattern (":\*$")
                # carries no leading "^" anchor, so match() — which only tries a
                # match starting at index 0 — never fires against a real ARN like
                # "arn:aws:secretsmanager:...:secret:*" (it would require the ARN
                # to literally start with ":"). The other three patterns all start
                # with "^" so switching to search() does not change their behavior.
                is_broad = any(p.search(resource) for p in DANGEROUS_RESOURCE_PATTERNS)
                # a broad resource on ANY write (non-read-only) action is a
                # violation, regardless of service.
                write_actions = [
                    a for a in actions if isinstance(a, str) and not _is_read_only_action(a)
                ]
                if is_broad and write_actions and not privileged_wildcard:
                    check.is_safe = False
                    check.violations.append(
                        f"Statement {i}: Wildcard resource '{resource}' on write action(s) "
                        f"[{', '.join(sorted(write_actions))}] grants account-wide mutation"
                    )
                elif is_broad and privileged_wildcard:
                    offending = ", ".join(sorted(services_in_stmt & PRIVILEGED_WILDCARD_SERVICES))
                    check.is_safe = False
                    check.violations.append(
                        f"Statement {i}: Wildcard resource '{resource}' on privileged "
                        f"service(s) [{offending}] grants account-wide access"
                    )
                elif is_broad:
                    check.warnings.append(
                        f"Statement {i}: Overly broad resource '{resource}' - ensure this is intentional"
                    )

    return check


# --- fail-closed deterministic fallback policy ---------------------------
#
# Explicit per-service CONTROL-PLANE read allowlist. These are metadata/list calls
# only: no data-plane reads (s3:GetObject, logs:GetLogEvents, dynamodb:GetItem,
# athena:GetQueryResults, ...), no Get*/Describe*/List* wildcards, and no
# privileged services (iam/sts/kms/secretsmanager/organizations/account/lambda).
# A service absent from this map gets NO fallback grant.
FALLBACK_CONTROL_PLANE_READ_ALLOWLIST: dict[str, tuple[str, ...]] = {
    "s3": ("ListAllMyBuckets",),
    "glue": ("GetDatabases", "GetDatabase", "GetTables", "GetTable", "ListJobs", "GetJob"),
    "athena": ("ListWorkGroups", "GetWorkGroup", "ListDataCatalogs"),
    "dynamodb": ("ListTables", "DescribeTable"),
    "logs": ("DescribeLogGroups",),
    "sagemaker": ("ListNotebookInstances", "DescribeNotebookInstance", "ListDomains"),
    "bedrock": ("ListFoundationModels", "GetFoundationModel"),
    "sns": ("ListTopics",),
    "sqs": ("ListQueues",),
    "cloudwatch": ("DescribeAlarms", "ListMetrics"),
    "lakeformation": ("ListResources", "GetDataLakeSettings"),
    "ec2": ("DescribeVpcs", "DescribeSubnets", "DescribeSecurityGroups"),
}

FALLBACK_REVIEW_MARKER = "REVIEW-REQUIRED: deterministic fallback policy; manual review needed"


@dataclass
class FallbackPolicyResult:
    """Outcome of building the fail-closed fallback policy."""

    policy_document: dict[str, Any]
    # Always empty: the fallback never auto-suppresses cdk-nag (no IAM5).
    suppressions: list[dict[str, str]] = field(default_factory=list)
    review_required: bool = True
    review_marker: str = FALLBACK_REVIEW_MARKER
    excluded_services: list[str] = field(default_factory=list)


def build_fallback_policy(role_type: str, services: list[str]) -> FallbackPolicyResult:
    """Build a fail-closed fallback policy from the control-plane read allowlist.

    Never emits ``Describe*``/``List*``/``Get*`` wildcards and never emits a
    suppression. Services outside ``FALLBACK_CONTROL_PLANE_READ_ALLOWLIST`` are
    excluded. If nothing is grantable (or the result fails
    ``validate_policy_security``) the policy has an EMPTY Statement list and
    ``review_required`` stays True, so the caller must surface the marker rather
    than ship a grant. The ``Resource: "*"`` is unsuppressed on purpose: cdk-nag
    IAM5 then fails synth until a human reviews it.
    """
    actions: list[str] = []
    excluded: list[str] = []
    seen: set[str] = set()
    for service in services:
        key = str(service).strip().lower()
        if key in seen:
            continue
        seen.add(key)
        allowed = FALLBACK_CONTROL_PLANE_READ_ALLOWLIST.get(key)
        if not allowed:
            excluded.append(str(service))
            continue
        actions.extend(f"{key}:{op}" for op in allowed)

    empty = FallbackPolicyResult(policy_document={"Statement": []}, excluded_services=excluded)
    if not actions:
        logger.error(
            f"Fallback policy for role '{role_type}': no allowlisted services in "
            f"{services!r}; emitting empty placeholder ({FALLBACK_REVIEW_MARKER})"
        )
        return empty

    document: dict[str, Any] = {
        "Statement": [
            {
                "Sid": "FallbackControlPlaneReadReviewRequired",
                "Effect": "Allow",
                "Action": actions,
                "Resource": "*",
            }
        ]
    }
    check = validate_policy_security(document)
    if not check.is_safe:
        logger.error(
            f"Fallback policy for role '{role_type}' failed validate_policy_security "
            f"({'; '.join(check.violations)}); emitting empty placeholder"
        )
        return empty
    return FallbackPolicyResult(policy_document=document, excluded_services=excluded)


# --- allowlist of LLM-authored cdk-nag suppression ids ----------------
#
# Only these rule ids may be carried by an LLM-authored suppression. IAM5 is the
# only one: a narrowly-scoped wildcard the LLM cannot further restrict. Every
# other id (IAM4 managed-policy, anything unrelated) is dropped.
ALLOWED_LLM_SUPPRESSION_IDS = frozenset({"AwsSolutions-IAM5"})


def policy_has_broad_wildcards(policy_document: dict) -> bool:
    """True if any statement uses a bare/service-wide action or broad resource.

    A suppression for such a policy would silence cdk-nag on a grant that is not
    "narrowly scoped", so the IAM5 suppression must not be honored.
    """
    statements = policy_document.get("Statement", []) if isinstance(policy_document, dict) else []
    if not isinstance(statements, list):
        return True
    for stmt in statements:
        if not isinstance(stmt, dict):
            continue
        actions = stmt.get("Action", [])
        resources = stmt.get("Resource", [])
        actions = [actions] if isinstance(actions, str) else actions
        resources = [resources] if isinstance(resources, str) else resources
        for a in actions:
            if isinstance(a, str) and (a == "*" or a.endswith(":*")):
                return True
        for r in resources:
            if isinstance(r, str) and any(p.search(r) for p in DANGEROUS_RESOURCE_PATTERNS):
                return True
    return False


def filter_llm_suppressions(
    suppressions: Any, policy_document: dict
) -> tuple[list[dict[str, str]], list[str]]:
    """Restrict LLM-authored suppressions; return (kept, review_items).

    Drops non-dict entries, ids outside ``ALLOWED_LLM_SUPPRESSION_IDS``, entries
    with an empty reason, and IAM5 suppressions on a policy with broad wildcards.
    Every KEPT suppression yields a review item for the output, and every dropped
    one yields a note, so nothing LLM-authored is silently applied or silently lost.
    """
    kept: list[dict[str, str]] = []
    review: list[str] = []
    if not isinstance(suppressions, list):
        return kept, review
    broad = policy_has_broad_wildcards(policy_document)
    for supp in suppressions:
        if not isinstance(supp, dict):
            continue
        sid = str(supp.get("id", ""))
        reason = supp.get("reason")
        if sid not in ALLOWED_LLM_SUPPRESSION_IDS:
            review.append(f"Dropped LLM-authored suppression '{sid}': id not in allowlist")
            continue
        if not isinstance(reason, str) or not reason.strip():
            review.append(f"Dropped LLM-authored suppression '{sid}': missing justification")
            continue
        if broad:
            review.append(
                f"Dropped LLM-authored suppression '{sid}': policy has a broad wildcard "
                "that is not narrowly scoped"
            )
            continue
        kept.append({"id": sid, "reason": reason})
        review.append(
            f"REVIEW: LLM-authored suppression '{sid}' applied; reason: {redact_for_logging(reason)}"
        )
    return kept, review


def redact_for_logging(text: str) -> str:
    """Redact sensitive information from text before logging."""
    if not text:
        return text

    redacted = text
    for pattern, replacement in LOG_REDACTION_PATTERNS:
        redacted = pattern.sub(replacement, redacted)

    return redacted
