# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Tests for the get_starter_kit_requirements function
"""

import pytest

from app.tools.config_generator import get_starter_kit_requirements


@pytest.mark.asyncio
async def test_get_starter_kit_requirements_missing_repo():
    """Test that get_starter_kit_requirements handles missing repository gracefully."""
    result = await get_starter_kit_requirements(
        starter_kit_name="Basic Datalake", repo_location="/nonexistent/path"
    )

    assert result["status"] == "error"
    assert "not found" in result["message"].lower()


@pytest.mark.asyncio
async def test_get_starter_kit_requirements_invalid_kit(tmp_path):
    """Test that get_starter_kit_requirements handles invalid starter kit names."""
    # Create a mock repo structure
    repo_path = tmp_path / "repo"
    sample_configs = repo_path / "sample_configs"
    sample_configs.mkdir(parents=True)

    result = await get_starter_kit_requirements(
        starter_kit_name="NonExistent Kit", repo_location=str(repo_path)
    )

    assert result["status"] == "error"
    assert "not found" in result["message"].lower()


@pytest.mark.asyncio
async def test_get_starter_kit_requirements_no_placeholders(tmp_path):
    """Test starter kit with no additional placeholders."""
    # Create a mock repo structure
    repo_path = tmp_path / "repo"
    kit_path = repo_path / "sample_configs" / "basic_datalake"
    kit_path.mkdir(parents=True)

    # Create mdaa.yaml with only org and env placeholders
    config = kit_path / "mdaa.yaml"
    config.write_text(
        """organization: <organization>
environment: <environment>
modules:
  - name: "@aws-mdaa/s3-bucket"
"""
    )

    result = await get_starter_kit_requirements(
        starter_kit_name="Basic Datalake", repo_location=str(repo_path)
    )

    # Assertions
    assert result["starter_kit"] == "Basic Datalake"
    assert "no additional configuration requirements" in result["message"].lower()
    assert result["placeholders"] == []


@pytest.mark.asyncio
async def test_get_starter_kit_requirements_with_placeholders(tmp_path):
    """Test starter kit with multiple placeholders."""
    # Create a mock repo structure
    repo_path = tmp_path / "repo"
    kit_path = repo_path / "sample_configs" / "test_kit"
    kit_path.mkdir(parents=True)

    # Create mdaa.yaml with various placeholders
    config = kit_path / "mdaa.yaml"
    config.write_text(
        """organization: <organization>
environment: <environment>
vpc_id: <your vpc id>
subnet_id: <your subnet id>
model: <your model>
"""
    )

    result = await get_starter_kit_requirements(
        starter_kit_name="Test Kit", repo_location=str(repo_path)
    )

    # Assertions
    assert result["starter_kit"] == "Test Kit"
    assert "requires" in result["message"].lower()
    assert len(result["placeholders"]) == 3

    # Check that placeholders are properly extracted
    param_names = [p["name"] for p in result["placeholders"]]
    assert "your_vpc_id" in param_names
    assert "your_subnet_id" in param_names
    assert "your_model" in param_names

    # Check that each placeholder has required fields
    for placeholder in result["placeholders"]:
        assert "name" in placeholder
        assert "placeholder" in placeholder
        assert "description" in placeholder
        assert "required" in placeholder
        assert placeholder["required"] is True


@pytest.mark.asyncio
async def test_get_starter_kit_requirements_duplicate_placeholders(tmp_path):
    """Test that duplicate placeholders are handled correctly."""
    # Create a mock repo structure
    repo_path = tmp_path / "repo"
    kit_path = repo_path / "sample_configs" / "test_kit"
    kit_path.mkdir(parents=True)

    # Create mdaa.yaml with duplicate placeholders
    config = kit_path / "mdaa.yaml"
    config.write_text(
        """organization: <organization>
environment: <environment>
vpc_id: <your vpc id>
vpc_id_backup: <your vpc id>
"""
    )

    result = await get_starter_kit_requirements(
        starter_kit_name="Test Kit", repo_location=str(repo_path)
    )

    # Assertions - should only have 1 unique placeholder
    assert len(result["placeholders"]) == 1
    assert result["placeholders"][0]["name"] == "your_vpc_id"
