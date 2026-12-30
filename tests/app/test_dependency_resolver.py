# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Tests for Module Dependency Resolver

Tests the dependency resolver's ability to:
- Parse module dependencies
- Build dependency graphs
- Include transitive dependencies
- Sort modules for deployment order
- Detect circular dependencies
"""

import time
from unittest.mock import Mock

import pytest

from app.engines.dependency_resolver import DependencyResolver
from ingestion.module_index import ModuleMetadata


class TestDependencyResolver:
    """Test suite for DependencyResolver"""

    @pytest.fixture
    def mock_module_index(self):
        """Create a mock module index with test modules"""
        index = Mock()

        # Create test modules with dependencies
        modules = {
            "@aws-mdaa/module-a": ModuleMetadata(
                package_name="@aws-mdaa/module-a",
                path="/path/to/module-a",
                dependencies=["@aws-mdaa/module-b", "@aws-mdaa/module-c"],
            ),
            "@aws-mdaa/module-b": ModuleMetadata(
                package_name="@aws-mdaa/module-b",
                path="/path/to/module-b",
                dependencies=["@aws-mdaa/module-d"],
            ),
            "@aws-mdaa/module-c": ModuleMetadata(
                package_name="@aws-mdaa/module-c", path="/path/to/module-c", dependencies=[]
            ),
            "@aws-mdaa/module-d": ModuleMetadata(
                package_name="@aws-mdaa/module-d", path="/path/to/module-d", dependencies=[]
            ),
        }

        def get_module(name):
            return modules.get(name)

        def get_module_dependencies(name):
            module = modules.get(name)
            return module.dependencies if module else []

        index.get_module.side_effect = get_module
        index.get_module_dependencies.side_effect = get_module_dependencies

        return index

    @pytest.fixture
    def resolver(self, mock_module_index):
        """Create a dependency resolver"""
        return DependencyResolver(mock_module_index)

    def test_resolve_dependencies_with_transitive(self, resolver):
        """Test resolving dependencies including transitive ones"""
        result = resolver.resolve_dependencies(["@aws-mdaa/module-a"], include_transitive=True)

        # Should include module-a and all its dependencies
        assert "@aws-mdaa/module-a" in result.ordered_modules
        assert "@aws-mdaa/module-b" in result.ordered_modules
        assert "@aws-mdaa/module-c" in result.ordered_modules
        assert "@aws-mdaa/module-d" in result.ordered_modules
        assert len(result.ordered_modules) == 4

    def test_resolve_dependencies_without_transitive(self, resolver):
        """Test resolving only direct dependencies"""
        result = resolver.resolve_dependencies(["@aws-mdaa/module-a"], include_transitive=False)

        # Should include module-a and its direct dependencies only
        assert "@aws-mdaa/module-a" in result.ordered_modules
        assert "@aws-mdaa/module-b" in result.ordered_modules
        assert "@aws-mdaa/module-c" in result.ordered_modules

    def test_topological_sort_order(self, resolver):
        """Test that modules are sorted in correct deployment order"""
        result = resolver.resolve_dependencies(["@aws-mdaa/module-a"], include_transitive=True)

        # Dependencies should come before modules that depend on them
        a_index = result.ordered_modules.index("@aws-mdaa/module-a")
        b_index = result.ordered_modules.index("@aws-mdaa/module-b")
        c_index = result.ordered_modules.index("@aws-mdaa/module-c")
        d_index = result.ordered_modules.index("@aws-mdaa/module-d")

        # module-d should come before module-b (b depends on d)
        assert d_index < b_index

        # module-b and module-c should come before module-a (a depends on both)
        assert b_index < a_index
        assert c_index < a_index

    def test_circular_dependency_detection(self, mock_module_index):
        """Test detection of circular dependencies"""
        # Create modules with circular dependency
        circular_modules = {
            "@aws-mdaa/module-x": ModuleMetadata(
                package_name="@aws-mdaa/module-x",
                path="/path/to/module-x",
                dependencies=["@aws-mdaa/module-y"],
            ),
            "@aws-mdaa/module-y": ModuleMetadata(
                package_name="@aws-mdaa/module-y",
                path="/path/to/module-y",
                dependencies=["@aws-mdaa/module-z"],
            ),
            "@aws-mdaa/module-z": ModuleMetadata(
                package_name="@aws-mdaa/module-z",
                path="/path/to/module-z",
                dependencies=["@aws-mdaa/module-x"],  # Circular!
            ),
        }

        def get_module(name):
            return circular_modules.get(name)

        def get_module_dependencies(name):
            module = circular_modules.get(name)
            return module.dependencies if module else []

        mock_module_index.get_module.side_effect = get_module
        mock_module_index.get_module_dependencies.side_effect = get_module_dependencies

        resolver = DependencyResolver(mock_module_index)
        result = resolver.resolve_dependencies(["@aws-mdaa/module-x"], include_transitive=True)

        # Should detect circular dependency
        assert len(result.circular_dependencies) > 0
        assert not result.success

    def test_missing_dependency_handling(self, mock_module_index):
        """Test handling of missing dependencies"""
        # Add a module with a missing dependency
        module_with_missing = ModuleMetadata(
            package_name="@aws-mdaa/module-missing",
            path="/path/to/module-missing",
            dependencies=["@aws-mdaa/nonexistent-module"],
        )

        def get_module(name):
            if name == "@aws-mdaa/module-missing":
                return module_with_missing
            elif name == "@aws-mdaa/nonexistent-module":
                return None
            return None

        def get_module_dependencies(name):
            if name == "@aws-mdaa/module-missing":
                return module_with_missing.dependencies
            return []

        mock_module_index.get_module.side_effect = get_module
        mock_module_index.get_module_dependencies.side_effect = get_module_dependencies

        resolver = DependencyResolver(mock_module_index)
        result = resolver.resolve_dependencies(
            ["@aws-mdaa/module-missing"], include_transitive=True
        )

        # Should report missing dependency
        assert "@aws-mdaa/nonexistent-module" in result.missing_dependencies
        assert not result.success

    def test_get_deployment_order(self, resolver):
        """Test convenience method for getting deployment order"""
        ordered = resolver.get_deployment_order(["@aws-mdaa/module-a"])

        assert len(ordered) == 4
        assert "@aws-mdaa/module-a" in ordered

    def test_check_circular_dependencies(self, resolver):
        """Test convenience method for checking circular dependencies"""
        cycles = resolver.check_circular_dependencies(["@aws-mdaa/module-a"])

        # No circular dependencies in test data
        assert len(cycles) == 0

    def test_get_all_dependencies(self, resolver):
        """Test getting all dependencies for a single module"""
        deps = resolver.get_all_dependencies("@aws-mdaa/module-a")

        # Should include all transitive dependencies but not the module itself
        assert "@aws-mdaa/module-a" not in deps
        assert "@aws-mdaa/module-b" in deps
        assert "@aws-mdaa/module-c" in deps
        assert "@aws-mdaa/module-d" in deps

    def test_multiple_root_modules(self, resolver):
        """Test resolving dependencies for multiple root modules"""
        result = resolver.resolve_dependencies(
            ["@aws-mdaa/module-a", "@aws-mdaa/module-b"], include_transitive=True
        )

        # Should include both roots and all their dependencies
        assert "@aws-mdaa/module-a" in result.ordered_modules
        assert "@aws-mdaa/module-b" in result.ordered_modules
        assert "@aws-mdaa/module-c" in result.ordered_modules
        assert "@aws-mdaa/module-d" in result.ordered_modules


def test_transitive_dependencies_memoized_on_wide_lattice():
    """A layered two-wide lattice graph must resolve in roughly linear
    time, not blow up from re-walking every path to a shared descendant.

    Builds a 40-layer lattice where each layer has 2 nodes and every node in
    layer N depends on both nodes in layer N+1 -- without memoization the
    number of recursive calls is exponential in the layer count (2^40), with
    memoization it's linear (each of the ~80 nodes computed once).
    """
    resolver = DependencyResolver(module_index=Mock())

    layers = 40
    dependency_graph: dict[str, list[str]] = {}
    for layer in range(layers):
        for side in ("x", "y"):
            node = f"n{layer}-{side}"
            if layer == layers - 1:
                dependency_graph[node] = []
            else:
                dependency_graph[node] = [f"n{layer + 1}-x", f"n{layer + 1}-y"]

    start = time.time()
    transitive = resolver._calculate_transitive_dependencies(dependency_graph)
    elapsed = time.time() - start

    assert elapsed < 1.0, f"transitive resolution took {elapsed:.3f}s, expected well under 1s"
    # The top-of-lattice node depends on every node in every layer below it
    # (both siblings in each of the remaining 39 layers), but not its own
    # same-layer sibling "n0-y".
    assert len(transitive["n0-x"]) == (layers - 1) * 2
