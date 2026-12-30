# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Coverage for the architecture-diagram (multimodal) analysis path.

Exercises the analyzer's ``analyze_diagram`` and the ``analyze_architecture_diagram_tool``
MCP tool. No live Bedrock is used — the Converse call is mocked, so no AWS
credentials are required. Live Bedrock vision verification still requires creds.
"""

import base64
import json
from pathlib import Path

import pytest
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from app import config_server
from app.config_server import ServerInitState, load_tools
from app.utils.genai_security import MAX_IMAGE_SIZE_BYTES
from app.utils.llm_requirements_analyzer import LLMRequirementsAnalyzer


@pytest.fixture(autouse=True)
def _guardrail_optional(monkeypatch):
    """This module exercises diagram-analysis logic against a mocked Bedrock
    client, not guardrail enforcement, so opt out of the (secure-by-default)
    requirement that a guardrail id be configured."""
    monkeypatch.setenv("MDAA_GUARDRAIL_OPTIONAL", "true")


# A syntactically valid Bedrock modelId so the analyzer passes its format gate
# and we exercise the runtime path instead of the pre-check path.
VALID_MODEL_ID = "anthropic.claude-3-5-sonnet-20240620-v1:0"

# A real sample architecture diagram to use as image bytes where handy.
# Committed in-repo fixture so the tests are portable (available in CI).
SAMPLE_DIAGRAM = Path(__file__).parent.parent / "test_prompts" / "sample_arch_diagram.png"


class _FakeConverseClient:
    """Stand-in Bedrock client whose converse returns a canned JSON payload."""

    def __init__(self, payload: dict):
        self._payload = payload
        self.calls: list[dict] = []

    def converse(self, **kwargs):
        self.calls.append(kwargs)
        return {"output": {"message": {"content": [{"text": json.dumps(self._payload)}]}}}


class _BoomConverseClient:
    """Stand-in Bedrock client whose converse always fails."""

    def converse(self, **_kwargs):
        raise RuntimeError("bedrock converse unavailable")


def _analyzer_with(client) -> LLMRequirementsAnalyzer:
    analyzer = LLMRequirementsAnalyzer(model_id=VALID_MODEL_ID)
    analyzer.bedrock = client
    return analyzer


def _sample_image_bytes() -> bytes:
    return SAMPLE_DIAGRAM.read_bytes()


# --- (a) in-allowlist services/use-cases -> llm result, filtered + clamped ---


def test_analyze_diagram_returns_llm_analysis():
    payload = {
        "aws_services": ["S3", "glue", "ATHENA"],  # mixed casing accepted
        "use_cases": ["data_lake", "data_governance"],
        "identified_patterns": ["medallion_architecture"],
        "complexity_level": "high",
        "confidence_score": 1.4,  # out of range -> must clamp to 1.0
        "extracted_keywords": ["lake", "catalog"],
    }
    analyzer = _analyzer_with(_FakeConverseClient(payload))

    analysis = analyzer.analyze_diagram(_sample_image_bytes(), "image/png", "a data lake")

    assert analysis.analysis_method == "llm"
    assert analysis.fallback_reason is None
    assert "S3" in analysis.aws_services
    assert "GLUE" in analysis.aws_services  # normalized to canonical casing
    assert "ATHENA" in analysis.aws_services
    assert analysis.use_cases == ["data_lake", "data_governance"]
    assert analysis.identified_patterns == ["medallion_architecture"]
    assert analysis.confidence_score == 1.0  # clamped


# --- (b) out-of-allowlist service dropped ---


def test_analyze_diagram_drops_out_of_allowlist_service():
    payload = {
        "aws_services": ["S3", "MADE_UP_SERVICE"],
        "use_cases": ["data_lake", "not_a_use_case"],
        "complexity_level": "medium",
        "confidence_score": 0.8,
    }
    analyzer = _analyzer_with(_FakeConverseClient(payload))

    analysis = analyzer.analyze_diagram(_sample_image_bytes(), "image/png")

    assert "S3" in analysis.aws_services
    assert "MADE_UP_SERVICE" not in analysis.aws_services
    assert analysis.use_cases == ["data_lake"]


# --- (c) GenAI disabled + Bedrock error -> honest unavailable, no crash ---


def test_analyze_diagram_genai_disabled_is_unavailable(monkeypatch):
    monkeypatch.setenv("MDAA_GENAI_REQUIREMENTS_ANALYSIS_ENABLED", "false")
    # Even with a working (fake) client present, the kill switch must win.
    analyzer = _analyzer_with(_FakeConverseClient({"aws_services": ["S3"]}))

    analysis = analyzer.analyze_diagram(_sample_image_bytes(), "image/png")

    assert analysis.analysis_method == "diagram_unavailable"
    assert analysis.aws_services == []
    assert analysis.confidence_score == 0.0
    assert "disabled" in (analysis.fallback_reason or "").lower()


def test_analyze_diagram_bedrock_error_is_unavailable():
    analyzer = _analyzer_with(_BoomConverseClient())

    analysis = analyzer.analyze_diagram(_sample_image_bytes(), "image/png")

    assert analysis.analysis_method == "diagram_unavailable"
    assert analysis.fallback_reason
    assert analysis.aws_services == []


def test_response_builder_reports_genai_false_for_unavailable():
    from app.tools.requirements import _build_analysis_response

    analyzer = _analyzer_with(_BoomConverseClient())
    analysis = analyzer.analyze_diagram(_sample_image_bytes(), "image/png")

    resp = _build_analysis_response(analyzer, analysis)

    assert resp["ai_disclosure"]["genai_used"] is False
    assert resp["ai_disclosure"]["model"] is None
    assert resp["degraded"] is True
    assert resp["analysis"]["analysis_method"] == "diagram_unavailable"


# --- (d) oversized / wrong media-type image rejected cleanly ---


def test_analyze_diagram_rejects_wrong_media_type():
    analyzer = _analyzer_with(_FakeConverseClient({"aws_services": ["S3"]}))

    analysis = analyzer.analyze_diagram(b"\x89PNG fake bytes", "image/gif")

    assert analysis.analysis_method == "diagram_unavailable"
    assert "image" in (analysis.fallback_reason or "").lower()


def test_analyze_diagram_rejects_oversized_image():
    analyzer = _analyzer_with(_FakeConverseClient({"aws_services": ["S3"]}))
    oversized = b"\x00" * (MAX_IMAGE_SIZE_BYTES + 1)

    analysis = analyzer.analyze_diagram(oversized, "image/png")

    assert analysis.analysis_method == "diagram_unavailable"
    assert "image" in (analysis.fallback_reason or "").lower()


# --- (e) tool-level: shape parity + clean error on bad base64 ---


class TestDiagramTool:
    def teardown_method(self):
        config_server._INIT_STATE = ServerInitState()

    def _healthy(self):
        config_server._INIT_STATE = ServerInitState(
            repo_location_ok=True,
            module_index_ok=True,
            schema_manager_ok=True,
            capability_mapper_ok=True,
            placeholder_mapper_ok=True,
        )

    async def _get_tool(self, name):
        mcp = FastMCP(name="test")
        load_tools(mcp)
        return await mcp.get_tool(name)

    @pytest.mark.asyncio
    async def test_tool_returns_analyze_requirements_shape(self, monkeypatch):
        self._healthy()

        payload = {
            "aws_services": ["S3", "GLUE"],
            "use_cases": ["data_lake"],
            "complexity_level": "medium",
            "confidence_score": 0.9,
        }
        monkeypatch.setattr(
            "app.tools.requirements._create_diagram_analyzer",
            lambda: _analyzer_with(_FakeConverseClient(payload)),
        )

        diagram_tool = await self._get_tool("analyze_architecture_diagram_tool")
        image_b64 = base64.b64encode(_sample_image_bytes()).decode("ascii")
        result = await diagram_tool.fn(image_base64=image_b64, media_type="image/png")

        # Shape parity: build a text-path response with the same shared builder
        # and confirm the two responses expose the identical top-level shape.
        from app.tools import requirements as req_mod

        text_analyzer = _analyzer_with(_FakeConverseClient(payload))
        text_analysis = text_analyzer.analyze_requirements("a data lake with S3 and Glue")
        text_response = req_mod._build_analysis_response(text_analyzer, text_analysis)

        assert set(result.keys()) == set(text_response.keys())
        assert set(result["analysis"].keys()) == set(text_response["analysis"].keys())
        assert set(result["ai_disclosure"].keys()) == set(text_response["ai_disclosure"].keys())
        assert result["analysis"]["analysis_method"] == "llm"
        assert result["ai_disclosure"]["genai_used"] is True
        assert "S3" in result["analysis"]["aws_services"]

    @pytest.mark.asyncio
    async def test_tool_raises_on_bad_base64(self):
        self._healthy()
        tool = await self._get_tool("analyze_architecture_diagram_tool")

        with pytest.raises(ToolError) as exc:
            await tool.fn(image_base64="!!!not-valid-base64!!!", media_type="image/png")
        assert "base64" in str(exc.value).lower()

    @pytest.mark.asyncio
    async def test_tool_raises_when_no_image(self):
        self._healthy()
        tool = await self._get_tool("analyze_architecture_diagram_tool")

        with pytest.raises(ToolError) as exc:
            await tool.fn()
        assert "image" in str(exc.value).lower()

    @pytest.mark.asyncio
    async def test_tool_guarded_by_require_initialized(self):
        config_server._INIT_STATE = ServerInitState(reasons=["repository unavailable"])
        tool = await self._get_tool("analyze_architecture_diagram_tool")

        with pytest.raises(ToolError) as exc:
            await tool.fn(image_base64="", media_type="image/png")
        assert "not fully initialized" in str(exc.value)
