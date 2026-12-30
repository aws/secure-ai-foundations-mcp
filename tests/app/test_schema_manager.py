# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Tests for Schema Manager functionality
"""

import json
import tempfile
from pathlib import Path

import pytest

from ingestion.schema_manager import (
    SchemaManager,
    SchemaMetadata,
    SchemaRegistryError,
)


def _dummy_repo() -> str:
    """Return a placeholder repo path that is never read from disk.

    Used by unit tests that only exercise in-memory behavior, so the path
    only needs to be a well-formed string outside the hardcoded ``/tmp``
    literal that triggers bandit B108.
    """
    return str(Path(tempfile.gettempdir()) / "mdaa_test_repo")


def _dummy_cache() -> str:
    """Return a placeholder cache dir path (never written to on disk)."""
    return str(Path(tempfile.gettempdir()) / "mdaa_test_cache")


# ============================================================================
# Source-signature / cache invalidation and empty-registry tests
# ============================================================================


def _write_schema(schemas_dir: Path, module: str, properties: dict) -> None:
    schemas_dir.mkdir(parents=True, exist_ok=True)
    schema = {"name": module, "properties": properties, "required": []}
    (schemas_dir / f"{module}.json").write_text(json.dumps(schema))


def _make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    schemas_dir = repo / "schemas" / "@aws-mdaa"
    _write_schema(schemas_dir, "athena-workgroup", {"workgroupName": {"type": "string"}})
    return repo


def test_build_registry_raises_on_missing_schemas_dir(tmp_path):
    """A missing schemas/@aws-mdaa dir must raise a loud SchemaRegistryError."""
    repo = tmp_path / "repo"
    repo.mkdir()  # repo exists but has no schemas dir
    cache_dir = tmp_path / "cache"
    manager = SchemaManager(str(repo), cache_dir=str(cache_dir))

    with pytest.raises(SchemaRegistryError):
        manager.build_schema_registry()
    assert not manager.is_initialized()


def test_build_registry_raises_on_empty_schemas_dir(tmp_path):
    """An empty schemas dir (no schema files) must raise, not silently return 0."""
    repo = tmp_path / "repo"
    (repo / "schemas" / "@aws-mdaa").mkdir(parents=True)
    cache_dir = tmp_path / "cache"
    manager = SchemaManager(str(repo), cache_dir=str(cache_dir))

    with pytest.raises(SchemaRegistryError):
        manager.build_schema_registry()
    assert manager.get_schema_count() == 0


def test_cache_reused_when_signature_matches(tmp_path):
    """When the source signature matches, the cache is reused without rebuild."""
    repo = _make_repo(tmp_path)
    cache_dir = tmp_path / "cache"

    manager1 = SchemaManager(str(repo), cache_dir=str(cache_dir))
    manager1.build_schema_registry()
    assert manager1.get_schema_count() == 1
    assert (cache_dir / "normalized_schemas.json").exists()
    assert (cache_dir / "normalized_schemas.sig.json").exists()

    # Second manager: signature matches -> should load from cache.
    manager2 = SchemaManager(str(repo), cache_dir=str(cache_dir))
    # current signature matches cached signature -> _load_from_cache returns True
    current_sig = manager2._compute_source_signature()
    assert manager2._load_from_cache(current_sig) is True
    assert manager2.get_schema_count() == 1


def test_stale_signature_triggers_rebuild(tmp_path):
    """When the source schemas change, the cache is invalidated and rebuilt."""
    repo = _make_repo(tmp_path)
    cache_dir = tmp_path / "cache"

    manager1 = SchemaManager(str(repo), cache_dir=str(cache_dir))
    manager1.build_schema_registry()
    assert manager1.get_schema_count() == 1

    # Mutate the source schemas: add a new module (content drift).
    schemas_dir = repo / "schemas" / "@aws-mdaa"
    _write_schema(schemas_dir, "s3-bucket", {"bucketName": {"type": "string"}})

    # A fresh manager should detect the stale signature and refuse the cache.
    manager2 = SchemaManager(str(repo), cache_dir=str(cache_dir))
    new_sig = manager2._compute_source_signature()
    assert manager2._load_from_cache(new_sig) is False  # cache invalidated

    # Building rebuilds and picks up the new module.
    manager2.build_schema_registry()
    assert manager2.get_schema_count() == 2


def test_stale_cache_content_change_same_count(tmp_path):
    """A content change with the SAME file count must still invalidate the cache."""
    repo = _make_repo(tmp_path)
    cache_dir = tmp_path / "cache"

    manager1 = SchemaManager(str(repo), cache_dir=str(cache_dir))
    manager1.build_schema_registry()

    # Edit the existing schema file's content (count unchanged).
    schemas_dir = repo / "schemas" / "@aws-mdaa"
    _write_schema(
        schemas_dir,
        "athena-workgroup",
        {"workgroupName": {"type": "string"}, "extra": {"type": "boolean"}},
    )

    manager2 = SchemaManager(str(repo), cache_dir=str(cache_dir))
    new_sig = manager2._compute_source_signature()
    assert manager2._load_from_cache(new_sig) is False


def test_pre_signature_cache_triggers_rebuild(tmp_path):
    """A cache without a signature sidecar is treated as stale."""
    repo = _make_repo(tmp_path)
    cache_dir = tmp_path / "cache"

    manager1 = SchemaManager(str(repo), cache_dir=str(cache_dir))
    manager1.build_schema_registry()

    # Simulate an old cache: remove the signature sidecar.
    (cache_dir / "normalized_schemas.sig.json").unlink()

    manager2 = SchemaManager(str(repo), cache_dir=str(cache_dir))
    current_sig = manager2._compute_source_signature()
    assert manager2._load_from_cache(current_sig) is False


def test_cache_rejected_when_source_unavailable(tmp_path):
    """When the source schemas are unavailable (signature cannot be
    computed), the cache must be rejected outright, not loaded unverified."""
    repo = _make_repo(tmp_path)
    cache_dir = tmp_path / "cache"

    manager1 = SchemaManager(str(repo), cache_dir=str(cache_dir))
    manager1.build_schema_registry()
    assert manager1.get_schema_count() == 1

    # A manager pointed at a repo with no schemas dir cannot compute a
    # signature -- the (otherwise valid) cache built above must be rejected.
    manager2 = SchemaManager(str(tmp_path / "does-not-exist"), cache_dir=str(cache_dir))
    assert manager2._compute_source_signature() is None
    assert manager2._load_from_cache(None) is False


def test_schema_manager_initialization():
    """Test that SchemaManager can be initialized"""
    # Use a dummy path for testing
    repo = _dummy_repo()
    cache = _dummy_cache()
    manager = SchemaManager(repo, cache_dir=cache)
    assert manager.repo_location == repo
    assert manager.cache_dir == Path(cache)
    assert manager.cache_file == Path(cache) / "normalized_schemas.json"
    assert len(manager.schemas) == 0
    assert not manager.is_initialized()


def test_schema_metadata_creation():
    """Test SchemaMetadata dataclass"""
    metadata = SchemaMetadata(
        module_name="@aws-mdaa/test-module",
        required_fields=["field1", "field2"],
        optional_fields=["field3"],
        defaults={"field3": "default_value"},
        field_types={"field1": "string", "field2": "number"},
        field_descriptions={"field1": "First field"},
        placeholders={"PLACEHOLDER1", "PLACEHOLDER2"},
        schema_path="/path/to/schema.json",
    )

    assert metadata.module_name == "@aws-mdaa/test-module"
    assert len(metadata.required_fields) == 2
    assert len(metadata.optional_fields) == 1
    assert metadata.defaults["field3"] == "default_value"
    assert metadata.field_types["field1"] == "string"
    assert "PLACEHOLDER1" in metadata.placeholders


def test_schema_metadata_to_dict():
    """Test SchemaMetadata to_dict conversion"""
    metadata = SchemaMetadata(
        module_name="@aws-mdaa/test-module",
        required_fields=["field1"],
        optional_fields=["field2"],
        placeholders={"PLACEHOLDER1"},
    )

    result = metadata.to_dict()
    assert isinstance(result, dict)
    assert result["module_name"] == "@aws-mdaa/test-module"
    assert result["required_fields"] == ["field1"]
    assert result["optional_fields"] == ["field2"]
    # Placeholders should be converted to list
    assert isinstance(result["placeholders"], list)
    assert "PLACEHOLDER1" in result["placeholders"]


def test_get_schema_not_found():
    """Test getting a schema that doesn't exist"""
    manager = SchemaManager(_dummy_repo())
    result = manager.get_schema("@aws-mdaa/nonexistent")
    assert result is None


