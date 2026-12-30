# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
GenAI Configuration and Andon Cord controls for the Secure AI Foundations MCP server.

Provides a centralized mechanism to disable/enable GenAI functionality,
switch models, and control AI behavior at runtime. This implements the
Andon Cord pattern.

Environment Variables:
    MDAA_GENAI_ENABLED: Global kill switch for all GenAI features (default: "true")
    MDAA_GENAI_POLICY_GENERATION_ENABLED: Kill switch for LLM policy generation (default: "true")
    MDAA_GENAI_REQUIREMENTS_ANALYSIS_ENABLED: Kill switch for LLM requirements analysis (default: "true")
    MDAA_LLM_MODEL: Bedrock model ID to use
    MDAA_LLM_FALLBACK_MODEL: Fallback model if primary is unavailable
    MDAA_AI_OPT_OUT: Honor AI opt-out for data processing (default: "false")
"""

import os
import re
from dataclasses import dataclass
from enum import Enum

from app.utils.logger import logger

# Expected Amazon Bedrock ``modelId`` format.
#
# A Bedrock model id looks like ``<provider>.<model-name>`` and may carry a
# cross-region inference-profile prefix (us. / eu. / apac. / global.), e.g.:
#   - anthropic.claude-3-5-sonnet-20240620-v1:0
#   - us.anthropic.claude-sonnet-4-20250514-v1:0   (inference profile)
#   - us.anthropic.claude-sonnet-5                 (current naming, no version token)
#   - us.anthropic.claude-haiku-4-5-20251001-v1:0
# An explicit inference-profile/model ARN is also valid:
#   - arn:aws:bedrock:us-east-1:123456789012:inference-profile/...
#
# The trailing ``-v<N>:<M>`` version token is OPTIONAL: older ids carry it, but
# current Anthropic ids (e.g. "claude-sonnet-5", "claude-sonnet-4-6") have dropped
# it. This is a structural sanity check only — it catches obviously malformed ids
# (missing a provider segment), not ids that simply aren't enabled in the account.
_BEDROCK_MODEL_ID_PATTERN = re.compile(
    r"^([a-z]{2}(-[a-z]+)?\.)?"  # optional inference-profile region prefix (us. / eu. / apac.)
    r"[a-z0-9-]+\."  # provider (e.g. anthropic.)
    r"[a-z0-9.-]+"  # model name (e.g. claude-sonnet-5)
    r"(-v\d+:\d+)?$"  # optional legacy version token, e.g. -v1:0
)


def is_valid_bedrock_model_id(model_id: str) -> bool:
    """Light sanity check that ``model_id`` matches Bedrock modelId conventions.

    This is intentionally a *format* check only — it does not verify the model
    exists in any Bedrock account/region. It is used to loudly surface obviously
    malformed ids (missing the ``-vN:M`` version token) rather than silently
    letting every invoke_model call fail and masquerade as a GenAI success.
    """
    if not model_id:
        return False
    if model_id.startswith("arn:aws:bedrock:"):
        return True
    return bool(_BEDROCK_MODEL_ID_PATTERN.match(model_id))


def warn_if_invalid_model_id(model_id: str, *, context: str = "") -> bool:
    """Log a clear error when ``model_id`` does not look like a Bedrock modelId.

    Returns True if the id looks valid, False (after logging an error) otherwise.
    """
    if is_valid_bedrock_model_id(model_id):
        return True
    where = f" ({context})" if context else ""
    logger.error(
        f"Configured Bedrock model id '{model_id}'{where} does not match the expected "
        "Bedrock modelId format '<provider>.<model-name>-v<N>:<M>' "
        "(e.g. 'anthropic.claude-3-5-sonnet-20240620-v1:0'). "
        "invoke_model calls will fail and requirements analysis will fall back to the "
        "deterministic analyzer. Set MDAA_LLM_MODEL to a valid Bedrock modelId."
    )
    return False


class GuardrailRequiredError(RuntimeError):
    """Raised when no Bedrock Guardrail is configured and no opt-out is set.

    Callers that invoke Bedrock already fall back to a deterministic
    (non-LLM) analysis path on any exception, so raising here degrades
    gracefully to that existing fallback rather than crashing the request.
    """


class GenAIFeature(Enum):
    """Individual GenAI features that can be toggled."""

    REQUIREMENTS_ANALYSIS = "requirements_analysis"
    POLICY_GENERATION = "policy_generation"


@dataclass
class GenAIStatus:
    """Current status of GenAI features."""

    globally_enabled: bool
    requirements_analysis_enabled: bool
    policy_generation_enabled: bool
    active_model: str
    fallback_model: str
    ai_opt_out: bool


class GenAIConfig:
    """
    Centralized GenAI configuration and kill switch management.

    Supports:
    - Global disable of all GenAI functionality
    - Per-feature disable (requirements analysis, policy generation)
    - Model switching (primary + fallback)
    - AI opt-out policy compliance
    - Runtime state changes without restart
    """

    _ENV_GLOBAL_ENABLED = "MDAA_GENAI_ENABLED"
    _ENV_POLICY_GEN_ENABLED = "MDAA_GENAI_POLICY_GENERATION_ENABLED"
    _ENV_REQ_ANALYSIS_ENABLED = "MDAA_GENAI_REQUIREMENTS_ANALYSIS_ENABLED"
    _ENV_MODEL = "MDAA_LLM_MODEL"
    _ENV_FALLBACK_MODEL = "MDAA_LLM_FALLBACK_MODEL"
    _ENV_AI_OPT_OUT = "MDAA_AI_OPT_OUT"
    # Amazon Bedrock Guardrail applied to every model invocation (profanity /
    # content filters). The guardrail resource is declared in IaC
    # (infra/bedrock-guardrail.yaml); the deployer wires its id/version here.
    _ENV_GUARDRAIL_ID = "MDAA_BEDROCK_GUARDRAIL_ID"
    _ENV_GUARDRAIL_VERSION = "MDAA_BEDROCK_GUARDRAIL_VERSION"
    # Explicit, audited opt-out for running WITHOUT a guardrail. Fails closed
    # (refuses to invoke Bedrock) when MDAA_BEDROCK_GUARDRAIL_ID is unset
    # unless an operator sets this — intended only for local/stdio dev runs
    # with no guardrail stack deployed. Default "false" so the content-safety
    # control cannot be silently bypassed by omission (CWE-636/CWE-693).
    _ENV_GUARDRAIL_OPTIONAL = "MDAA_GUARDRAIL_OPTIONAL"

    # Cross-region inference-profile ids verified against the Bedrock catalog
    # (us-east-1 / us-west-2). The ``us.`` prefix selects the US CROSS-REGION
    # inference profile: Bedrock may route and process a request in any US
    # region within that profile, not only the deployment region.
    # A deployer that requires strict in-region
    # processing MUST override MDAA_LLM_MODEL / MDAA_LLM_FALLBACK_MODEL with a
    # region-specific (non-cross-region-profile) model id instead of relying on
    # this default. The ``global.`` prefix is an even broader cross-region
    # profile (spans regions outside the US) and must not be used without
    # explicit sign-off. ``eu.``/``apac.`` are narrower cross-region profiles
    # scoped to their respective geographies, still multi-region within that
    # geography.
    _DEFAULT_MODEL = "us.anthropic.claude-sonnet-5"
    _DEFAULT_FALLBACK_MODEL = "us.anthropic.claude-haiku-4-5-20251001-v1:0"

    def __init__(self):
        self._runtime_overrides: dict[str, bool] = {}
        # The incident runbook's verify step greps for a GenAI state
        # line. This is the one that's actually reachable at startup — unlike
        # disable_genai()'s "Andon Cord pulled" message, which no code calls.
        logger.info(
            "GenAI effective state: enabled="
            f"{self.is_genai_enabled()}, ai_opt_out={self.is_ai_opt_out()}"
        )

    def is_genai_enabled(self) -> bool:
        """Check if GenAI is globally enabled."""
        if "global" in self._runtime_overrides:
            return self._runtime_overrides["global"]
        return os.environ.get(self._ENV_GLOBAL_ENABLED, "true").lower() == "true"

    def is_feature_enabled(self, feature: GenAIFeature) -> bool:
        """Check if a specific GenAI feature is enabled.

        AI opt-out is a hard, global gate checked here before any
        per-feature flag: a caller that has set MDAA_AI_OPT_OUT=true must not
        reach Bedrock through any GenAI feature, not just the ones that
        happened to add their own opt-out check at the call site.
        """
        if self.is_ai_opt_out():
            return False
        if not self.is_genai_enabled():
            return False

        # Check runtime override
        if feature.value in self._runtime_overrides:
            return self._runtime_overrides[feature.value]

        # Check environment variable
        if feature == GenAIFeature.REQUIREMENTS_ANALYSIS:
            return os.environ.get(self._ENV_REQ_ANALYSIS_ENABLED, "true").lower() == "true"
        elif feature == GenAIFeature.POLICY_GENERATION:
            return os.environ.get(self._ENV_POLICY_GEN_ENABLED, "true").lower() == "true"

        return True

    def is_ai_opt_out(self) -> bool:
        """Check if AI opt-out is enabled (data should not be sent to AI services)."""
        return os.environ.get(self._ENV_AI_OPT_OUT, "false").lower() == "true"

    def get_active_model(self) -> str:
        """Get the currently configured model ID."""
        return os.environ.get(self._ENV_MODEL, self._DEFAULT_MODEL)

    def get_fallback_model(self) -> str:
        """Get the fallback model ID."""
        return os.environ.get(self._ENV_FALLBACK_MODEL, self._DEFAULT_FALLBACK_MODEL)

    def get_guardrail_id(self) -> str:
        """Return the configured Bedrock Guardrail id, or empty string if unset."""
        return os.environ.get(self._ENV_GUARDRAIL_ID, "").strip()

    def get_guardrail_version(self) -> str:
        """Return the Guardrail version to apply (default 'DRAFT')."""
        return os.environ.get(self._ENV_GUARDRAIL_VERSION, "DRAFT").strip() or "DRAFT"

    def is_guardrail_optional(self) -> bool:
        """Return True if the operator explicitly opted out of requiring a guardrail."""
        return os.environ.get(self._ENV_GUARDRAIL_OPTIONAL, "false").strip().lower() == "true"

    def _require_guardrail_id(self) -> str:
        """Return the configured guardrail id, or fail closed if none is set.

        The guardrail is a content-safety control (profanity/content filters,
        PII redaction, denied-topics) applied to every Bedrock invocation on
        user-supplied input. Omitting it must not silently let the call
        proceed unfiltered (CWE-636/CWE-693): by default, an unset
        MDAA_BEDROCK_GUARDRAIL_ID refuses to invoke Bedrock. The AgentCore
        container deployment (infra/mdaa-mcp-runtime.yaml) wires
        MDAA_BEDROCK_GUARDRAIL_ID automatically via an SSM dynamic reference to
        infra/bedrock-guardrail.yaml's output, so this never fires there
        (deploying the runtime stack before the guardrail stack fails closed
        instead). For local/stdio dev runs with no guardrail stack deployed,
        set MDAA_GUARDRAIL_OPTIONAL=true to explicitly proceed without one;
        every such call is logged as a WARNING so the gap is observable, not
        silent. Callers that invoke Bedrock already fall back to a
        deterministic (non-LLM) path on any exception, so raising here
        degrades gracefully rather than crashing the request.
        """
        guardrail_id = self.get_guardrail_id()
        if guardrail_id:
            return guardrail_id
        if self.is_guardrail_optional():
            logger.warning(
                "Invoking Bedrock WITHOUT a content-safety guardrail "
                f"({self._ENV_GUARDRAIL_ID} is unset, {self._ENV_GUARDRAIL_OPTIONAL}=true)."
            )
            return ""
        raise GuardrailRequiredError(
            f"{self._ENV_GUARDRAIL_ID} is not set. Refusing to invoke Bedrock without a "
            "content-safety guardrail. Set it to a deployed guardrail id, or set "
            f"{self._ENV_GUARDRAIL_OPTIONAL}=true to explicitly proceed without one "
            "(local/dev only)."
        )

    def get_guardrail_converse_kwargs(self) -> dict:
        """Guardrail kwargs for the Bedrock ``converse`` API.

        Returns ``{"guardrailConfig": {...}}`` when a guardrail id is
        configured. Raises :class:`GuardrailRequiredError` when unset unless
        MDAA_GUARDRAIL_OPTIONAL=true (see :meth:`_require_guardrail_id`).
        """
        guardrail_id = self._require_guardrail_id()
        if not guardrail_id:
            return {}
        return {
            "guardrailConfig": {
                "guardrailIdentifier": guardrail_id,
                "guardrailVersion": self.get_guardrail_version(),
            }
        }

    def get_guardrail_invoke_kwargs(self) -> dict:
        """Guardrail kwargs for the Bedrock ``invoke_model`` API.

        Returns top-level ``guardrailIdentifier``/``guardrailVersion`` kwargs
        when a guardrail id is configured. Raises
        :class:`GuardrailRequiredError` when unset unless
        MDAA_GUARDRAIL_OPTIONAL=true (see :meth:`_require_guardrail_id`).
        """
        guardrail_id = self._require_guardrail_id()
        if not guardrail_id:
            return {}
        return {
            "guardrailIdentifier": guardrail_id,
            "guardrailVersion": self.get_guardrail_version(),
        }

    def get_status(self) -> GenAIStatus:
        """Get current status of all GenAI features."""
        return GenAIStatus(
            globally_enabled=self.is_genai_enabled(),
            requirements_analysis_enabled=self.is_feature_enabled(
                GenAIFeature.REQUIREMENTS_ANALYSIS
            ),
            policy_generation_enabled=self.is_feature_enabled(GenAIFeature.POLICY_GENERATION),
            active_model=self.get_active_model(),
            fallback_model=self.get_fallback_model(),
            ai_opt_out=self.is_ai_opt_out(),
        )

    def disable_genai(self, reason: str = "Manual disable") -> None:
        """
        Andon cord: Disable all GenAI functionality at runtime.

        This is the emergency kill switch. The application continues to
        function using deterministic fallbacks.
        """
        self._runtime_overrides["global"] = False
        logger.warning(f"GenAI DISABLED (Andon Cord pulled): {reason}")

    def enable_genai(self) -> None:
        """Re-enable GenAI functionality after andon cord reset."""
        self._runtime_overrides.pop("global", None)
        logger.info("GenAI re-enabled")

    def disable_feature(self, feature: GenAIFeature, reason: str = "") -> None:
        """Disable a specific GenAI feature at runtime."""
        self._runtime_overrides[feature.value] = False
        logger.warning(f"GenAI feature '{feature.value}' disabled: {reason}")

    def enable_feature(self, feature: GenAIFeature) -> None:
        """Re-enable a specific GenAI feature."""
        self._runtime_overrides.pop(feature.value, None)
        logger.info(f"GenAI feature '{feature.value}' re-enabled")

    def switch_model(self, model_id: str) -> None:
        """Switch to a different model at runtime."""
        os.environ[self._ENV_MODEL] = model_id
        logger.info(f"GenAI model switched to: {model_id}")

    def rollback_model(self) -> None:
        """Roll back to the fallback model."""
        fallback = self.get_fallback_model()
        self.switch_model(fallback)
        logger.warning(f"GenAI model rolled back to fallback: {fallback}")


# Singleton instance
genai_config = GenAIConfig()


def get_genai_disabled_response(feature: str) -> dict:
    """
    Standard response when GenAI is disabled.

    Returns a user-friendly message explaining that GenAI functionality
    is currently disabled and the system is operating in deterministic mode.
    """
    return {
        "status": "genai_disabled",
        "message": (
            f"GenAI-powered {feature} is currently disabled. "
            "The system is operating in deterministic mode using rule-based analysis. "
            "Results may be less nuanced but are fully predictable. "
            "Contact your administrator if you believe this is an error."
        ),
        "fallback_active": True,
    }
