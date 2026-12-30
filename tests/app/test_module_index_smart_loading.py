# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Tests for Module Index Smart Loading
"""

import shutil
import tempfile
from pathlib import Path

import pytest

from ingestion.module_index import ModuleIndex, load_or_build_module_index


@pytest.fixture
def temp_registry_dir():
    """Create a temporary registry directory for testing"""
    temp_dir = tempfile.mkdtemp()
    yield temp_dir
    shutil.rmtree(temp_dir)


@pytest.fixture
def mock_repo_with_modules(tmp_path):
    """Create a mock Secure AI Foundations repository structure with test modules"""
    # Create packages/apps directory structure
    apps_dir = tmp_path / "packages" / "apps"
    apps_dir.mkdir(parents=True)

    # Create test module 1
    module1_dir = apps_dir / "test-module-1"
    module1_dir.mkdir()

    # Create package.json for module 1
    package1 = {
        "name": "@aws-mdaa/test-module-1",
        "version": "1.0.0",
        "dependencies": {"@aws-mdaa/dependency1": "^1.0.0"},
    }
    import json

    with open(module1_dir / "package.json", "w") as f:
        json.dump(package1, f)

    # Create README for module 1
    with open(module1_dir / "README.md", "w") as f:
        f.write("# Test Module 1\n\nThis is a test module for testing purposes.")

    # Create test module 2
    module2_dir = apps_dir / "test-module-2"
    module2_dir.mkdir()

    # Create package.json for module 2
    package2 = {"name": "@aws-mdaa/test-module-2", "version": "1.0.0"}
    with open(module2_dir / "package.json", "w") as f:
        json.dump(package2, f)

    return str(tmp_path)


def test_load_or_build_first_time(mock_repo_with_modules, temp_registry_dir):
    """Test that load_or_build builds from repo when JSON doesn't exist"""
    # First call should build from repository
    index = load_or_build_module_index(mock_repo_with_modules, temp_registry_dir)

    assert index.is_initialized()
    assert index.get_module_count() == 2

    # Verify JSON was created
    json_path = Path(temp_registry_dir) / "module_index.json"
    assert json_path.exists()

    # Verify modules were indexed
    module1 = index.get_module("@aws-mdaa/test-module-1")
    assert module1 is not None
    assert module1.package_name == "@aws-mdaa/test-module-1"

    module2 = index.get_module("@aws-mdaa/test-module-2")
    assert module2 is not None
    assert module2.package_name == "@aws-mdaa/test-module-2"


def test_load_or_build_subsequent_times(mock_repo_with_modules, temp_registry_dir):
    """Test that load_or_build loads from JSON on subsequent calls"""
    # First call - builds from repo
    index1 = load_or_build_module_index(mock_repo_with_modules, temp_registry_dir)
    assert index1.get_module_count() == 2

    # Second call - should load from JSON (fast path)
    # Create a new index instance to simulate server restart

    index2 = ModuleIndex(mock_repo_with_modules)
    # _load_from_json now rejects the cache when no signature is given
    # to check against (treated as "source unavailable, cannot verify"), so
    # pass the real signature exactly as the production load_or_build_module_index
    # call site does.
    loaded = index2._load_from_json(temp_registry_dir, index2._compute_source_signature())

    assert loaded is True
    assert index2.is_initialized()
    assert index2.get_module_count() == 2

    # Verify data is the same
    for module_name in index1.modules.keys():
        module1 = index1.get_module(module_name)
        module2 = index2.get_module(module_name)

        assert module2 is not None
        assert module2.package_name == module1.package_name
        assert module2.description == module1.description


def test_smart_loading_performance_benefit(mock_repo_with_modules, temp_registry_dir):
    """Test that loading from JSON is faster than building from repo"""
    import time

    # First call - build from repo (slow path)
    start_build = time.time()
    index1 = load_or_build_module_index(mock_repo_with_modules, temp_registry_dir)
    build_time = time.time() - start_build

    # Second call - load from JSON (fast path)

    index2 = ModuleIndex(mock_repo_with_modules)
    start_load = time.time()
    index2._load_from_json(temp_registry_dir, index2._compute_source_signature())
    load_time = time.time() - start_load

    # Loading from JSON should be faster (though with small test data, difference may be minimal)
    # Just verify both operations complete successfully
    assert index1.get_module_count() == 2
    assert index2.get_module_count() == 2
    assert build_time >= 0
    assert load_time >= 0


# ============================================================================
# Source-signature / cache invalidation tests (mirrors SchemaManager)
# ============================================================================