def test_get_all_schemas_empty():
    """Test getting all schemas from empty registry"""
    manager = SchemaManager(_dummy_repo())
    schemas = manager.get_all_schemas()
    assert isinstance(schemas, list)
    assert len(schemas) == 0


def test_get_required_fields_not_found():
    """Test getting required fields for non-existent module"""
    manager = SchemaManager(_dummy_repo())
    fields = manager.get_required_fields("@aws-mdaa/nonexistent")
    assert isinstance(fields, list)
    assert len(fields) == 0


def test_get_optional_fields_not_found():
    """Test getting optional fields for non-existent module"""
    manager = SchemaManager(_dummy_repo())
    fields = manager.get_optional_fields("@aws-mdaa/nonexistent")
    assert isinstance(fields, list)
    assert len(fields) == 0


def test_get_defaults_not_found():
    """Test getting defaults for non-existent module"""
    manager = SchemaManager(_dummy_repo())
    defaults = manager.get_defaults("@aws-mdaa/nonexistent")
    assert isinstance(defaults, dict)
    assert len(defaults) == 0


def test_get_field_type_not_found():
    """Test getting field type for non-existent module"""
    manager = SchemaManager(_dummy_repo())
    field_type = manager.get_field_type("@aws-mdaa/nonexistent", "field1")
    assert field_type is None


