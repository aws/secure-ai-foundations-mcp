# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Tests for Secure AI Foundations Configuration Server tools."""

import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.tools.config_validator import validate_config
from app.tools.requirements import analyze_requirements
from app.tools.starter_kits import get_starter_kits


# Test analyze_requirements tool
@pytest.mark.asyncio
async def test_analyze_requirements_basic():
    """Test analyze_requirements returns expected structure."""
    requirements = "I need a data lake with S3 buckets"

    # Mock the RequirementsAnalyzer
    with patch("app.tools.requirements.RequirementsAnalyzer") as MockAnalyzer:
        mock_analyzer = MockAnalyzer.return_value

        # Create a proper mock analysis object
        mock_analysis = MagicMock()
        mock_analysis.confidence_score = 0.8
        mock_analysis.original_text = requirements
        mock_analysis.use_cases = ["data_lake"]
        mock_analysis.aws_services = ["S3"]
        mock_analysis.constraints = []
        mock_analysis.complexity_level.value = "medium"
        mock_analysis.extracted_keywords = ["data", "lake", "s3"]
        mock_analysis.identified_patterns = []
        mock_analysis.business_requirements = []
        mock_analysis.technical_requirements = []

        mock_analyzer.analyze_requirements.return_value = mock_analysis

        # Mock validation result
        mock_validation = MagicMock()
        mock_validation.is_valid = True
        mock_validation.confidence_level = "high"
        mock_validation.validation_score = 0.8
        mock_validation.issues = []
        mock_validation.warnings = []
        mock_validation.suggestions = []
        mock_validation.missing_components = []

        mock_analyzer.validate_requirements.return_value = mock_validation
        mock_analyzer.get_confidence_breakdown.return_value = {}
        mock_analyzer.generate_clarification_questions.return_value = []

        # Call the tool
        result = await analyze_requirements(requirements)

        # Verify structure
        assert "action_required" in result
        assert "analysis" in result
        assert "validation" in result
        assert result["action_required"] in ["clarify", "proceed"]


@pytest.mark.asyncio
async def test_get_starter_kits_no_requirements_no_repo():
    """With no requirements and no initialized repo, returns an empty catalog.

    Scoring now reads real kits from the repository (not a markdown prompt), so
    with neither a requirement nor a resolvable repo location the tool returns a
    well-formed, empty catalog rather than raising.
    """
    with patch("app.tools.starter_kits.get_module_index", return_value=None):
        result = await get_starter_kits(repo_location=None)

    assert isinstance(result, dict)
    assert "recommendations" in result
    assert result["recommendations"] == []
    assert "next_steps" in result


@pytest.mark.asyncio
async def test_validate_config_missing_file():
    """Test validate_config with non-existent file."""
    config_path = "/nonexistent/path/config.yaml"

    result = await validate_config(config_path)

    # Should return error
    assert result["valid"] is False
    assert len(result["errors"]) > 0


@pytest.mark.asyncio
async def test_validate_config_with_invalid_yaml(monkeypatch):
    """Test validate_config with invalid YAML syntax."""
    with tempfile.TemporaryDirectory() as temp_dir:
        # Allowlist the temp dir so containment permits it and the YAML parse path runs.
        monkeypatch.setenv("MDAA_ALLOWED_CONFIG_DIRS", temp_dir)
        config_file = Path(temp_dir) / "invalid.yaml"
        with open(config_file, "w") as f:
            f.write("invalid: yaml: syntax: [unclosed")

        result = await validate_config(str(config_file))

        assert result["valid"] is False
        assert len(result["errors"]) > 0
