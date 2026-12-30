# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Coverage for finding #9: honest GenAI disclosure, observable regex fallback,
LLM-output validation (allowlist filtering + confidence clamping), and the
Bedrock model-id format sanity check.

No live Bedrock is used — the LLM path is simulated/mocked.
"""

import pytest

from app.utils import genai_config as gc
from app.utils.genai_config import is_valid_bedrock_model_id, warn_if_invalid_model_id
from app.utils.llm_requirements_analyzer import LLMRequirementsAnalyzer
from app.utils.requirements_analyzer import RequirementsAnalyzer

# A syntactically valid Bedrock modelId so the analyzer passes its format gate
# and we can exercise the runtime failure path instead of the pre-check path.
VALID_MODEL_ID = "anthropic.claude-3-5-sonnet-20240620-v1:0"


class _BoomBedrockClient:
    """Stand-in Bedrock client whose invoke_model always fails."""

    def invoke_model(self, **_kwargs):
        raise RuntimeError("bedrock unavailable")


# --- (a) LLM raises -> honest fallback signal + still returns regex analysis ---


def test_llm_failure_falls_back_with_observable_signal():
    analyzer = LLMRequirementsAnalyzer(model_id=VALID_MODEL_ID)
    analyzer.bedrock = _BoomBedrockClient()

    analysis = analyzer.analyze_requirements(
        "I want a data lake with S3 buckets and a Glue crawler"
    )

    # Provenance reflects what ACTUALLY ran (regex fallback), not that a client exists.
    assert analysis.analysis_method == "regex_fallback"
    assert analysis.fallback_reason
    # Still a usable deterministic analysis (does not crash / empty out).
    assert "S3" in analysis.aws_services


@pytest.mark.asyncio
async def test_tool_reports_genai_false_when_fallback_produced_result(monkeypatch):
    from app.tools import requirements as req_mod

    regex_analyzer = RequirementsAnalyzer()
    analysis = regex_analyzer.analyze_requirements("data lake with S3 and Glue")
    analysis.analysis_method = "regex_fallback"
    analysis.fallback_reason = "LLM call/parse failed: boom"

    monkeypatch.setattr(req_mod, "get_or_create_analysis", lambda _req: (regex_analyzer, analysis))

    resp = await req_mod.analyze_requirements("data lake with S3 and Glue")

    assert resp["ai_disclosure"]["genai_used"] is False
    assert resp["ai_disclosure"]["model"] is None
    assert resp["degraded"] is True
    assert resp["fallback_reason"] == "LLM call/parse failed: boom"
    assert resp["analysis"]["analysis_method"] == "regex_fallback"


@pytest.mark.asyncio
async def test_tool_reports_genai_true_when_llm_produced_result(monkeypatch):
    from app.tools import requirements as req_mod

    regex_analyzer = RequirementsAnalyzer()
    analysis = regex_analyzer.analyze_requirements("data lake with S3 and Glue")
    analysis.analysis_method = "llm"
    analysis.fallback_reason = None

    monkeypatch.setattr(req_mod, "get_or_create_analysis", lambda _req: (regex_analyzer, analysis))

    resp = await req_mod.analyze_requirements("data lake with S3 and Glue")

    assert resp["ai_disclosure"]["genai_used"] is True
    assert resp["ai_disclosure"]["model"] is not None
    assert resp["degraded"] is False


# --- (b) LLM output validation: out-of-allowlist values are filtered out ---


def test_build_analysis_filters_out_of_allowlist_values():
    analyzer = LLMRequirementsAnalyzer(model_id=VALID_MODEL_ID)
    parsed = {
        "aws_services": ["S3", "MADE_UP_SERVICE", "glue"],  # note lowercase glue
        "use_cases": ["data_lake", "not_a_real_use_case"],
        "identified_patterns": ["medallion_architecture", "totally_bogus"],
        "complexity_level": "medium",
        "confidence_score": 0.8,
    }

    analysis = analyzer._build_analysis("some requirements", parsed)

    assert "S3" in analysis.aws_services
    assert "GLUE" in analysis.aws_services  # normalized to canonical casing
    assert "MADE_UP_SERVICE" not in analysis.aws_services
    assert analysis.use_cases == ["data_lake"]
    assert analysis.identified_patterns == ["medallion_architecture"]


# --- (c) confidence_score clamped to [0.0, 1.0] ---


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (1.7, 1.0),
        (-0.2, 0.0),
        (0.5, 0.5),
        ("not a number", 0.5),
        (None, 0.5),
    ],
)
def test_clamp_confidence(raw, expected):
    assert LLMRequirementsAnalyzer._clamp_confidence(raw) == expected


def test_build_analysis_clamps_confidence():
    analyzer = LLMRequirementsAnalyzer(model_id=VALID_MODEL_ID)
    high = analyzer._build_analysis("x", {"confidence_score": 1.7})
    low = analyzer._build_analysis("x", {"confidence_score": -0.2})
    assert high.confidence_score == 1.0
    assert low.confidence_score == 0.0


# --- (d) Bedrock model-id sanity check ---


def test_model_id_format_validation():
    assert is_valid_bedrock_model_id("anthropic.claude-3-5-sonnet-20240620-v1:0") is True
    assert is_valid_bedrock_model_id("us.anthropic.claude-sonnet-4-20250514-v1:0") is True
    assert is_valid_bedrock_model_id("arn:aws:bedrock:us-east-1:123:inference-profile/x") is True
    # Current Anthropic ids dropped the legacy -vN:M version token; they are valid.
    assert is_valid_bedrock_model_id("us.anthropic.claude-sonnet-5") is True
    assert is_valid_bedrock_model_id("us.anthropic.claude-haiku-4-5-20251001-v1:0") is True
    # Structurally malformed ids (no provider segment) are rejected.
    assert is_valid_bedrock_model_id("claude-sonnet-5") is False
    assert is_valid_bedrock_model_id("anthropic") is False
    assert is_valid_bedrock_model_id("") is False


def test_warn_if_invalid_model_id_logs_error():
    records = []
    sink_id = gc.logger.add(lambda msg: records.append(msg.record), level="ERROR")
    try:
        assert warn_if_invalid_model_id("claude-sonnet-5") is False
        assert warn_if_invalid_model_id(VALID_MODEL_ID) is True
    finally:
        gc.logger.remove(sink_id)

    error_records = [r for r in records if r["level"].name == "ERROR"]
    assert len(error_records) == 1
    assert "does not match the expected" in error_records[0]["message"]


def test_analyzer_with_bad_model_id_falls_back_honestly():
    analyzer = LLMRequirementsAnalyzer(model_id="claude-sonnet-5")
    # Even with a (fake) bedrock client present, a malformed id must not pretend
    # the LLM ran.
    analyzer.bedrock = _BoomBedrockClient()
    analysis = analyzer.analyze_requirements("data lake with S3 and Glue")
    assert analysis.analysis_method == "regex_fallback"
    assert "not a valid Bedrock modelId" in (analysis.fallback_reason or "")