def test_get_field_description_not_found():
    """Test getting field description for non-existent module"""
    manager = SchemaManager(_dummy_repo())
    description = manager.get_field_description("@aws-mdaa/nonexistent", "field1")
    assert description is None


def test_get_placeholders_not_found():
    """Test getting placeholders for non-existent module"""
    manager = SchemaManager(_dummy_repo())
    placeholders = manager.get_placeholders("@aws-mdaa/nonexistent")
    assert isinstance(placeholders, set)
    assert len(placeholders) == 0


def test_schema_manager_to_dict():
    """Test SchemaManager to_dict export"""
    manager = SchemaManager(_dummy_repo())
    result = manager.to_dict()
    assert isinstance(result, dict)
    assert len(result) == 0


def test_get_schema_count():
    """Test getting schema count"""
    manager = SchemaManager(_dummy_repo())
    count = manager.get_schema_count()
    assert count == 0


def test_extract_module_name_from_schema_data():
    """Test module name extraction from schema data"""
    manager = SchemaManager(_dummy_repo(), cache_dir=_dummy_cache())

    # Test with 'module' field
    schema_data = {"module": "@aws-mdaa/test-module"}
    schema_file = Path(tempfile.gettempdir()) / "schemas/@aws-mdaa/test-module/schema.json"
    name = manager._extract_module_name(schema_data, schema_file)
    assert name == "@aws-mdaa/test-module"

    # Test with 'name' field
    schema_data = {"name": "test-module"}
    name = manager._extract_module_name(schema_data, schema_file)
    assert name == "@aws-mdaa/test-module"


def test_extract_required_fields():
    """Test required fields extraction"""
    manager = SchemaManager(_dummy_repo())

    # Test with 'required' array
    schema_data = {
        "required": ["field1", "field2"],
        "properties": {"field1": {"type": "string"}, "field2": {"type": "number"}},
    }
    fields = manager._extract_required_fields(schema_data)
    assert "field1" in fields
    assert "field2" in fields

    # Test with required flag in properties
    schema_data = {
        "properties": {"field1": {"type": "string", "required": True}, "field2": {"type": "number"}}
    }
    fields = manager._extract_required_fields(schema_data)
    assert "field1" in fields
    assert "field2" not in fields


