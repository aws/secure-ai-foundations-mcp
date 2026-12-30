# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Test capability mapper with real Secure AI Foundations repository
"""

import json
import os
from pathlib import Path

from ingestion.capability_mapper import load_or_build_capability_mapper
from ingestion.module_index import ModuleIndex


def test_real_capability_mapper():
    """Test capability mapper with real Secure AI Foundations repository"""

    repo_location = os.getenv("MDAA_REPO_LOCATION", "")

    print("=" * 80)
    print("TESTING CAPABILITY MAPPER WITH REAL Secure AI Foundations REPOSITORY")
    print("=" * 80)
    print(f"\nRepository location: {repo_location}")

    # Check if repo exists
    if not repo_location or not Path(repo_location).exists():
        print(f"\n❌ ERROR: Repository not found at {repo_location}")
        print("Please set MDAA_REPO_LOCATION environment variable to the correct path")
        return

    print("\n1. Building Module Index...")
    print("-" * 80)
    module_index = ModuleIndex(repo_location)
    module_index.build_index()

    print("✓ Module index built successfully")
    print(f"  Total modules found: {module_index.get_module_count()}")

    # Show some sample modules
    print("\n  Sample modules:")
    for module_name in list(module_index.modules.keys())[:5]:
        print(f"    - {module_name}")
    if module_index.get_module_count() > 5:
        print(f"    ... and {module_index.get_module_count() - 5} more")

    print("\n2. Building/Loading Capability Mapper...")
    print("-" * 80)

    # Use .cache/registry_data directory for JSON persistence
    json_path = ".cache/registry_data/capability_mapping.json"

    # Check if JSON already exists
    json_exists_before = Path(json_path).exists()
    if json_exists_before:
        print(f"  JSON cache found at {json_path}")
        print("  Will load from cache (fast path)")
    else:
        print("  No JSON cache found")
        print("  Will build from repository (slow path)")

    # Load or build capability mapper
    capability_mapper = load_or_build_capability_mapper(module_index, json_path=json_path)

    print("\n✓ Capability mapper initialized successfully")
    print(f"  Total capabilities mapped: {capability_mapper.get_capability_count()}")

    print("\n3. Sample Capability Mappings...")
    print("-" * 80)

    # Test some common capabilities
    test_capabilities = ["athena", "s3", "glue", "datalake", "sagemaker", "emr", "redshift"]

    for capability in test_capabilities:
        modules = capability_mapper.resolve_capability(capability)
        if modules:
            print(f"\n  '{capability}' → {len(modules)} module(s)")
            for module in modules[:3]:  # Show first 3
                print(f"    - {module}")
            if len(modules) > 3:
                print(f"    ... and {len(modules) - 3} more")

    print("\n4. Testing Validation...")
    print("-" * 80)

    # Test resolve_with_validation
    result = capability_mapper.resolve_with_validation("athena")
    print("\n  Validation result for 'athena':")
    print(f"    Match type: {result['match_type']}")
    print(f"    Modules found: {len(result['modules'])}")
    print(f"    All valid: {result['all_valid']}")
    print(f"    Filtered count: {result['filtered_count']}")

    print("\n5. Examining Generated JSON File...")
    print("-" * 80)

    # Read and display JSON structure
    if Path(json_path).exists():
        with open(json_path) as f:
            json_data = json.load(f)

        print(f"\n  JSON file location: {json_path}")
        print(f"  File size: {Path(json_path).stat().st_size / 1024:.2f} KB")

        print("\n  Metadata:")
        for key, value in json_data.get("metadata", {}).items():
            print(f"    {key}: {value}")

        print(f"\n  Total capabilities in JSON: {len(json_data.get('capability_mapping', {}))}")

        # Show first 10 capabilities
        print("\n  Sample capability mappings from JSON:")
        for capability, modules in list(json_data.get("capability_mapping", {}).items())[:10]:
            print(f"    {capability}: {modules}")

        if len(json_data.get("capability_mapping", {})) > 10:
            print(
                f"    ... and {len(json_data.get('capability_mapping', {})) - 10} more capabilities"
            )
    else:
        print(f"\n  ❌ JSON file not found at {json_path}")

    print("\n6. Testing Smart Loading (Second Load)...")
    print("-" * 80)

    # Load again to test smart loading
    print("  Loading capability mapper again (should use JSON cache)...")
    capability_mapper2 = load_or_build_capability_mapper(module_index, json_path=json_path)

    print("✓ Second load completed")
    print(f"  Capabilities: {capability_mapper2.get_capability_count()}")
    print(
        f"  Matches first load: {capability_mapper.get_capability_count() == capability_mapper2.get_capability_count()}"
    )

    print("\n" + "=" * 80)
    print("✅ CAPABILITY MAPPER TEST COMPLETED SUCCESSFULLY!")
    print("=" * 80)


if __name__ == "__main__":
    test_real_capability_mapper()
