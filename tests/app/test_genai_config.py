# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Security tests for GenAI andon cord / kill switch controls."""

import pytest

from app.utils.genai_config import GenAIConfig, GenAIFeature, GuardrailRequiredError


class TestAndonCord:
    """Verify the GenAI kill switch (andon cord) works correctly."""

    def test_global_disable(self, monkeypatch):
        monkeypatch.setenv("MDAA_GENAI_ENABLED", "false")
        config = GenAIConfig()
        assert config.is_genai_enabled() is False
        assert config.is_feature_enabled(GenAIFeature.POLICY_GENERATION) is False
        assert config.is_feature_enabled(GenAIFeature.REQUIREMENTS_ANALYSIS) is False

    def test_global_enable_default(self, monkeypatch):
        monkeypatch.delenv("MDAA_GENAI_ENABLED", raising=False)
        config = GenAIConfig()
        assert config.is_genai_enabled() is True

    def test_per_feature_disable_policy_generation(self, monkeypatch):
        monkeypatch.setenv("MDAA_GENAI_ENABLED", "true")
        monkeypatch.setenv("MDAA_GENAI_POLICY_GENERATION_ENABLED", "false")
        config = GenAIConfig()
        assert config.is_genai_enabled() is True
        assert config.is_feature_enabled(GenAIFeature.POLICY_GENERATION) is False
        assert config.is_feature_enabled(GenAIFeature.REQUIREMENTS_ANALYSIS) is True

    def test_per_feature_disable_requirements_analysis(self, monkeypatch):
        monkeypatch.setenv("MDAA_GENAI_ENABLED", "true")
        monkeypatch.setenv("MDAA_GENAI_REQUIREMENTS_ANALYSIS_ENABLED", "false")
        config = GenAIConfig()
        assert config.is_feature_enabled(GenAIFeature.REQUIREMENTS_ANALYSIS) is False
        assert config.is_feature_enabled(GenAIFeature.POLICY_GENERATION) is True


class TestAIOptOut:
    """Verify AI opt-out policy is respected."""

    def test_opt_out_enabled(self, monkeypatch):
        monkeypatch.setenv("MDAA_AI_OPT_OUT", "true")
        config = GenAIConfig()
        status = config.get_status()
        assert status.ai_opt_out is True

    def test_opt_out_disabled_by_default(self, monkeypatch):
        monkeypatch.delenv("MDAA_AI_OPT_OUT", raising=False)
        config = GenAIConfig()
        status = config.get_status()
        assert status.ai_opt_out is False

    def test_opt_out_blocks_policy_generation_even_when_feature_flag_is_on(self, monkeypatch):
        # Opt-out must be a hard gate on every GenAI feature, not just
        # the requirements-analysis path that happened to check it separately.
        monkeypatch.setenv("MDAA_AI_OPT_OUT", "true")
        monkeypatch.setenv("MDAA_GENAI_ENABLED", "true")
        monkeypatch.setenv("MDAA_GENAI_POLICY_GENERATION_ENABLED", "true")
        config = GenAIConfig()
        assert config.is_feature_enabled(GenAIFeature.POLICY_GENERATION) is False
        assert config.is_feature_enabled(GenAIFeature.REQUIREMENTS_ANALYSIS) is False


class TestModelConfiguration:
    """Verify model switching and fallback behavior."""

    def test_custom_model(self, monkeypatch):
        monkeypatch.setenv("MDAA_LLM_MODEL", "anthropic.claude-v3-haiku")
        config = GenAIConfig()
        status = config.get_status()
        assert status.active_model == "anthropic.claude-v3-haiku"

    def test_fallback_model(self, monkeypatch):
        monkeypatch.setenv("MDAA_LLM_FALLBACK_MODEL", "anthropic.claude-v2")
        config = GenAIConfig()
        status = config.get_status()
        assert status.fallback_model == "anthropic.claude-v2"


class TestBedrockGuardrail:
    """Verify the Bedrock Guardrail is applied when configured, and
    fails closed (refuses to invoke Bedrock) when unset unless the operator
    explicitly opts out via MDAA_GUARDRAIL_OPTIONAL=true."""

    def test_unset_guardrail_fails_closed_by_default(self, monkeypatch):
        monkeypatch.delenv("MDAA_BEDROCK_GUARDRAIL_ID", raising=False)
        monkeypatch.delenv("MDAA_GUARDRAIL_OPTIONAL", raising=False)
        config = GenAIConfig()
        assert config.get_guardrail_id() == ""
        with pytest.raises(GuardrailRequiredError):
            config.get_guardrail_converse_kwargs()
        with pytest.raises(GuardrailRequiredError):
            config.get_guardrail_invoke_kwargs()

    def test_unset_guardrail_allowed_with_explicit_opt_out(self, monkeypatch):
        monkeypatch.delenv("MDAA_BEDROCK_GUARDRAIL_ID", raising=False)
        monkeypatch.setenv("MDAA_GUARDRAIL_OPTIONAL", "true")
        config = GenAIConfig()
        assert config.get_guardrail_converse_kwargs() == {}
        assert config.get_guardrail_invoke_kwargs() == {}

    def test_converse_kwargs_when_configured(self, monkeypatch):
        monkeypatch.setenv("MDAA_BEDROCK_GUARDRAIL_ID", "gr-abc123")
        monkeypatch.setenv("MDAA_BEDROCK_GUARDRAIL_VERSION", "3")
        config = GenAIConfig()
        assert config.get_guardrail_converse_kwargs() == {
            "guardrailConfig": {"guardrailIdentifier": "gr-abc123", "guardrailVersion": "3"}
        }

    def test_invoke_kwargs_when_configured(self, monkeypatch):
        monkeypatch.setenv("MDAA_BEDROCK_GUARDRAIL_ID", "gr-abc123")
        monkeypatch.delenv("MDAA_BEDROCK_GUARDRAIL_VERSION", raising=False)
        config = GenAIConfig()
        # Version defaults to DRAFT when unset.
        assert config.get_guardrail_invoke_kwargs() == {
            "guardrailIdentifier": "gr-abc123",
            "guardrailVersion": "DRAFT",
        }

    def test_blank_id_is_treated_as_unset(self, monkeypatch):
        monkeypatch.setenv("MDAA_BEDROCK_GUARDRAIL_ID", "   ")
        monkeypatch.setenv("MDAA_GUARDRAIL_OPTIONAL", "true")
        config = GenAIConfig()
        assert config.get_guardrail_id() == ""
        assert config.get_guardrail_invoke_kwargs() == {}