def test_extract_defaults():
    """Test default values extraction"""
    manager = SchemaManager(_dummy_repo())

    schema_data = {
        "properties": {
            "field1": {"type": "string", "default": "default_value"},
            "field2": {"type": "number", "default": 42},
            "field3": {"type": "boolean"},
        }
    }
    defaults = manager._extract_defaults(schema_data)
    assert defaults["field1"] == "default_value"
    assert defaults["field2"] == 42
    assert "field3" not in defaults


def test_extract_field_types():
    """Test field types extraction"""
    manager = SchemaManager(_dummy_repo())

    schema_data = {
        "properties": {
            "field1": {"type": "string"},
            "field2": {"type": "number"},
            "field3": {"type": "boolean"},
        }
    }
    types = manager._extract_field_types(schema_data)
    assert types["field1"] == "string"
    assert types["field2"] == "number"
    assert types["field3"] == "boolean"


def test_extract_placeholders():
    """Test placeholder extraction"""
    manager = SchemaManager(_dummy_repo())

    schema_data = {
        "properties": {
            "bucketName": {"type": "string", "default": "${DATA_BUCKET_NAME}"},
            "roleArn": {"type": "string", "default": "${EXECUTION_ROLE_ARN}"},
            "normalField": {"type": "string", "default": "normal_value"},
        }
    }
    placeholders = manager._extract_placeholders(schema_data)
    assert "DATA_BUCKET_NAME" in placeholders
    assert "EXECUTION_ROLE_ARN" in placeholders
    assert len(placeholders) == 2


def test_find_placeholders_recursive():
    """Test recursive placeholder finding"""
    manager = SchemaManager(_dummy_repo())
    placeholders = set()

    # Test with nested structure
    data = {
        "level1": {
            "level2": {"value": "${PLACEHOLDER1}"},
            "array": ["${PLACEHOLDER2}", {"nested": "${PLACEHOLDER3}"}],
        }
    }
    manager._find_placeholders_recursive(data, placeholders)
    assert "PLACEHOLDER1" in placeholders
    assert "PLACEHOLDER2" in placeholders
    assert "PLACEHOLDER3" in placeholders
    assert len(placeholders) == 3


def test_cache_file_paths():
    """Test cache file path configuration"""
    manager = SchemaManager(_dummy_repo(), cache_dir="/custom/cache")
    assert manager.cache_dir == Path("/custom/cache")
    assert manager.cache_file == Path("/custom/cache/normalized_schemas.json")


def test_clear_cache_no_file():
    """Test clearing cache when no file exists"""
    with tempfile.TemporaryDirectory() as tmpdir:
        manager = SchemaManager(_dummy_repo(), cache_dir=tmpdir)
        result = manager.clear_cache()
        assert not result  # No file to clear


def test_refresh_schemas(tmp_path):
    """Test force refresh functionality"""
    manager = SchemaManager(str(tmp_path / "test_repo"), cache_dir=str(tmp_path / "test_cache"))
    # Should not raise an error even with invalid repo
    manager.refresh_schemas()
    assert not manager.is_initialized()  # Will fail to initialize with invalid repo


# ============================================================================
# Schema Search Capabilities Tests (Task 14)
# ============================================================================


def test_search_by_module_name_exact():
    """Test exact module name search"""
    manager = SchemaManager(_dummy_repo())

    # Add test schemas
    manager.schemas["@aws-mdaa/athena-workgroup"] = SchemaMetadata(
        module_name="@aws-mdaa/athena-workgroup", required_fields=["workgroupName"]
    )
    manager.schemas["@aws-mdaa/athena-database"] = SchemaMetadata(
        module_name="@aws-mdaa/athena-database", required_fields=["databaseName"]
    )

    # Test exact match with fuzzy=False
    results = manager.search_by_module_name("@aws-mdaa/athena-workgroup", fuzzy=False)
    assert len(results) == 1
    assert results[0].module_name == "@aws-mdaa/athena-workgroup"


