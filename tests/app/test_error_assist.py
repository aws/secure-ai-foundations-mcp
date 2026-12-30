# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Tests for the reported-error → fix assistant (``app.tools.error_assist``) and its
MCP tool wrapper.

Covers PASTED-text classification (no synth), schema-validator corroboration when
a real config path is supplied, and tool-level guards (empty input → ToolError,
``_require_initialized`` honored).
"""

import os
import textwrap
from pathlib import Path

import pytest
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

import app.config_server as config_server
from app.config_server import ServerInitState, load_tools
from app.tools.error_assist import _load_config, diagnose_error_text

# Set MDAA_REPO_LOCATION to a local aws/secure-ai-foundations checkout to run real-repo tests.
REAL_REPO = Path(os.environ.get("MDAA_REPO_LOCATION") or "/nonexistent")


# --------------------------------------------------------------------------- #
# (B) pure text classification
# --------------------------------------------------------------------------- #
def test_missing_required_field_is_classified_with_module_and_field():
    error = "Error: module '@aws-mdaa/datalake' config missing required property 'roles'"
    result = diagnose_error_text(error)

    assert result["status"] == "success"
    assert result["finding_count"] >= 1
    finding = result["findings"][0]
    assert finding["category"] == "missing_required_field"
    assert finding["module"] == "@aws-mdaa/datalake"
    assert finding["field"] == "roles"
    # A concrete, actionable fix mentioning the field and the add path.
    assert "roles" in finding["proposed_fix"]
    assert "add_module_to_config" in finding["proposed_fix"]
    assert finding["source"] == "error_text"


def test_module_not_found_is_classified():
    error = "Error: Cannot find module '@aws-mdaa/typo'"
    result = diagnose_error_text(error)

    finding = result["findings"][0]
    assert finding["category"] == "module_not_found"
    assert finding["module"] == "@aws-mdaa/typo"
    assert "list_modules_tool" in finding["proposed_fix"]


def test_jsonschema_required_property_is_classified(tmp_path):
    """jsonschema phrasing classifies as missing_required_field with the field."""
    result = diagnose_error_text("'organization' is a required property")
    finding = result["findings"][0]
    assert finding["category"] == "missing_required_field"
    assert finding["field"] == "organization"


def test_raw_message_preserves_dangerous_looking_tokens():
    """Pasted stack-trace tokens (eval(, subprocess) are echoed intact."""
    error = "TypeError\n    at eval (vm.js:1)\n  subprocess.run failed in exec( )"
    result = diagnose_error_text(error)
    raw = result["findings"][0]["raw_message"]
    assert "eval (" in raw
    assert "subprocess" in raw
    assert "exec(" in raw
    # The escaping transform must NOT have run on the echoed text.
    assert "eval_blocked" not in raw
    assert "subprocess_blocked" not in raw


def test_load_config_handles_non_utf8(tmp_path):
    """_load_config degrades to {} on a non-UTF-8 file rather than raising."""
    config = tmp_path / "mdaa.yaml"
    config.write_bytes(b"organization: \xff\n")
    assert _load_config(str(config)) == {}


def test_empty_and_whitespace_input_raise_valueerror():
    with pytest.raises(ValueError):
        diagnose_error_text("")
    with pytest.raises(ValueError):
        diagnose_error_text("   \n  ")


def test_nonexistent_config_path_does_not_crash():
    result = diagnose_error_text(
        "Error: Cannot find module '@aws-mdaa/typo'",
        config_path="/no/such/path/mdaa.yaml",
    )
    assert result["status"] == "success"
    assert result["config_validated"] is False
    assert result["finding_count"] >= 1


@pytest.mark.skipif(not REAL_REPO.exists(), reason="real Secure AI Foundations repo not present")
def test_schema_validator_corroborates_real_violation(tmp_path, monkeypatch):
    """A concrete unknown property under additionalProperties:false is corroborated."""
    # datalake schema is additionalProperties:false with required accessPolicies/buckets/roles.
    monkeypatch.setenv("MDAA_ALLOWED_CONFIG_DIRS", str(tmp_path))
    config = tmp_path / "mdaa.yaml"
    config.write_text(
        textwrap.dedent(
            """\
            domains:
              shared:
                environments:
                  dev:
                    modules:
                      datalake:
                        module_path: "@aws-mdaa/datalake"
                        module_config_data:
                          bogusUnknownField: "some-concrete-value"
            """
        )
    )

    result = diagnose_error_text(
        error_text="Error: schema validation reported an invalid property",
        config_path=str(config),
        repo_location=str(REAL_REPO),
    )
    assert result["config_validated"] is True
    validator_findings = [f for f in result["findings"] if f.get("source") == "schema_validator"]
    assert validator_findings, "expected the schema validator to corroborate a violation"
    assert any(f["category"] == "schema_violation" for f in validator_findings)
    assert any("@aws-mdaa/datalake" in str(f.get("module")) for f in validator_findings)


# --------------------------------------------------------------------------- #
# tool-level
# --------------------------------------------------------------------------- #
class TestDiagnoseErrorTextTool:
    def teardown_method(self):
        config_server._INIT_STATE = ServerInitState()

    async def _get_tool(self, name):
        mcp = FastMCP(name="test")
        load_tools(mcp)
        return await mcp.get_tool(name)

    def _healthy(self):
        config_server._INIT_STATE = ServerInitState(
            repo_location_ok=True,
            module_index_ok=True,
            schema_manager_ok=True,
            capability_mapper_ok=True,
            placeholder_mapper_ok=True,
        )

    @pytest.mark.asyncio
    async def test_guard_when_degraded(self):
        config_server._INIT_STATE = ServerInitState(reasons=["repository unavailable"])
        tool = await self._get_tool("diagnose_error_text_tool")
        with pytest.raises(ToolError) as exc:
            await tool.fn(error_text="Error: Cannot find module '@aws-mdaa/typo'")
        assert "not fully initialized" in str(exc.value)

    @pytest.mark.asyncio
    async def test_empty_input_raises_toolerror(self):
        self._healthy()
        tool = await self._get_tool("diagnose_error_text_tool")
        with pytest.raises(ToolError):
            await tool.fn(error_text="")

    @pytest.mark.asyncio
    async def test_happy_path_returns_findings(self):
        self._healthy()
        tool = await self._get_tool("diagnose_error_text_tool")
        result = await tool.fn(error_text="Error: Cannot find module '@aws-mdaa/typo'")
        assert result["status"] == "success"
        assert result["findings"][0]["category"] == "module_not_found"
