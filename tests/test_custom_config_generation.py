# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Test custom configuration generation end-to-end
"""

import os
from pathlib import Path

import pytest

from app.engines.custom_config_builder import CustomConfigBuilder
from app.engines.dependency_resolver import DependencyResolver
from app.engines.schema_config_generator import SchemaConfigGenerator
from ingestion.module_index import get_module_index, load_or_build_module_index
from ingestion.schema_manager import get_schema_manager, initialize_schema_manager

# Skip all tests in this file if Secure AI Foundations repo cache doesn't exist
pytestmark = pytest.mark.skipif(
    not os.path.exists(".cache/mdaa_repo"),
    reason="Secure AI Foundations repo cache not available - run ingestion first",
)


def test_schema_manager_initialization():
    """Test that schema manager initializes correctly"""
    repo_location = ".cache/mdaa_repo"

    # Initialize schema manager
    initialize_schema_manager(repo_location)
    schema_manager = get_schema_manager()

    assert schema_manager is not None, "Schema manager should be initialized"
    assert schema_manager.is_initialized(), "Schema manager should be marked as initialized"

    schema_count = schema_manager.get_schema_count()
    print(f"\n✓ Schema manager initialized with {schema_count} schemas")
    assert schema_count > 0, "Should have loaded schemas"


def test_schema_lookup():
    """Test that specific schemas can be found"""
    schema_manager = get_schema_manager()

    test_modules = [
        "@aws-mdaa/datalake",
        "@aws-mdaa/glue-catalog",
        "@aws-mdaa/lakeformation-settings",
        "@aws-mdaa/lakeformation-access-control",
        "@aws-mdaa/athena-workgroup",
        "@aws-mdaa/quicksight-namespace",
        "@aws-mdaa/quicksight-project",
    ]

    print("\n\nTesting schema lookups:")
    for module_name in test_modules:
        schema = schema_manager.get_schema(module_name)
        if schema:
            print(f"  ✓ {module_name}: Found")
            print(f"    - Required fields: {schema.required_fields}")
            print(f"    - Optional fields: {len(schema.optional_fields)} fields")
        else:
            print(f"  ✗ {module_name}: NOT FOUND")
            # List all available schemas for debugging
            all_schemas = schema_manager.get_all_schemas()
            print(f"\n  Available schemas ({len(all_schemas)}):")
            for s in all_schemas[:10]:
                print(f"    - {s.module_name}")

        assert schema is not None, f"Schema should be found for {module_name}"


def test_module_index_initialization():
    """Test that module index initializes correctly"""
    repo_location = ".cache/mdaa_repo"

    # Load or build module index
    module_index = load_or_build_module_index(repo_location)

    assert module_index is not None, "Module index should be initialized"
    assert module_index.is_initialized(), "Module index should be marked as initialized"

    module_count = len(module_index.get_all_modules())
    print(f"\n✓ Module index initialized with {module_count} modules")
    assert module_count > 0, "Should have loaded modules"


def test_dependency_resolution():
    """Test dependency resolution for the module list"""
    module_index = get_module_index()

    test_modules = [
        "@aws-mdaa/datalake",
        "@aws-mdaa/glue-catalog",
        "@aws-mdaa/lakeformation-settings",
        "@aws-mdaa/lakeformation-access-control",
        "@aws-mdaa/athena-workgroup",
        "@aws-mdaa/quicksight-namespace",
        "@aws-mdaa/quicksight-project",
    ]

    resolver = DependencyResolver(module_index)
    result = resolver.resolve_dependencies(test_modules, include_transitive=True)

    print("\n\nDependency Resolution:")
    print(f"  Input modules: {len(test_modules)}")
    print(f"  Resolved modules: {len(result.ordered_modules)}")
    print(f"  Success: {result.success}")
    print(f"  Missing dependencies: {len(result.missing_dependencies)}")

    if result.missing_dependencies:
        print("\n  Missing dependencies:")
        for dep in result.missing_dependencies:
            print(f"    - {dep}")

    if result.warnings:
        print("\n  Warnings:")
        for warning in result.warnings:
            print(f"    - {warning}")

    print("\n  Ordered modules:")
    for i, module in enumerate(result.ordered_modules, 1):
        print(f"    {i}. {module}")


def test_schema_config_generation():
    """Test schema-based config generation"""
    schema_manager = get_schema_manager()

    test_modules = [
        "@aws-mdaa/datalake",
        "@aws-mdaa/glue-catalog",
        "@aws-mdaa/lakeformation-settings",
        "@aws-mdaa/lakeformation-access-control",
        "@aws-mdaa/athena-workgroup",
        "@aws-mdaa/quicksight-namespace",
        "@aws-mdaa/quicksight-project",
    ]

    generator = SchemaConfigGenerator(schema_manager)
    result = generator.generate_configs_for_modules(test_modules, include_optional=False)

    print("\n\nSchema Config Generation:")
    print(f"  Success: {result.success}")
    print(f"  Modules processed: {len(result.module_configs)}")
    print(f"  Errors: {len(result.errors)}")
    print(f"  Warnings: {len(result.warnings)}")

    if result.errors:
        print("\n  Errors:")
        for error in result.errors:
            print(f"    - {error}")

    if result.warnings:
        print("\n  Warnings:")
        for warning in result.warnings[:5]:
            print(f"    - {warning}")

    print("\n  Generated configs:")
    for module_config in result.module_configs:
        print(f"    - {module_config.module_name}:")
        print(f"      Required fields filled: {len(module_config.required_fields_filled)}")
        print(f"      Placeholders used: {len(module_config.placeholders_used)}")
        if module_config.validation_errors:
            print(f"      Validation errors: {module_config.validation_errors}")

    assert result.success, f"Config generation should succeed. Errors: {result.errors}"


def test_full_custom_config_build():
    """Test full custom configuration build"""
    module_index = get_module_index()
    schema_manager = get_schema_manager()

    test_modules = [
        "@aws-mdaa/datalake",
        "@aws-mdaa/glue-catalog",
        "@aws-mdaa/lakeformation-settings",
        "@aws-mdaa/lakeformation-access-control",
        "@aws-mdaa/athena-workgroup",
        "@aws-mdaa/quicksight-namespace",
        "@aws-mdaa/quicksight-project",
    ]

    # Ensure output directory exists
    output_dir = Path("test_output")
    output_dir.mkdir(exist_ok=True)

    builder = CustomConfigBuilder(
        module_index=module_index, schema_manager=schema_manager, output_dir="test_output"
    )

    result = builder.build_configuration(
        required_modules=test_modules,
        organization="test-org",
        environment="dev",
        region="us-east-1",
        account_id="123456789012",
    )

    print("\n\nFull Custom Config Build:")
    print(f"  Success: {result.success}")
    print(f"  Config path: {result.config_path}")
    print(f"  Modules included: {len(result.modules_included)}")
    print(f"  Placeholders resolved: {result.placeholders_resolved}")
    print(f"  Unresolved placeholders: {len(result.unresolved_placeholders)}")
    print(f"  Errors: {len(result.errors)}")
    print(f"  Warnings: {len(result.warnings)}")

    if result.errors:
        print("\n  Errors:")
        for error in result.errors:
            print(f"    - {error}")

    if result.warnings:
        print("\n  Warnings:")
        for warning in result.warnings[:5]:
            print(f"    - {warning}")

    # Check if config file was created
    config_path = Path(result.config_path)
    assert config_path.exists(), f"Config file should exist at {config_path}"

    # Read and validate the config
    with open(config_path) as f:
        import yaml

        config = yaml.safe_load(f)

    print("\n  Generated config structure:")
    print(f"    - Organization: {config.get('organization')}")
    print(f"    - Domains: {list(config.get('domains', {}).keys())}")

    for domain_name, domain_config in config.get("domains", {}).items():
        envs = domain_config.get("environments", {})
        for env_name, env_config in envs.items():
            modules = env_config.get("modules", {})
            print(f"    - Domain '{domain_name}' / Env '{env_name}': {len(modules)} modules")
            for module_key, module_entry in list(modules.items())[:3]:
                print(f"      - {module_key}: {module_entry.get('module_path')}")

    assert result.success, f"Build should succeed. Errors: {result.errors}"


if __name__ == "__main__":
    # Run tests in order
    print("=" * 80)
    print("CUSTOM CONFIG GENERATION TESTS")
    print("=" * 80)

    try:
        test_schema_manager_initialization()
        test_schema_lookup()
        test_module_index_initialization()
        test_dependency_resolution()
        test_schema_config_generation()
        test_full_custom_config_build()

        print("\n" + "=" * 80)
        print("✓ ALL TESTS PASSED")
        print("=" * 80)
    except AssertionError as e:
        print(f"\n✗ TEST FAILED: {e}")
        raise
    except Exception as e:
        print(f"\n✗ UNEXPECTED ERROR: {e}")
        import traceback

        traceback.print_exc()
        raise