def test_search_by_module_name_fuzzy():
    """Test fuzzy module name search"""
    manager = SchemaManager(_dummy_repo())

    # Add test schemas
    manager.schemas["@aws-mdaa/athena-workgroup"] = SchemaMetadata(
        module_name="@aws-mdaa/athena-workgroup", required_fields=["workgroupName"]
    )
    manager.schemas["@aws-mdaa/athena-database"] = SchemaMetadata(
        module_name="@aws-mdaa/athena-database", required_fields=["databaseName"]
    )
    manager.schemas["@aws-mdaa/glue-catalog"] = SchemaMetadata(
        module_name="@aws-mdaa/glue-catalog", required_fields=["catalogName"]
    )

    # Test fuzzy search for "athena"
    results = manager.search_by_module_name("athena", fuzzy=True)
    assert len(results) == 2
    assert all("athena" in r.module_name.lower() for r in results)

    # Test fuzzy search for partial match
    results = manager.search_by_module_name("workgroup", fuzzy=True)
    assert len(results) == 1
    assert results[0].module_name == "@aws-mdaa/athena-workgroup"


def test_search_by_module_name_empty_query():
    """Test search with empty query"""
    manager = SchemaManager(_dummy_repo())
    results = manager.search_by_module_name("", fuzzy=True)
    assert len(results) == 0


def test_search_by_module_name_relevance_ordering():
    """Test that search results are ordered by relevance"""
    manager = SchemaManager(_dummy_repo())

    # Add test schemas
    manager.schemas["@aws-mdaa/athena"] = SchemaMetadata(
        module_name="@aws-mdaa/athena", required_fields=["name"]
    )
    manager.schemas["@aws-mdaa/athena-workgroup"] = SchemaMetadata(
        module_name="@aws-mdaa/athena-workgroup", required_fields=["workgroupName"]
    )
    manager.schemas["@aws-mdaa/glue-athena-integration"] = SchemaMetadata(
        module_name="@aws-mdaa/glue-athena-integration", required_fields=["integrationName"]
    )

    # Search for "athena" - exact match should come first
    results = manager.search_by_module_name("athena", fuzzy=True)
    assert len(results) == 3
    # Exact match "@aws-mdaa/athena" should be first
    assert results[0].module_name == "@aws-mdaa/athena"


def test_search_by_property():
    """Test property-based search"""
    manager = SchemaManager(_dummy_repo())

    # Add test schemas
    manager.schemas["@aws-mdaa/athena-workgroup"] = SchemaMetadata(
        module_name="@aws-mdaa/athena-workgroup",
        required_fields=["workgroupName", "outputBucket"],
        optional_fields=["encryption"],
    )
    manager.schemas["@aws-mdaa/s3-bucket"] = SchemaMetadata(
        module_name="@aws-mdaa/s3-bucket",
        required_fields=["bucketName"],
        optional_fields=["encryption", "versioning"],
    )
    manager.schemas["@aws-mdaa/glue-catalog"] = SchemaMetadata(
        module_name="@aws-mdaa/glue-catalog", required_fields=["catalogName"]
    )

    # Search for modules with "encryption" property
    results = manager.search_by_property("encryption")
    assert len(results) == 2
    module_names = [r.module_name for r in results]
    assert "@aws-mdaa/athena-workgroup" in module_names
    assert "@aws-mdaa/s3-bucket" in module_names


def test_search_by_property_case_insensitive():
    """Test that property search is case-insensitive"""
    manager = SchemaManager(_dummy_repo())

    manager.schemas["@aws-mdaa/test-module"] = SchemaMetadata(
        module_name="@aws-mdaa/test-module", required_fields=["BucketName"]
    )

    # Search with different case
    results = manager.search_by_property("bucketname")
    assert len(results) == 1
    assert results[0].module_name == "@aws-mdaa/test-module"


