# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Tests for Module Index functionality
"""

import pytest

from ingestion.module_index import ModuleIndex, ModuleMetadata


def test_module_index_initialization(tmp_path):
    """Test that ModuleIndex can be initialized"""
    # Use a dummy path for testing
    repo_location = str(tmp_path / "test_repo")
    index = ModuleIndex(repo_location)
    assert index.repo_location == repo_location
    assert len(index.modules) == 0
    assert not index.is_initialized()


def test_module_metadata_creation():
    """Test ModuleMetadata dataclass"""
    metadata = ModuleMetadata(
        package_name="@aws-mdaa/test-module",
        path="/path/to/module",
        description="Test module description",
        dependencies=["@aws-mdaa/dependency1"],
        schema_path="/path/to/schema.json",
    )

    assert metadata.package_name == "@aws-mdaa/test-module"
    assert metadata.path == "/path/to/module"
    assert metadata.description == "Test module description"
    assert len(metadata.dependencies) == 1
    assert metadata.schema_path == "/path/to/schema.json"


def test_module_metadata_to_dict():
    """Test ModuleMetadata to_dict conversion"""
    metadata = ModuleMetadata(
        package_name="@aws-mdaa/test-module", path="/path/to/module", description="Test description"
    )

    result = metadata.to_dict()
    assert isinstance(result, dict)
    assert result["package_name"] == "@aws-mdaa/test-module"
    assert result["path"] == "/path/to/module"
    assert result["description"] == "Test description"


def test_get_module_not_found(tmp_path):
    """Test getting a module that doesn't exist"""
    index = ModuleIndex(str(tmp_path / "test_repo"))
    result = index.get_module("@aws-mdaa/nonexistent")
    assert result is None


def test_get_all_modules_empty(tmp_path):
    """Test getting all modules from empty index"""
    index = ModuleIndex(str(tmp_path / "test_repo"))
    modules = index.get_all_modules()
    assert isinstance(modules, list)
    assert len(modules) == 0


def test_search_modules_empty(tmp_path):
    """Test searching modules in empty index"""
    index = ModuleIndex(str(tmp_path / "test_repo"))
    results = index.search_modules("test")
    assert isinstance(results, list)
    assert len(results) == 0


def test_get_module_dependencies_not_found(tmp_path):
    """Test getting dependencies for non-existent module"""
    index = ModuleIndex(str(tmp_path / "test_repo"))
    deps = index.get_module_dependencies("@aws-mdaa/nonexistent")
    assert isinstance(deps, list)
    assert len(deps) == 0


def test_module_index_to_dict(tmp_path):
    """Test exporting index to dictionary"""
    index = ModuleIndex(str(tmp_path / "test_repo"))
    result = index.to_dict()
    assert isinstance(result, dict)
    assert len(result) == 0


def test_get_module_count(tmp_path):
    """Test getting module count"""
    index = ModuleIndex(str(tmp_path / "test_repo"))
    assert index.get_module_count() == 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