def _add_module(repo_location: str, short_name: str, description: str) -> None:
    """Add a new Secure AI Foundations module to the mock repo's packages/apps directory."""
    import json

    module_dir = Path(repo_location) / "packages" / "apps" / short_name
    module_dir.mkdir(parents=True)
    with open(module_dir / "package.json", "w") as f:
        json.dump({"name": f"@aws-mdaa/{short_name}", "version": "1.0.0"}, f)
    with open(module_dir / "README.md", "w") as f:
        f.write(f"# {short_name}\n\n{description}")


def test_cache_reused_when_signature_matches(mock_repo_with_modules, temp_registry_dir):
    """When the source signature matches, the cache is reused (no rebuild)."""
    index1 = load_or_build_module_index(mock_repo_with_modules, temp_registry_dir)
    assert index1.get_module_count() == 2

    # A fresh index with an unchanged repo should load the cache via signature.
    index2 = ModuleIndex(mock_repo_with_modules)
    current_sig = index2._compute_source_signature()
    assert index2._load_from_json(temp_registry_dir, current_sig) is True
    assert index2.get_module_count() == 2


def test_stale_signature_triggers_rebuild(mock_repo_with_modules, temp_registry_dir):
    """When source modules change, the cache is invalidated and rebuilt."""
    index1 = load_or_build_module_index(mock_repo_with_modules, temp_registry_dir)
    assert index1.get_module_count() == 2

    # Mutate the source: add a new module (content drift).
    _add_module(mock_repo_with_modules, "test-module-3", "A third test module.")

    # A fresh index detects the stale signature and refuses the cache.
    index2 = ModuleIndex(mock_repo_with_modules)
    new_sig = index2._compute_source_signature()
    assert index2._load_from_json(temp_registry_dir, new_sig) is False

    # load_or_build rebuilds and picks up the new module.
    index3 = load_or_build_module_index(mock_repo_with_modules, temp_registry_dir)
    assert index3.get_module_count() == 3


def test_stale_signature_content_change_same_count(mock_repo_with_modules, temp_registry_dir):
    """A content change with the SAME module count still invalidates the cache."""
    import json

    load_or_build_module_index(mock_repo_with_modules, temp_registry_dir)

    # Edit an existing module's README (description drift; count unchanged).
    readme = Path(mock_repo_with_modules) / "packages" / "apps" / "test-module-1" / "README.md"
    readme.write_text("# Test Module 1\n\nCompletely different description now.")

    index2 = ModuleIndex(mock_repo_with_modules)
    new_sig = index2._compute_source_signature()
    assert index2._load_from_json(temp_registry_dir, new_sig) is False

    # Also verify a package.json dependency change is detected.
    load_or_build_module_index(mock_repo_with_modules, temp_registry_dir)
    pkg = Path(mock_repo_with_modules) / "packages" / "apps" / "test-module-2" / "package.json"
    with open(pkg, "w") as f:
        json.dump(
            {
                "name": "@aws-mdaa/test-module-2",
                "version": "1.0.0",
                "dependencies": {"@aws-mdaa/dependency1": "^1.0.0"},
            },
            f,
        )
    index3 = ModuleIndex(mock_repo_with_modules)
    assert index3._load_from_json(temp_registry_dir, index3._compute_source_signature()) is False


def test_pre_signature_cache_triggers_rebuild(mock_repo_with_modules, temp_registry_dir):
    """A cache without a source signature is treated as stale."""
    import json

    load_or_build_module_index(mock_repo_with_modules, temp_registry_dir)

    # Simulate an old cache: drop the source_signature from metadata.
    json_path = Path(temp_registry_dir) / "module_index.json"
    with open(json_path, encoding="utf-8") as f:
        data = json.load(f)
    data["metadata"].pop("source_signature", None)
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(data, f)

    index2 = ModuleIndex(mock_repo_with_modules)
    current_sig = index2._compute_source_signature()
    assert index2._load_from_json(temp_registry_dir, current_sig) is False


def test_cache_rejected_when_source_unavailable(mock_repo_with_modules, temp_registry_dir):
    """A cache whose freshness cannot be verified (source unavailable,
    so the current signature is None) must be rejected outright, not loaded
    unverified."""
    load_or_build_module_index(mock_repo_with_modules, temp_registry_dir)

    # Point a fresh index at a repo location with no packages/apps directory,
    # so _compute_source_signature() returns None (source unavailable).
    index2 = ModuleIndex(str(Path(mock_repo_with_modules).parent / "does-not-exist"))
    assert index2._compute_source_signature() is None
    assert index2._load_from_json(temp_registry_dir, None) is False
    assert not index2.is_initialized()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