def test_search_by_property_empty():
    """Test property search with empty query"""
    manager = SchemaManager(_dummy_repo())
    results = manager.search_by_property("")
    assert len(results) == 0


def test_search_by_properties():
    """Test search for modules with multiple properties"""
    manager = SchemaManager(_dummy_repo())

    # Add test schemas
    manager.schemas["@aws-mdaa/athena-workgroup"] = SchemaMetadata(
        module_name="@aws-mdaa/athena-workgroup",
        required_fields=["workgroupName", "outputBucket", "encryption"],
    )
    manager.schemas["@aws-mdaa/s3-bucket"] = SchemaMetadata(
        module_name="@aws-mdaa/s3-bucket", required_fields=["bucketName", "encryption"]
    )
    manager.schemas["@aws-mdaa/glue-catalog"] = SchemaMetadata(
        module_name="@aws-mdaa/glue-catalog", required_fields=["catalogName"]
    )

    # Search for modules with both "outputBucket" and "encryption"
    results = manager.search_by_properties(["outputBucket", "encryption"])
    assert len(results) == 1
    assert results[0].module_name == "@aws-mdaa/athena-workgroup"

    # Search for modules with "encryption" only
    results = manager.search_by_properties(["encryption"])
    assert len(results) == 2


def test_search_by_properties_empty():
    """Test search with empty properties list"""
    manager = SchemaManager(_dummy_repo())
    results = manager.search_by_properties([])
    assert len(results) == 0


def test_search_by_capability():
    """Test capability-based search"""
    manager = SchemaManager(_dummy_repo())

    # Add test schemas
    manager.schemas["@aws-mdaa/athena-workgroup"] = SchemaMetadata(
        module_name="@aws-mdaa/athena-workgroup",
        required_fields=["workgroupName"],
        field_descriptions={"workgroupName": "Athena workgroup for queries"},
    )
    manager.schemas["@aws-mdaa/athena-database"] = SchemaMetadata(
        module_name="@aws-mdaa/athena-database", required_fields=["databaseName"]
    )
    manager.schemas["@aws-mdaa/bedrock-agent"] = SchemaMetadata(
        module_name="@aws-mdaa/bedrock-agent", required_fields=["agentName"]
    )
    manager.schemas["@aws-mdaa/s3-bucket"] = SchemaMetadata(
        module_name="@aws-mdaa/s3-bucket", required_fields=["bucketName"]
    )

    # Search for "athena" capability
    results = manager.search_by_capability("athena")
    assert len(results) == 2
    module_names = [r.module_name for r in results]
    assert "@aws-mdaa/athena-workgroup" in module_names
    assert "@aws-mdaa/athena-database" in module_names

    # Search for "bedrock" capability
    results = manager.search_by_capability("bedrock")
    assert len(results) == 1
    assert results[0].module_name == "@aws-mdaa/bedrock-agent"


def test_search_by_capability_relevance():
    """Test that capability search orders by relevance"""
    manager = SchemaManager(_dummy_repo())

    # Add test schemas
    manager.schemas["@aws-mdaa/athena"] = SchemaMetadata(
        module_name="@aws-mdaa/athena", required_fields=["name"]
    )
    manager.schemas["@aws-mdaa/athena-workgroup"] = SchemaMetadata(
        module_name="@aws-mdaa/athena-workgroup", required_fields=["workgroupName"]
    )
    manager.schemas["@aws-mdaa/glue-catalog"] = SchemaMetadata(
        module_name="@aws-mdaa/glue-catalog", required_fields=["athenaIntegration"]
    )

    # Search for "athena" - exact module name match should rank higher
    results = manager.search_by_capability("athena")
    assert len(results) == 3
    # "@aws-mdaa/athena" should rank highest (exact match)
    assert results[0].module_name == "@aws-mdaa/athena"


def test_search_by_capability_empty():
    """Test capability search with empty query"""
    manager = SchemaManager(_dummy_repo())
    results = manager.search_by_capability("")
    assert len(results) == 0


