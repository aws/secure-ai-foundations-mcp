# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Comprehensive tests for Capability Mapper

This file consolidates all capability mapper tests including:
- Unit tests for core functionality
- JSON export/import tests
- Smart loading tests
- Integration tests with Module Index
"""

import json
import tempfile
from pathlib import Path

from ingestion.capability_mapper import (
    CapabilityMapper,
    compute_module_signature,
    load_or_build_capability_mapper,
)
from ingestion.module_index import ModuleIndex, ModuleMetadata

# ============================================================================
# UNIT TESTS - Core Functionality
# ============================================================================


def test_capability_mapper_initialization(tmp_path):
    """Test that CapabilityMapper can be initialized"""
    index = ModuleIndex(str(tmp_path / "test_repo"))
    mapper = CapabilityMapper(index)

    assert mapper is not None
    assert mapper.module_index == index
    assert not mapper.is_initialized()
    print("✓ test_capability_mapper_initialization passed")


def test_extract_capabilities_from_name(tmp_path):
    """Test extracting capabilities from module name"""
    index = ModuleIndex(str(tmp_path / "test_repo"))
    mapper = CapabilityMapper(index)

    capabilities = mapper._extract_capabilities_from_name("@aws-mdaa/athena-workgroup")
    assert "athena" in capabilities
    assert "workgroup" in capabilities

    capabilities = mapper._extract_capabilities_from_name("@aws-mdaa/datalake")
    assert "datalake" in capabilities
    assert "data lake" in capabilities
    assert "s3" in capabilities

    print("✓ test_extract_capabilities_from_name passed")


def test_extract_capabilities_from_text(tmp_path):
    """Test extracting capabilities from text content"""
    index = ModuleIndex(str(tmp_path / "test_repo"))
    mapper = CapabilityMapper(index)

    text = "This module provides S3 storage and Athena query capabilities for data lake analytics."
    capabilities = mapper._extract_capabilities_from_text(text)

    assert "s3" in capabilities
    assert "athena" in capabilities
    assert "data lake" in capabilities or "datalake" in capabilities
    assert "analytics" in capabilities

    print("✓ test_extract_capabilities_from_text passed")


def test_validate_and_filter_modules(tmp_path):
    """Test that invalid modules are filtered out"""
    index = ModuleIndex(str(tmp_path / "test_repo"))

    mock_module = ModuleMetadata(
        package_name="@aws-mdaa/valid-module",
        path=str(tmp_path / "test"),
        description="Valid module",
    )
    index.modules["@aws-mdaa/valid-module"] = mock_module

    mapper = CapabilityMapper(index)

    modules = ["@aws-mdaa/valid-module", "@aws-mdaa/invalid-module", "@aws-mdaa/another-invalid"]

    filtered = mapper._validate_and_filter_modules(modules)

    assert len(filtered) == 1
    assert "@aws-mdaa/valid-module" in filtered
    assert "@aws-mdaa/invalid-module" not in filtered

    print("✓ test_validate_and_filter_modules passed")


def test_resolve_with_validation(tmp_path):
    """Test resolve_with_validation method"""
    index = ModuleIndex(str(tmp_path / "test_repo"))

    mock_module = ModuleMetadata(
        package_name="@aws-mdaa/athena-workgroup",
        path=str(tmp_path / "test"),
        description="Athena workgroup module",
    )
    index.modules["@aws-mdaa/athena-workgroup"] = mock_module

    mapper = CapabilityMapper(index)
    mapper.capability_map["athena"] = ["@aws-mdaa/athena-workgroup"]
    mapper._initialized = True

    result = mapper.resolve_with_validation("athena")

    assert result["capability"] == "athena"
    assert result["match_type"] == "exact"
    assert "@aws-mdaa/athena-workgroup" in result["modules"]
    assert result["all_valid"] is True
    assert result["filtered_count"] == 0

    print("✓ test_resolve_with_validation passed")


# ============================================================================
# JSON EXPORT/IMPORT TESTS
# ============================================================================


def test_save_to_json():
    """Test saving capability mapping to JSON file"""

    with tempfile.TemporaryDirectory() as tmpdir:
        index = ModuleIndex(str(Path(tmpdir) / "test_repo"))

        mock_module1 = ModuleMetadata(
            package_name="@aws-mdaa/athena-workgroup",
            path=str(Path(tmpdir) / "test1"),
            description="Athena module",
        )
        mock_module2 = ModuleMetadata(
            package_name="@aws-mdaa/datalake",
            path=str(Path(tmpdir) / "test2"),
            description="Datalake module",
        )
        index.modules["@aws-mdaa/athena-workgroup"] = mock_module1
        index.modules["@aws-mdaa/datalake"] = mock_module2
        index._initialized = True

        mapper = CapabilityMapper(index)
        mapper.capability_map = {
            "athena": ["@aws-mdaa/athena-workgroup"],
            "s3": ["@aws-mdaa/datalake"],
            "query": ["@aws-mdaa/athena-workgroup"],
            "storage": ["@aws-mdaa/datalake"],
        }
        mapper._initialized = True

        json_path = Path(tmpdir) / "capability_mapping.json"
        mapper.save_to_json(str(json_path))

        assert json_path.exists()

        with open(json_path) as f:
            data = json.load(f)

        assert "metadata" in data
        assert "capability_mapping" in data
        assert data["metadata"]["total_capabilities"] == 4
        assert data["metadata"]["initialized"] is True
        assert data["capability_mapping"]["athena"] == ["@aws-mdaa/athena-workgroup"]

        print("✓ test_save_to_json passed")


def test_load_from_json():
    """Test loading capability mapping from JSON file"""

    with tempfile.TemporaryDirectory() as tmpdir:
        json_path = Path(tmpdir) / "capability_mapping.json"

        test_data = {
            "metadata": {
                "total_capabilities": 3,
                "total_modules": 2,
                "generated_at": "2024-01-01T00:00:00",
                "initialized": True,
            },
            "capability_mapping": {
                "athena": ["@aws-mdaa/athena-workgroup"],
                "s3": ["@aws-mdaa/datalake"],
                "query": ["@aws-mdaa/athena-workgroup"],
            },
        }

        with open(json_path, "w") as f:
            json.dump(test_data, f)

        index = ModuleIndex(str(Path(tmpdir) / "test_repo"))
        mapper = CapabilityMapper(index)
        mapper.load_from_json(str(json_path))

        assert mapper.is_initialized()
        assert len(mapper.capability_map) == 3
        assert mapper.capability_map["athena"] == ["@aws-mdaa/athena-workgroup"]

        print("✓ test_load_from_json passed")


def test_save_and_load_roundtrip():
    """Test that save and load preserve the mapping correctly"""

    with tempfile.TemporaryDirectory() as tmpdir:
        index = ModuleIndex(str(Path(tmpdir) / "test_repo"))

        mock_module1 = ModuleMetadata(
            package_name="@aws-mdaa/athena-workgroup",
            path=str(Path(tmpdir) / "test1"),
            description="Athena module",
        )
        mock_module2 = ModuleMetadata(
            package_name="@aws-mdaa/datalake",
            path=str(Path(tmpdir) / "test2"),
            description="Datalake module",
        )
        index.modules["@aws-mdaa/athena-workgroup"] = mock_module1
        index.modules["@aws-mdaa/datalake"] = mock_module2
        index._initialized = True

        mapper1 = CapabilityMapper(index)
        mapper1.capability_map = {
            "athena": ["@aws-mdaa/athena-workgroup"],
            "s3": ["@aws-mdaa/datalake"],
            "query": ["@aws-mdaa/athena-workgroup"],
            "storage": ["@aws-mdaa/datalake"],
        }
        mapper1._initialized = True

        json_path = Path(tmpdir) / "capability_mapping.json"
        mapper1.save_to_json(str(json_path))

        mapper2 = CapabilityMapper(index)
        mapper2.load_from_json(str(json_path))

        assert mapper1.capability_map == mapper2.capability_map
        assert mapper1.get_capability_count() == mapper2.get_capability_count()

        print("✓ test_save_and_load_roundtrip passed")


# ============================================================================
# SMART LOADING TESTS
# ============================================================================


def create_sample_modules(base_path: Path):
    """Create sample modules for testing"""
    apps_dir = base_path / "packages" / "apps"
    apps_dir.mkdir(parents=True, exist_ok=True)

    athena_dir = apps_dir / "athena-workgroup"
    athena_dir.mkdir(parents=True, exist_ok=True)
    (athena_dir / "package.json").write_text(
        json.dumps({"name": "@aws-mdaa/athena-workgroup", "keywords": ["athena", "query"]})
    )
    (athena_dir / "README.md").write_text("Athena query service")


def test_load_from_json_if_exists():
    """Test that mapper loads from JSON if file exists"""

    with tempfile.TemporaryDirectory() as tmpdir:
        repo_path = Path(tmpdir)
        create_sample_modules(repo_path)

        module_index = ModuleIndex(str(repo_path))
        module_index.build_index()

        json_path = Path(tmpdir) / "capability_mapping.json"
        test_data = {
            "metadata": {
                "total_capabilities": 2,
                "total_modules": 1,
                # Matching signature so the cache is considered fresh and loaded
                "module_signature": compute_module_signature(module_index),
                "generated_at": "2024-01-01T00:00:00",
                "initialized": True,
            },
            "capability_mapping": {
                "test_capability": ["@aws-mdaa/test-module"],
                "another_capability": ["@aws-mdaa/another-module"],
            },
        }

        with open(json_path, "w") as f:
            json.dump(test_data, f)

        mapper = load_or_build_capability_mapper(module_index, json_path=str(json_path))

        assert mapper.is_initialized()
        assert "test_capability" in mapper.capability_map
        assert "another_capability" in mapper.capability_map

        print("✓ test_load_from_json_if_exists passed")


def test_build_from_repo_if_json_not_exists():
    """Test that mapper builds from repo if JSON doesn't exist"""

    with tempfile.TemporaryDirectory() as tmpdir:
        repo_path = Path(tmpdir)
        create_sample_modules(repo_path)

        module_index = ModuleIndex(str(repo_path))
        module_index.build_index()

        json_path = Path(tmpdir) / "capability_mapping.json"
        assert not json_path.exists()

        mapper = load_or_build_capability_mapper(module_index, json_path=str(json_path))

        assert mapper.is_initialized()
        assert mapper.get_capability_count() > 0
        assert json_path.exists()

        with open(json_path) as f:
            data = json.load(f)

        assert "metadata" in data
        assert "capability_mapping" in data

        print("✓ test_build_from_repo_if_json_not_exists passed")


