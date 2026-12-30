# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Tests for Module Index JSON Persistence
"""

import json
import shutil
import tempfile
from pathlib import Path

import pytest

from ingestion.module_index import ModuleIndex, ModuleMetadata


@pytest.fixture
def temp_registry_dir():
    """Create a temporary registry directory for testing"""
    temp_dir = tempfile.mkdtemp()
    yield temp_dir
    shutil.rmtree(temp_dir)


@pytest.fixture
def mock_module_index(tmp_path):
    """Create a mock module index with test data"""
    index = ModuleIndex(str(tmp_path / "test_repo"))

    # Add some test modules
    index.modules["@aws-mdaa/test-module-1"] = ModuleMetadata(
        package_name="@aws-mdaa/test-module-1",
        path="/path/to/module1",
        description="Test module 1",
        dependencies=["@aws-mdaa/dependency1"],
        schema_path="/path/to/schema1.json",
    )

    index.modules["@aws-mdaa/test-module-2"] = ModuleMetadata(
        package_name="@aws-mdaa/test-module-2",
        path="/path/to/module2",
        description="Test module 2",
        dependencies=[],
        schema_path=None,
    )

    index._initialized = True
    return index


def test_save_to_json(mock_module_index, temp_registry_dir):
    """Test saving module index to JSON"""
    mock_module_index._save_to_json(temp_registry_dir)

    # Check that JSON file was created
    json_path = Path(temp_registry_dir) / "module_index.json"
    assert json_path.exists()

    # Verify JSON content
    with open(json_path) as f:
        data = json.load(f)

    assert "metadata" in data
    assert "modules" in data
    assert data["metadata"]["module_count"] == 2
    assert "@aws-mdaa/test-module-1" in data["modules"]
    assert "@aws-mdaa/test-module-2" in data["modules"]


def test_load_from_json(mock_module_index, temp_registry_dir, tmp_path):
    """Test loading module index from JSON"""
    # First save the index with an explicit source signature (a load
    # with no signature to check against is now rejected rather than trusted).
    mock_module_index._save_to_json(temp_registry_dir, source_signature="test-signature")

    # Create a new index and load from JSON, matching that same signature.
    new_index = ModuleIndex(str(tmp_path / "test_repo"))
    result = new_index._load_from_json(temp_registry_dir, current_signature="test-signature")

    assert result is True
    assert new_index.is_initialized()
    assert new_index.get_module_count() == 2

    # Verify modules were loaded correctly
    module1 = new_index.get_module("@aws-mdaa/test-module-1")
    assert module1 is not None
    assert module1.package_name == "@aws-mdaa/test-module-1"
    assert module1.description == "Test module 1"
    assert len(module1.dependencies) == 1

    module2 = new_index.get_module("@aws-mdaa/test-module-2")
    assert module2 is not None
    assert module2.package_name == "@aws-mdaa/test-module-2"
    assert module2.description == "Test module 2"
    assert len(module2.dependencies) == 0


def test_load_from_json_missing_file(temp_registry_dir, tmp_path):
    """Test loading from JSON when file doesn't exist"""
    index = ModuleIndex(str(tmp_path / "test_repo"))
    result = index._load_from_json(temp_registry_dir)

    assert result is False
    assert not index.is_initialized()
    assert index.get_module_count() == 0


def test_json_roundtrip(mock_module_index, temp_registry_dir, tmp_path):
    """Test that data survives save/load roundtrip"""
    # Save
    mock_module_index._save_to_json(temp_registry_dir, source_signature="test-signature")

    # Load
    new_index = ModuleIndex(str(tmp_path / "test_repo"))
    new_index._load_from_json(temp_registry_dir, current_signature="test-signature")

    # Compare
    assert new_index.get_module_count() == mock_module_index.get_module_count()

    for module_name in mock_module_index.modules.keys():
        original = mock_module_index.get_module(module_name)
        loaded = new_index.get_module(module_name)

        assert loaded is not None
        assert loaded.package_name == original.package_name
        assert loaded.path == original.path
        assert loaded.description == original.description
        assert loaded.dependencies == original.dependencies
        assert loaded.schema_path == original.schema_path


def test_to_dict_format(mock_module_index):
    """Test that to_dict returns correct format"""
    result = mock_module_index.to_dict()

    assert isinstance(result, dict)
    assert len(result) == 2

    # Check structure of exported data
    for _module_name, module_data in result.items():
        assert isinstance(module_data, dict)
        assert "package_name" in module_data
        assert "path" in module_data
        assert "description" in module_data
        assert "dependencies" in module_data


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