def test_search_by_field_type():
    """Test search by field type"""
    manager = SchemaManager(_dummy_repo())

    # Add test schemas
    manager.schemas["@aws-mdaa/athena-workgroup"] = SchemaMetadata(
        module_name="@aws-mdaa/athena-workgroup",
        required_fields=["workgroupName"],
        field_types={"workgroupName": "string", "maxConcurrency": "number"},
    )
    manager.schemas["@aws-mdaa/s3-bucket"] = SchemaMetadata(
        module_name="@aws-mdaa/s3-bucket",
        required_fields=["bucketName"],
        field_types={"bucketName": "string", "versioning": "boolean"},
    )
    manager.schemas["@aws-mdaa/glue-catalog"] = SchemaMetadata(
        module_name="@aws-mdaa/glue-catalog",
        required_fields=["catalogName"],
        field_types={"catalogName": "string"},
    )

    # Search for modules with boolean fields
    results = manager.search_by_field_type("boolean")
    assert len(results) == 1
    assert results[0].module_name == "@aws-mdaa/s3-bucket"

    # Search for modules with string fields
    results = manager.search_by_field_type("string")
    assert len(results) == 3


def test_search_by_field_type_empty():
    """Test field type search with empty query"""
    manager = SchemaManager(_dummy_repo())
    results = manager.search_by_field_type("")
    assert len(results) == 0


def test_search_by_placeholder():
    """Test search by placeholder"""
    manager = SchemaManager(_dummy_repo())

    # Add test schemas
    manager.schemas["@aws-mdaa/athena-workgroup"] = SchemaMetadata(
        module_name="@aws-mdaa/athena-workgroup",
        required_fields=["workgroupName"],
        placeholders={"DATA_BUCKET_NAME", "EXECUTION_ROLE_ARN"},
    )
    manager.schemas["@aws-mdaa/s3-bucket"] = SchemaMetadata(
        module_name="@aws-mdaa/s3-bucket",
        required_fields=["bucketName"],
        placeholders={"DATA_BUCKET_NAME"},
    )
    manager.schemas["@aws-mdaa/glue-catalog"] = SchemaMetadata(
        module_name="@aws-mdaa/glue-catalog",
        required_fields=["catalogName"],
        placeholders={"CATALOG_ID"},
    )

    # Search for modules with DATA_BUCKET_NAME placeholder
    results = manager.search_by_placeholder("DATA_BUCKET_NAME")
    assert len(results) == 2
    module_names = [r.module_name for r in results]
    assert "@aws-mdaa/athena-workgroup" in module_names
    assert "@aws-mdaa/s3-bucket" in module_names

    # Search for modules with EXECUTION_ROLE_ARN placeholder
    results = manager.search_by_placeholder("EXECUTION_ROLE_ARN")
    assert len(results) == 1
    assert results[0].module_name == "@aws-mdaa/athena-workgroup"


def test_search_by_placeholder_case_insensitive():
    """Test that placeholder search is case-insensitive"""
    manager = SchemaManager(_dummy_repo())

    manager.schemas["@aws-mdaa/test-module"] = SchemaMetadata(
        module_name="@aws-mdaa/test-module",
        required_fields=["name"],
        placeholders={"DATA_BUCKET_NAME"},
    )

    # Search with lowercase (should be converted to uppercase)
    results = manager.search_by_placeholder("data_bucket_name")
    assert len(results) == 1
    assert results[0].module_name == "@aws-mdaa/test-module"


def test_search_by_placeholder_empty():
    """Test placeholder search with empty query"""
    manager = SchemaManager(_dummy_repo())
    results = manager.search_by_placeholder("")
    assert len(results) == 0