def test_subsequent_startup_uses_json():
    """Test that subsequent startups load from JSON (faster)"""

    with tempfile.TemporaryDirectory() as tmpdir:
        repo_path = Path(tmpdir)
        create_sample_modules(repo_path)

        module_index = ModuleIndex(str(repo_path))
        module_index.build_index()

        json_path = Path(tmpdir) / "capability_mapping.json"

        # First startup: Build from repo
        mapper1 = load_or_build_capability_mapper(module_index, json_path=str(json_path))
        capabilities1 = mapper1.get_capability_count()

        assert json_path.exists()

        # Second startup: Load from JSON
        mapper2 = load_or_build_capability_mapper(module_index, json_path=str(json_path))
        capabilities2 = mapper2.get_capability_count()

        assert capabilities1 == capabilities2
        assert mapper1.to_dict() == mapper2.to_dict()

        print("✓ test_subsequent_startup_uses_json passed")


def test_content_change_same_count_triggers_rebuild():
    """A module-set content change with the SAME count must invalidate the cache.

    The old logic compared only module counts and would have reused a stale
    cache. The signature-based logic detects the change and rebuilds.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        repo_path = Path(tmpdir)
        create_sample_modules(repo_path)

        module_index = ModuleIndex(str(repo_path))
        module_index.build_index()

        json_path = Path(tmpdir) / "capability_mapping.json"

        # First build: records a signature for the current module set.
        load_or_build_capability_mapper(module_index, json_path=str(json_path))

        # Inject a sentinel capability into the cache to detect a rebuild.
        with open(json_path) as f:
            cached = json.load(f)
        cached["capability_mapping"]["sentinel_marker"] = ["@aws-mdaa/sentinel"]
        with open(json_path, "w") as f:
            json.dump(cached, f)

        # Same signature -> cache should be loaded (sentinel survives).
        mapper_loaded = load_or_build_capability_mapper(module_index, json_path=str(json_path))
        assert "sentinel_marker" in mapper_loaded.capability_map

        # Now mutate module metadata WITHOUT changing the module count.
        first_key = next(iter(module_index.modules))
        module_index.modules[first_key].description = "totally different description"

        # Re-inject the sentinel and reload: signature now differs -> rebuild
        # (sentinel is dropped because the map is rebuilt from the index).
        with open(json_path) as f:
            cached = json.load(f)
        cached["capability_mapping"]["sentinel_marker"] = ["@aws-mdaa/sentinel"]
        with open(json_path, "w") as f:
            json.dump(cached, f)

        mapper_rebuilt = load_or_build_capability_mapper(module_index, json_path=str(json_path))
        assert "sentinel_marker" not in mapper_rebuilt.capability_map

        print("✓ test_content_change_same_count_triggers_rebuild passed")


# ============================================================================
# INTEGRATION TESTS
# ============================================================================


def create_mock_repo_structure(base_path: Path):
    """Create a mock Secure AI Foundations repository structure for testing"""

    apps_dir = base_path / "packages" / "apps"
    apps_dir.mkdir(parents=True, exist_ok=True)

    # Athena module
    athena_dir = apps_dir / "analytics" / "athena-workgroup"
    athena_dir.mkdir(parents=True, exist_ok=True)

    athena_package = {
        "name": "@aws-mdaa/athena-workgroup",
        "version": "1.0.0",
        "keywords": ["athena", "query", "analytics", "sql"],
        "dependencies": {},
    }
    (athena_dir / "package.json").write_text(json.dumps(athena_package, indent=2))
    (athena_dir / "README.md").write_text(
        "# Athena Workgroup Module\n\nAthena query service for SQL analytics."
    )

    # Datalake module
    datalake_dir = apps_dir / "datalake" / "datalake-app"
    datalake_dir.mkdir(parents=True, exist_ok=True)

    datalake_package = {
        "name": "@aws-mdaa/datalake",
        "version": "1.0.0",
        "keywords": ["s3", "storage", "data lake", "datalake"],
        "dependencies": {},
    }
    (datalake_dir / "package.json").write_text(json.dumps(datalake_package, indent=2))
    (datalake_dir / "README.md").write_text(
        "# Data Lake Module\n\nS3-based data lake with Lake Formation."
    )

    # Glue module
    glue_dir = apps_dir / "catalog" / "glue-catalog"
    glue_dir.mkdir(parents=True, exist_ok=True)

    glue_package = {
        "name": "@aws-mdaa/glue-catalog",
        "version": "1.0.0",
        "keywords": ["glue", "catalog", "metadata", "etl"],
        "dependencies": {"@aws-mdaa/datalake": "^1.0.0"},
    }
    (glue_dir / "package.json").write_text(json.dumps(glue_package, indent=2))
    (glue_dir / "README.md").write_text(
        "# Glue Catalog Module\n\nGlue Data Catalog for metadata management."
    )


def test_full_integration():
    """Test full integration of ModuleIndex and CapabilityMapper"""

    with tempfile.TemporaryDirectory() as tmpdir:
        repo_path = Path(tmpdir)
        create_mock_repo_structure(repo_path)

        module_index = ModuleIndex(str(repo_path))
        module_index.build_index()

        assert module_index.is_initialized()
        assert module_index.get_module_count() == 3

        capability_mapper = CapabilityMapper(module_index)
        capability_mapper.build_mapping()

        assert capability_mapper.is_initialized()
        assert capability_mapper.get_capability_count() > 0

        # Test capability resolution
        athena_modules = capability_mapper.resolve_capability("athena")
        assert "@aws-mdaa/athena-workgroup" in athena_modules

        s3_modules = capability_mapper.resolve_capability("s3")
        assert "@aws-mdaa/datalake" in s3_modules

        glue_modules = capability_mapper.resolve_capability("glue")
        assert "@aws-mdaa/glue-catalog" in glue_modules

        # Test multiple capability resolution
        multi_modules = capability_mapper.resolve_capabilities(["athena", "s3", "glue"])
        assert "@aws-mdaa/athena-workgroup" in multi_modules
        assert "@aws-mdaa/datalake" in multi_modules
        assert "@aws-mdaa/glue-catalog" in multi_modules

        # Test semantic matching
        query_modules = capability_mapper.resolve_capability("query", semantic=True)
        assert "@aws-mdaa/athena-workgroup" in query_modules

        # Test validation
        result = capability_mapper.resolve_with_validation("athena")
        assert result["match_type"] == "exact"
        assert result["all_valid"] is True

        print("✓ test_full_integration passed")


def test_dependency_tracking():
    """Test that module dependencies are tracked"""

    with tempfile.TemporaryDirectory() as tmpdir:
        repo_path = Path(tmpdir)
        create_mock_repo_structure(repo_path)

        module_index = ModuleIndex(str(repo_path))
        module_index.build_index()

        glue_module = module_index.get_module("@aws-mdaa/glue-catalog")
        assert glue_module is not None
        assert "@aws-mdaa/datalake" in glue_module.dependencies

        print("✓ test_dependency_tracking passed")


# ============================================================================
# TEST RUNNER
# ============================================================================

if __name__ == "__main__":
    print("=" * 80)
    print("COMPREHENSIVE CAPABILITY MAPPER TESTS")
    print("=" * 80)
    print()

    print("UNIT TESTS - Core Functionality")
    print("-" * 80)
    test_capability_mapper_initialization()
    test_extract_capabilities_from_name()
    test_extract_capabilities_from_text()
    test_validate_and_filter_modules()
    test_resolve_with_validation()
    print()

    print("JSON EXPORT/IMPORT TESTS")
    print("-" * 80)
    test_save_to_json()
    test_load_from_json()
    test_save_and_load_roundtrip()
    print()

    print("SMART LOADING TESTS")
    print("-" * 80)
    test_load_from_json_if_exists()
    test_build_from_repo_if_json_not_exists()
    test_subsequent_startup_uses_json()
    print()

    print("INTEGRATION TESTS")
    print("-" * 80)
    test_full_integration()
    test_dependency_tracking()
    print()

    print("=" * 80)
    print("✅ ALL CAPABILITY MAPPER TESTS PASSED!")
    print("=" * 80)
