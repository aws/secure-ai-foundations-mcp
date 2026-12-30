# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Module Dependency Resolver for Secure AI Foundations MCP

This module resolves module dependencies by:
1. Parsing module dependencies from package.json files
2. Building a directed graph of module dependencies
3. Including all transitive dependencies automatically
4. Sorting modules to ensure correct deployment order
5. Detecting circular dependencies and reporting errors

The resolver uses the ModuleIndex to access module metadata and dependencies.
"""

from collections import defaultdict, deque
from dataclasses import dataclass, field

from loguru import logger

from app.utils.module_constants import is_internal_module
from ingestion.module_index import ModuleIndex


@dataclass
class DependencyResolutionResult:
    """Result of dependency resolution"""

    ordered_modules: list[str]
    dependency_graph: dict[str, list[str]]
    transitive_dependencies: dict[str, set[str]]
    circular_dependencies: list[list[str]] = field(default_factory=list)
    missing_dependencies: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    success: bool = True


class DependencyResolver:
    """
    Module Dependency Resolver

    Resolves module dependencies and produces a topologically sorted list
    of modules for correct deployment order.
    """

    def __init__(self, module_index: ModuleIndex):
        """
        Initialize the dependency resolver

        Args:
            module_index: Initialized ModuleIndex instance
        """
        self.module_index = module_index

    def resolve_dependencies(
        self, module_names: list[str], include_transitive: bool = True
    ) -> DependencyResolutionResult:
        """
        Resolve dependencies for a list of modules

        Args:
            module_names: List of module names to resolve dependencies for
            include_transitive: If True, include all transitive dependencies

        Returns:
            DependencyResolutionResult with ordered modules and dependency info
        """
        logger.info(f"Resolving dependencies for {len(module_names)} modules...")
        logger.debug(f"Input modules: {module_names}")

        # Build dependency graph
        dependency_graph = {}
        all_modules = set(module_names)
        missing_dependencies = []

        # Collect all modules and their dependencies
        if include_transitive:
            all_modules, dependency_graph, missing_dependencies = self._collect_all_dependencies(
                module_names
            )
            logger.info(f"Collected {len(all_modules)} modules including transitive dependencies")
        else:
            # Only direct dependencies
            for module_name in module_names:
                deps = self.module_index.get_module_dependencies(module_name)
                dependency_graph[module_name] = deps
                all_modules.update(deps)
                logger.debug(f"Module {module_name} has {len(deps)} direct dependencies")

        # Log dependency graph
        logger.info("Dependency graph:")
        for module, deps in dependency_graph.items():
            if deps:
                logger.info(f"  {module} -> {deps}")

        # Calculate transitive dependencies for each module
        transitive_dependencies = self._calculate_transitive_dependencies(dependency_graph)

        # Log transitive dependencies
        for module, trans_deps in transitive_dependencies.items():
            if trans_deps:
                logger.debug(
                    f"Module {module} has {len(trans_deps)} transitive dependencies: "
                    f"{list(trans_deps)[:5]}"
                )

        # Detect circular dependencies
        circular_dependencies = self._detect_circular_dependencies(dependency_graph)

        if circular_dependencies:
            logger.warning(f"Detected {len(circular_dependencies)} circular dependency cycle(s):")
            for cycle in circular_dependencies:
                logger.warning(f"  Circular dependency: {' -> '.join(cycle)}")

        # Topological sort to get deployment order
        ordered_modules, sort_success = self._topological_sort(dependency_graph, list(all_modules))

        # Log deployment order
        logger.info(f"Deployment order ({len(ordered_modules)} modules):")
        for i, module in enumerate(ordered_modules, 1):
            logger.info(f"  {i}. {module}")

        # Generate warnings
        warnings = []
        if circular_dependencies:
            warnings.append(
                f"Found {len(circular_dependencies)} circular dependency cycle(s). "
                f"Deployment order may not be optimal."
            )
        if missing_dependencies:
            warnings.append(
                f"Found {len(missing_dependencies)} missing dependencies: "
                f"{', '.join(missing_dependencies[:5])}"
            )
            logger.warning(f"Missing dependencies: {missing_dependencies}")

        success = (
            sort_success and len(circular_dependencies) == 0 and len(missing_dependencies) == 0
        )

        logger.info(
            f"Dependency resolution complete. "
            f"Total modules: {len(ordered_modules)}, "
            f"Success: {success}, "
            f"Circular deps: {len(circular_dependencies)}, "
            f"Missing deps: {len(missing_dependencies)}"
        )

        return DependencyResolutionResult(
            ordered_modules=ordered_modules,
            dependency_graph=dependency_graph,
            transitive_dependencies=transitive_dependencies,
            circular_dependencies=circular_dependencies,
            missing_dependencies=missing_dependencies,
            warnings=warnings,
            success=success,
        )

    def _collect_all_dependencies(
        self, module_names: list[str]
    ) -> tuple[set[str], dict[str, list[str]], list[str]]:
        """
        Collect all modules including transitive dependencies

        Args:
            module_names: Initial list of module names

        Returns:
            Tuple of (all_modules, dependency_graph, missing_dependencies)
        """
        all_modules = set()
        dependency_graph = {}
        missing_dependencies = []
        visited = set()
        queue = deque(module_names)

        while queue:
            module_name = queue.popleft()

            if module_name in visited:
                continue

            visited.add(module_name)

            # Skip internal/non-deployable modules
            if is_internal_module(module_name):
                logger.debug(f"Skipping internal module: {module_name}")
                continue

            all_modules.add(module_name)

            # Get module metadata
            module = self.module_index.get_module(module_name)
            if not module:
                logger.debug(f"Module not found in index (likely internal): {module_name}")
                # Don't add to missing_dependencies if it's an internal module
                if not is_internal_module(module_name):
                    missing_dependencies.append(module_name)
                dependency_graph[module_name] = []
                continue

            # Get dependencies and filter them
            dependencies = [dep for dep in module.dependencies if not is_internal_module(dep)]
            dependency_graph[module_name] = dependencies

            # Add dependencies to queue for processing
            for dep in dependencies:
                if dep not in visited:
                    queue.append(dep)

        return all_modules, dependency_graph, missing_dependencies

    def _calculate_transitive_dependencies(
        self, dependency_graph: dict[str, list[str]]
    ) -> dict[str, set[str]]:
        """
        Calculate transitive dependencies for each module

        Args:
            dependency_graph: Dictionary mapping modules to their direct dependencies

        Returns:
            Dictionary mapping modules to all their transitive dependencies
        """
        transitive_deps = {}
        # Share one memo cache across every top-level module in this
        # call so each node's transitive closure is computed once, not once
        # per path that reaches it (a layered diamond/lattice graph otherwise
        # needs a call per path, which is exponential in graph width).
        memo: dict[str, set[str]] = {}

        for module_name in dependency_graph.keys():
            transitive_deps[module_name] = self._get_transitive_dependencies(
                module_name, dependency_graph, set(), memo
            )

        return transitive_deps

    def _get_transitive_dependencies(
        self,
        module_name: str,
        dependency_graph: dict[str, list[str]],
        visited: set[str],
        memo: dict[str, set[str]],
    ) -> set[str]:
        """
        Recursively get all transitive dependencies for a module, memoized.

        Args:
            module_name: Module to get dependencies for
            dependency_graph: Dependency graph
            visited: Modules already on the CURRENT recursion path (cycle guard)
            memo: Cache of fully-resolved transitive-dependency sets, shared
                across sibling/other top-level calls so each node's closure is
                computed exactly once.

        Returns:
            Set of all transitive dependencies
        """
        if module_name in memo:
            return memo[module_name]

        if module_name in visited:
            # Cycle on the current path: don't recurse further, and don't
            # memoize this truncated (path-dependent) result under the
            # cycle-closing node's own name.
            return set()

        visited = visited | {module_name}
        all_deps: set[str] = set()

        # Get direct dependencies
        direct_deps = dependency_graph.get(module_name, [])
        all_deps.update(direct_deps)

        # Recursively get transitive dependencies
        for dep in direct_deps:
            transitive = self._get_transitive_dependencies(dep, dependency_graph, visited, memo)
            all_deps.update(transitive)

        memo[module_name] = all_deps
        return all_deps

    def _detect_circular_dependencies(
        self, dependency_graph: dict[str, list[str]]
    ) -> list[list[str]]:
        """
        Detect circular dependencies in the dependency graph

        Args:
            dependency_graph: Dictionary mapping modules to their dependencies

        Returns:
            List of circular dependency cycles (each cycle is a list of module names)
        """
        cycles = []
        visited = set()
        rec_stack = set()

        def dfs(module: str, path: list[str]) -> None:
            """DFS to detect cycles"""
            visited.add(module)
            rec_stack.add(module)
            path.append(module)

            for dep in dependency_graph.get(module, []):
                if dep not in visited:
                    dfs(dep, path.copy())
                elif dep in rec_stack:
                    # Found a cycle
                    cycle_start = path.index(dep)
                    cycle = path[cycle_start:] + [dep]
                    cycles.append(cycle)

            rec_stack.remove(module)

        for module in dependency_graph.keys():
            if module not in visited:
                dfs(module, [])

        return cycles

    def _topological_sort(
        self, dependency_graph: dict[str, list[str]], all_modules: list[str]
    ) -> tuple[list[str], bool]:
        """
        Perform topological sort on the dependency graph

        This produces a deployment order where dependencies are deployed before
        modules that depend on them.

        Args:
            dependency_graph: Dictionary mapping modules to their dependencies
            all_modules: List of all modules to sort

        Returns:
            Tuple of (ordered_modules, success)
        """
        # Calculate in-degree for each module
        in_degree = defaultdict(int)

        # Initialize in-degree for all modules
        for module in all_modules:
            if module not in in_degree:
                in_degree[module] = 0

        # Calculate in-degrees
        for module, dependencies in dependency_graph.items():
            for _dep in dependencies:
                in_degree[module] += 1

        # Queue of modules with no dependencies
        queue = deque([module for module in all_modules if in_degree[module] == 0])
        ordered_modules = []

        while queue:
            # Get module with no remaining dependencies
            module = queue.popleft()
            ordered_modules.append(module)

            # Find modules that depend on this module
            for other_module, dependencies in dependency_graph.items():
                if module in dependencies:
                    in_degree[other_module] -= 1
                    if in_degree[other_module] == 0:
                        queue.append(other_module)

        # Check if all modules were sorted
        success = len(ordered_modules) == len(all_modules)

        if not success:
            # Some modules couldn't be sorted (likely due to circular dependencies)
            unsorted = set(all_modules) - set(ordered_modules)
            logger.warning(
                f"Topological sort incomplete. {len(unsorted)} modules not sorted: "
                f"{', '.join(list(unsorted)[:5])}"
            )
            # Add unsorted modules to the end
            ordered_modules.extend(unsorted)

        return ordered_modules, success

    def get_deployment_order(self, module_names: list[str]) -> list[str]:
        """
        Get the deployment order for a list of modules

        This is a convenience method that returns just the ordered module list.

        Args:
            module_names: List of module names

        Returns:
            List of modules in deployment order
        """
        result = self.resolve_dependencies(module_names, include_transitive=True)
        return result.ordered_modules

    def check_circular_dependencies(self, module_names: list[str]) -> list[list[str]]:
        """
        Check for circular dependencies in a list of modules

        Args:
            module_names: List of module names

        Returns:
            List of circular dependency cycles (empty if none found)
        """
        result = self.resolve_dependencies(module_names, include_transitive=True)
        return result.circular_dependencies

    def get_all_dependencies(self, module_name: str) -> set[str]:
        """
        Get all dependencies (direct and transitive) for a single module

        Args:
            module_name: Name of the module

        Returns:
            Set of all dependency module names
        """
        result = self.resolve_dependencies([module_name], include_transitive=True)

        # Return all modules except the input module itself
        all_deps = set(result.ordered_modules)
        all_deps.discard(module_name)

        return all_deps