def test_search_schemas_unified():
    """Test unified search interface with multiple criteria"""
    manager = SchemaManager(_dummy_repo())

    # Add test schemas
    manager.schemas["@aws-mdaa/athena-workgroup"] = SchemaMetadata(
        module_name="@aws-mdaa/athena-workgroup",
        required_fields=["workgroupName", "encryption"],
        field_types={"workgroupName": "string", "encryption": "boolean"},
        placeholders={"DATA_BUCKET_NAME"},
    )
    manager.schemas["@aws-mdaa/athena-database"] = SchemaMetadata(
        module_name="@aws-mdaa/athena-database",
        required_fields=["databaseName"],
        field_types={"databaseName": "string"},
    )
    manager.schemas["@aws-mdaa/s3-bucket"] = SchemaMetadata(
        module_name="@aws-mdaa/s3-bucket",
        required_fields=["bucketName", "encryption"],
        field_types={"bucketName": "string", "encryption": "boolean"},
        placeholders={"DATA_BUCKET_NAME"},
    )

    # Search with multiple criteria (module_name + property)
    results = manager.search_schemas(module_name="athena", property_name="encryption", fuzzy=True)
    assert len(results) == 1
    assert results[0].module_name == "@aws-mdaa/athena-workgroup"

    # Search with capability + field_type
    results = manager.search_schemas(capability="athena", field_type="boolean")
    assert len(results) == 1
    assert results[0].module_name == "@aws-mdaa/athena-workgroup"

    # Search with placeholder only
    results = manager.search_schemas(placeholder="DATA_BUCKET_NAME")
    assert len(results) == 2


def test_search_schemas_no_criteria():
    """Test unified search with no criteria returns all schemas"""
    manager = SchemaManager(_dummy_repo())

    # Add test schemas
    manager.schemas["@aws-mdaa/athena-workgroup"] = SchemaMetadata(
        module_name="@aws-mdaa/athena-workgroup", required_fields=["workgroupName"]
    )
    manager.schemas["@aws-mdaa/s3-bucket"] = SchemaMetadata(
        module_name="@aws-mdaa/s3-bucket", required_fields=["bucketName"]
    )

    # Search with no criteria
    results = manager.search_schemas()
    assert len(results) == 2


def test_search_schemas_no_matches():
    """Test unified search with criteria that match nothing"""
    manager = SchemaManager(_dummy_repo())

    # Add test schemas
    manager.schemas["@aws-mdaa/athena-workgroup"] = SchemaMetadata(
        module_name="@aws-mdaa/athena-workgroup", required_fields=["workgroupName"]
    )

    # Search for non-existent capability
    results = manager.search_schemas(capability="nonexistent")
    assert len(results) == 0


def test_search_deterministic():
    """Test that search results are deterministic (same input = same output)"""
    manager = SchemaManager(_dummy_repo())

    # Add test schemas
    manager.schemas["@aws-mdaa/athena-workgroup"] = SchemaMetadata(
        module_name="@aws-mdaa/athena-workgroup", required_fields=["workgroupName"]
    )
    manager.schemas["@aws-mdaa/athena-database"] = SchemaMetadata(
        module_name="@aws-mdaa/athena-database", required_fields=["databaseName"]
    )

    # Run same search multiple times
    results1 = manager.search_by_capability("athena")
    results2 = manager.search_by_capability("athena")
    results3 = manager.search_by_capability("athena")

    # Results should be identical
    assert len(results1) == len(results2) == len(results3)
    assert [r.module_name for r in results1] == [r.module_name for r in results2]
    assert [r.module_name for r in results2] == [r.module_name for r in results3]


def test_search_instant_no_io():
    """Test that search operations don't perform file I/O"""
    import time

    manager = SchemaManager(_dummy_repo())

    # Add multiple test schemas
    for i in range(100):
        manager.schemas[f"@aws-mdaa/test-module-{i}"] = SchemaMetadata(
            module_name=f"@aws-mdaa/test-module-{i}",
            required_fields=["field1", "field2"],
            field_types={"field1": "string"},
        )

    # Measure search time (should be instant, < 10ms for 100 schemas)
    start = time.time()
    results = manager.search_by_module_name("test-module", fuzzy=True)
    elapsed = time.time() - start

    assert len(results) == 100
    assert elapsed < 0.01  # Should complete in less than 10ms
