# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Tests for the starter_kit_details tool
"""

import pytest

from app.tools.starter_kit_details import get_starter_kit_details


@pytest.mark.asyncio
async def test_get_starter_kit_details_missing_repo():
    """Test that get_starter_kit_details handles missing repository gracefully."""
    result = await get_starter_kit_details(
        starter_kit_name="Basic Datalake", repo_location="/nonexistent/path"
    )

    assert result["status"] == "error"
    assert "not found" in result["message"].lower()


@pytest.mark.asyncio
async def test_get_starter_kit_details_invalid_kit(tmp_path):
    """Test that get_starter_kit_details handles invalid starter kit names."""
    # Create a mock repo structure
    repo_path = tmp_path / "repo"
    sample_configs = repo_path / "sample_configs"
    sample_configs.mkdir(parents=True)

    result = await get_starter_kit_details(
        starter_kit_name="NonExistent Kit", repo_location=str(repo_path)
    )

    assert result["status"] == "error"
    assert "not found" in result["message"].lower()


@pytest.mark.asyncio
async def test_get_starter_kit_details_valid_kit(tmp_path):
    """Test that get_starter_kit_details returns comprehensive information."""
    # Create a mock repo structure
    repo_path = tmp_path / "repo"
    kit_path = repo_path / "sample_configs" / "basic_datalake"
    kit_path.mkdir(parents=True)

    # Create README.md
    readme = kit_path / "README.md"
    readme.write_text(
        """# Basic Datalake

This is a basic datalake starter kit.

## Architecture

The architecture includes S3 and Glue.
"""
    )

    # Create mdaa.yaml
    config = kit_path / "mdaa.yaml"
    config.write_text(
        """organization: <organization>
environment: <environment>
modules:
  - name: "@aws-mdaa/s3-bucket"
  - name: "@aws-mdaa/glue-catalog"
"""
    )

    result = await get_starter_kit_details(
        starter_kit_name="Basic Datalake", repo_location=str(repo_path)
    )

    # Assertions
    assert result["status"] == "success"
    assert result["starter_kit"] == "Basic Datalake"
    assert "readme" in result
    assert "description" in result
    assert "configuration" in result
    assert "modules" in result
    assert len(result["modules"]) == 2
    assert "@aws-mdaa/s3-bucket" in result["modules"]
    assert "@aws-mdaa/glue-catalog" in result["modules"]
    assert "summary" in result


@pytest.mark.asyncio
async def test_get_starter_kit_details_with_placeholders(tmp_path):
    """Test that get_starter_kit_details extracts placeholders correctly."""
    # Create a mock repo structure
    repo_path = tmp_path / "repo"
    kit_path = repo_path / "sample_configs" / "test_kit"
    kit_path.mkdir(parents=True)

    # Create mdaa.yaml with placeholders
    config = kit_path / "mdaa.yaml"
    config.write_text(
        """organization: <organization>
environment: <environment>
vpc_id: <your vpc id>
subnet_id: <your subnet id>
"""
    )

    result = await get_starter_kit_details(
        starter_kit_name="Test Kit", repo_location=str(repo_path)
    )

    # Assertions
    assert result["status"] == "success"
    assert "required_parameters" in result
    # Should have 2 parameters (vpc_id and subnet_id, not organization/environment)
    assert len(result["required_parameters"]) == 2
    param_names = [p["name"] for p in result["required_parameters"]]
    assert "your_vpc_id" in param_names
    assert "your_subnet_id" in param_names


# --------------------------------------------------------------------------- #
# unit tests for extraction helpers
# --------------------------------------------------------------------------- #
from app.tools.starter_kit_details import (  # noqa: E402
    _extract_architecture_section,
    _extract_placeholders,
    _get_placeholder_description,
    _get_placeholder_example,
)


def test_subnet_id_2_description_and_example_not_shadowed():
    """The specific 'subnet_id_2' key wins over the shorter 'subnet' substring."""
    assert _get_placeholder_description("your_subnet_id_2") == (
        "Second subnet ID for multi-AZ deployment"
    )
    assert _get_placeholder_example("your_subnet_id_2") == "subnet-23456789"


def test_empty_architecture_section_does_not_swallow_next_section():
    """An empty target section must not absorb the following section."""
    readme = "# Kit\n\n## Overview\n## Deployment\ndeploy the thing here\n"
    arch = _extract_architecture_section(readme)
    assert "deploy the thing here" not in arch
    assert "Deployment" not in arch


def test_extract_placeholders_ignores_commented_tokens():
    """A token only inside a `#` comment is not reported as a required param."""
    content = "vpc_id: <your vpc id>\n#   Gateway: com.amazonaws.<region>.s3\n"
    placeholders = _extract_placeholders(content)
    names = {p["name"] for p in placeholders}
    assert "your_vpc_id" in names
    assert "region" not in names
