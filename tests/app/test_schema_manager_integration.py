# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Integration tests for Schema Manager with real repository
"""

import json
import os
from pathlib import Path

import pytest

from ingestion.schema_manager import SchemaManager, get_schema_manager, initialize_schema_manager


@pytest.mark.skipif(
    not os.environ.get("MDAA_REPO_LOCATION"),
    reason="MDAA_REPO_LOCATION environment variable not set",
)
def test_schema_manager_with_real_repo():
    """Test schema manager with real Secure AI Foundations repository"""
    repo_location = os.environ.get("MDAA_REPO_LOCATION")

    manager = SchemaManager(repo_location)
    manager.build_schema_registry()

    # Verify initialization
    assert manager.is_initialized()

    # Verify schemas were loaded
    schema_count = manager.get_schema_count()
    print(f"Found {schema_count} schemas")

    # If schemas were found, verify structure
    if schema_count > 0:
        all_schemas = manager.get_all_schemas()
        assert len(all_schemas) == schema_count

        # Check first schema has expected structure
        first_schema = all_schemas[0]
        assert hasattr(first_schema, "module_name")
        assert hasattr(first_schema, "required_fields")
        assert hasattr(first_schema, "optional_fields")
        assert hasattr(first_schema, "defaults")
        assert hasattr(first_schema, "field_types")
        assert hasattr(first_schema, "placeholders")

        print(f"Sample schema: {first_schema.module_name}")
        print(f"  Required fields: {first_schema.required_fields}")
        print(f"  Optional fields: {first_schema.optional_fields}")
        print(f"  Defaults: {first_schema.defaults}")
        print(f"  Placeholders: {first_schema.placeholders}")


@pytest.mark.skipif(
    not os.environ.get("MDAA_REPO_LOCATION"),
    reason="MDAA_REPO_LOCATION environment variable not set",
)
def test_initialize_global_schema_manager():
    """Test global schema manager initialization"""
    repo_location = os.environ.get("MDAA_REPO_LOCATION")

    # Initialize global instance
    manager = initialize_schema_manager(repo_location)

    assert manager is not None
    assert manager.is_initialized()

    # Get global instance
    global_manager = get_schema_manager()
    assert global_manager is manager
    assert global_manager.is_initialized()


@pytest.mark.skipif(
    not os.environ.get("MDAA_REPO_LOCATION"),
    reason="MDAA_REPO_LOCATION environment variable not set",
)
def test_schema_lookup_methods():
    """Test schema lookup methods with real data"""
    repo_location = os.environ.get("MDAA_REPO_LOCATION")

    manager = SchemaManager(repo_location)
    manager.build_schema_registry()

    if manager.get_schema_count() > 0:
        # Get first schema
        all_schemas = manager.get_all_schemas()
        first_schema = all_schemas[0]
        module_name = first_schema.module_name

        # Test get_schema
        schema = manager.get_schema(module_name)
        assert schema is not None
        assert schema.module_name == module_name

        # Test get_required_fields
        required = manager.get_required_fields(module_name)
        assert isinstance(required, list)
        assert required == first_schema.required_fields

        # Test get_optional_fields
        optional = manager.get_optional_fields(module_name)
        assert isinstance(optional, list)
        assert optional == first_schema.optional_fields

        # Test get_defaults
        defaults = manager.get_defaults(module_name)
        assert isinstance(defaults, dict)
        assert defaults == first_schema.defaults

        # Test get_placeholders
        placeholders = manager.get_placeholders(module_name)
        assert isinstance(placeholders, set)
        assert placeholders == first_schema.placeholders


@pytest.mark.skipif(
    not os.environ.get("MDAA_REPO_LOCATION"),
    reason="MDAA_REPO_LOCATION environment variable not set",
)
def test_schema_manager_to_dict_export():
    """Test exporting schema registry to dictionary"""
    repo_location = os.environ.get("MDAA_REPO_LOCATION")

    manager = SchemaManager(repo_location)
    manager.build_schema_registry()

    # Export to dict
    registry_dict = manager.to_dict()

    assert isinstance(registry_dict, dict)
    assert len(registry_dict) == manager.get_schema_count()

    # Verify structure of exported data
    if len(registry_dict) > 0:
        first_key = list(registry_dict.keys())[0]
        first_value = registry_dict[first_key]

        assert isinstance(first_value, dict)
        assert "module_name" in first_value
        assert "required_fields" in first_value
        assert "optional_fields" in first_value
        assert "defaults" in first_value
        assert "field_types" in first_value
        assert "placeholders" in first_value

        # Placeholders should be a list (converted from set)
        assert isinstance(first_value["placeholders"], list)


@pytest.mark.skipif(
    not os.environ.get("MDAA_REPO_LOCATION"),
    reason="MDAA_REPO_LOCATION environment variable not set",
)
def test_schema_cache_functionality():
    """Test schema caching with real repository"""
    import tempfile
    import time

    repo_location = os.environ.get("MDAA_REPO_LOCATION")

    with tempfile.TemporaryDirectory() as cache_dir:
        # First load - should parse from repository
        print("\n--- First load (from repository) ---")
        start_time = time.time()
        manager1 = SchemaManager(repo_location, cache_dir=cache_dir)
        manager1.build_schema_registry()
        first_load_time = time.time() - start_time

        assert manager1.is_initialized()
        schema_count = manager1.get_schema_count()
        print(f"Loaded {schema_count} schemas in {first_load_time:.3f} seconds")

        # Check cache file was created
        cache_file = Path(cache_dir) / "normalized_schemas.json"
        assert cache_file.exists()
        print(f"Cache file created: {cache_file}")
        print(f"Cache file size: {cache_file.stat().st_size:,} bytes")

        # Second load - should load from cache (faster)
        print("\n--- Second load (from cache) ---")
        start_time = time.time()
        manager2 = SchemaManager(repo_location, cache_dir=cache_dir)
        manager2.build_schema_registry()
        second_load_time = time.time() - start_time

        assert manager2.is_initialized()
        assert manager2.get_schema_count() == schema_count
        print(f"Loaded {schema_count} schemas in {second_load_time:.3f} seconds")

        # Cache should be faster
        print(f"\nSpeedup: {first_load_time / second_load_time:.2f}x faster")

        # Verify data is the same
        schemas1 = {s.module_name: s for s in manager1.get_all_schemas()}
        schemas2 = {s.module_name: s for s in manager2.get_all_schemas()}

        assert set(schemas1.keys()) == set(schemas2.keys())

        # Test force refresh
        print("\n--- Force refresh (ignoring cache) ---")
        start_time = time.time()
        manager2.refresh_schemas()
        refresh_time = time.time() - start_time
        print(f"Refreshed {manager2.get_schema_count()} schemas in {refresh_time:.3f} seconds")

        # Test clear cache
        print("\n--- Clear cache ---")
        result = manager2.clear_cache()
        assert result
        assert not cache_file.exists()
        print("Cache cleared successfully")


@pytest.mark.skipif(
    not os.environ.get("MDAA_REPO_LOCATION"),
    reason="MDAA_REPO_LOCATION environment variable not set",
)
def test_cache_file_structure():
    """Test the structure of the cached JSON file"""
    import tempfile

    repo_location = os.environ.get("MDAA_REPO_LOCATION")

    with tempfile.TemporaryDirectory() as cache_dir:
        manager = SchemaManager(repo_location, cache_dir=cache_dir)
        manager.build_schema_registry()

        cache_file = Path(cache_dir) / "normalized_schemas.json"
        assert cache_file.exists()

        # Read and verify cache file structure
        with open(cache_file) as f:
            cache_data = json.load(f)

        assert isinstance(cache_data, dict)
        assert len(cache_data) == manager.get_schema_count()

        # Check structure of first schema
        first_key = list(cache_data.keys())[0]
        first_schema = cache_data[first_key]

        assert "module_name" in first_schema
        assert "required_fields" in first_schema
        assert "optional_fields" in first_schema
        assert "defaults" in first_schema
        assert "field_types" in first_schema
        assert "field_descriptions" in first_schema
        assert "placeholders" in first_schema
        assert "schema_path" in first_schema

        print("\nCache file structure verified")
        print(f"Sample schema: {first_key}")
        print(f"Keys: {list(first_schema.keys())}")
