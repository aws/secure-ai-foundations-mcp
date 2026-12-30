# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Tests for the issue/bug/feature intake → config proposal
(``app.tools.issue_intake``) and its MCP tool wrapper.

The (A) end-to-end proposal test initializes the module index + capability mapper
(from the on-disk registry cache) and scores against the REAL Secure AI Foundations repo's starter
kits, forcing the deterministic regex analyzer (no Bedrock). It is skipped when
neither the registry cache nor the real repo is present.
"""

import os
from pathlib import Path

import pytest
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

import app.config_server as config_server
from app.config_server import ServerInitState, load_tools
from app.tools.issue_intake import propose_config_from_issue

REPO_ROOT = Path(__file__).resolve().parents[2]
REGISTRY_DIR = REPO_ROOT / ".cache" / "registry_data"
# Set MDAA_REPO_LOCATION to a local aws/secure-ai-foundations checkout to run real-repo tests.
REAL_REPO = Path(os.environ.get("MDAA_REPO_LOCATION") or "/nonexistent")

PASTED_ISSUE = (
    "Our team keeps losing track of data lineage and can't query our S3 data with "
    "SQL; we need a governed data lake with Glue cataloging and Athena access."
)


@pytest.fixture()
def _regex_analyzer(monkeypatch):
    """Force the deterministic regex analyzer so no Bedrock call is made."""
    monkeypatch.setenv("MDAA_USE_LLM_ANALYZER", "false")
    monkeypatch.delenv("MDAA_AI_OPT_OUT", raising=False)
    yield


@pytest.fixture()
def _real_registry(_regex_analyzer):
    """Load the module index + capability mapper singletons for real scoring."""
    if not (REGISTRY_DIR / "module_index.json").exists():
        pytest.skip("registry cache not present; run the ingestion/startup once")
    if not REAL_REPO.exists():
        pytest.skip("real Secure AI Foundations repo not present")

    from ingestion.capability_mapper import load_or_build_capability_mapper
    from ingestion.module_index import load_or_build_module_index

    module_index = load_or_build_module_index(
        repo_location=str(REAL_REPO), registry_dir=str(REGISTRY_DIR)
    )
    load_or_build_capability_mapper(
        module_index, json_path=str(REGISTRY_DIR / "capability_mapping.json")
    )
    yield


# --------------------------------------------------------------------------- #
# (A) end-to-end proposal
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_proposal_returns_decision_and_sensible_modules(_real_registry):
    result = await propose_config_from_issue(PASTED_ISSUE, repo_location=str(REAL_REPO))

    assert result["status"] == "success"
    assert result["input_modality"] == "issue_text"

    # A concrete downstream decision the recommend→generate workflow can follow.
    decision = result["recommendation"]["decision"]
    assert decision.get("action") in {"use_starter_kit", "offer_extension", "build_custom"}
    assert decision.get("tool") in {
        "generate_config_tool",
        "generate_custom_config_tool",
        None,  # offer_extension carries if_as_is/if_extend instead of a single tool
    }

    # The datalake-flavored request should surface a sensible kit or module set.
    if decision["action"] == "build_custom":
        assert decision["resolved_modules"], "expected resolved modules for a data-lake request"
    else:
        assert result["recommendation"]["recommendations"], "expected at least one kit"

    # Regex analyzer means genai was NOT used — disclosure must be honest.
    assert result["ai_disclosure"]["genai_used"] is False
    assert result["next_step"]


@pytest.mark.asyncio
async def test_empty_issue_raises_valueerror(_regex_analyzer):
    with pytest.raises(ValueError):
        await propose_config_from_issue("   ")


# --------------------------------------------------------------------------- #
# tool-level
# --------------------------------------------------------------------------- #
class TestProposeConfigFromIssueTool:
    def teardown_method(self):
        config_server._INIT_STATE = ServerInitState()

    async def _get_tool(self, name):
        mcp = FastMCP(name="test")
        load_tools(mcp)
        return await mcp.get_tool(name)

    @pytest.mark.asyncio
    async def test_guard_when_degraded(self):
        config_server._INIT_STATE = ServerInitState(reasons=["repository unavailable"])
        tool = await self._get_tool("propose_config_from_issue_tool")
        with pytest.raises(ToolError) as exc:
            await tool.fn(issue_text=PASTED_ISSUE)
        assert "not fully initialized" in str(exc.value)

    @pytest.mark.asyncio
    async def test_empty_input_raises_toolerror(self):
        config_server._INIT_STATE = ServerInitState(
            repo_location_ok=True,
            module_index_ok=True,
            schema_manager_ok=True,
            capability_mapper_ok=True,
            placeholder_mapper_ok=True,
        )
        tool = await self._get_tool("propose_config_from_issue_tool")
        with pytest.raises(ToolError):
            await tool.fn(issue_text="")

    @pytest.mark.asyncio
    async def test_delegates_to_helper(self, monkeypatch):
        config_server._INIT_STATE = ServerInitState(
            repo_location_ok=True,
            module_index_ok=True,
            schema_manager_ok=True,
            capability_mapper_ok=True,
            placeholder_mapper_ok=True,
        )

        async def fake_propose(issue_text, repo_location=None):
            assert issue_text == PASTED_ISSUE
            return {"status": "success", "input_modality": "issue_text"}

        monkeypatch.setattr(config_server, "propose_config_from_issue_fn", fake_propose)
        tool = await self._get_tool("propose_config_from_issue_tool")
        result = await tool.fn(issue_text=PASTED_ISSUE)
        assert result["status"] == "success"
