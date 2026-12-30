# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Module Index Builder for Secure AI Foundations Repository

This module builds a deterministic index of Secure AI Foundations modules from the GitHub repository.
It scans packages/apps directory only (not L2/L3 constructs) and extracts metadata
including module name, description, dependencies, and schema paths.

The module index acts as the single source of truth for module selection.

JSON Persistence:
- Saves module index to registry_data/module_index.json after building
- Loads from JSON on subsequent startups for fast initialization (~10ms vs ~2-5s)
"""

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from loguru import logger


@dataclass
class ModuleMetadata:
    """Metadata for a Secure AI Foundations module"""

    package_name: str
    path: str
    description: str = ""
    dependencies: list[str] = field(default_factory=list)
    schema_path: str | None = None
    readme_path: str | None = None
    package_json_path: str | None = None

    def to_dict(self) -> dict:
        """Convert to dictionary"""
        return asdict(self)


class ModuleIndex:
    """
    Module Index Builder for Secure AI Foundations Repository

    Builds and maintains an in-memory index of all Secure AI Foundations modules from the repository.
    Provides query methods for module retrieval and acts as single source of truth.
    """

    def __init__(self, repo_location: str):
        """
        Initialize the module index

        Args:
            repo_location: Path to the Secure AI Foundations repository (from _REPO_LOCATION global)
        """
        self.repo_location = repo_location
        self.modules: dict[str, ModuleMetadata] = {}
        self._initialized = False

    def build_index(self) -> None:
        """
        Build the module index by scanning the repository

        This method:
        1. Scans packages/apps directory only (not L2/L3 constructs)
        2. Parses package.json workspaces to identify modules
        3. Extracts metadata from each module
        4. Stores in memory for fast lookup
        5. Saves to registry_data/module_index.json for fast subsequent startups
        """
        if not self.repo_location:
            logger.error("Repository location not set. Cannot build module index.")
            return

        repo_path = Path(self.repo_location)
        if not repo_path.exists():
            logger.error(f"Repository path does not exist: {self.repo_location}")
            return

        # Check for packages/apps directory
        apps_dir = repo_path / "packages" / "apps"
        if not apps_dir.exists():
            logger.error(f"packages/apps directory not found: {apps_dir}")
            return

        logger.info(f"Building module index from: {apps_dir}")

        # Scan packages/apps directory
        self._scan_apps_directory(apps_dir)

        self._initialized = True
        logger.info(f"Module index built successfully. Found {len(self.modules)} modules.")

    def _scan_apps_directory(self, apps_dir: Path) -> None:
        """
        Scan packages/apps directory for modules

        Args:
            apps_dir: Path to packages/apps directory
        """
        # Recursively find all package.json files in apps directory
        for package_json_path in apps_dir.rglob("package.json"):
            try:
                # Check if this is a Secure AI Foundations module
                if self._is_mdaa_module(package_json_path):
                    module_metadata = self._extract_module_metadata(package_json_path)
                    if module_metadata:
                        self.modules[module_metadata.package_name] = module_metadata
                        logger.debug(f"Indexed module: {module_metadata.package_name}")
            except Exception as e:
                logger.warning(f"Failed to process {package_json_path}: {e}")

    def _is_mdaa_module(self, package_json_path: Path) -> bool:
        """
        Check if a package.json represents a Secure AI Foundations module

        Args:
            package_json_path: Path to package.json file

        Returns:
            True if this is a Secure AI Foundations module
        """
        try:
            with open(package_json_path, encoding="utf-8") as f:
                package_data = json.load(f)

            # Check if package name starts with @aws-mdaa/
            package_name = package_data.get("name", "")
            return package_name.startswith("@aws-mdaa/")
        except Exception as e:
            logger.debug(
                f"Error checking if {package_json_path} is Secure AI Foundations module: {e}"
            )
            return False

    def _extract_module_metadata(self, package_json_path: Path) -> ModuleMetadata | None:
        """
        Extract metadata from a module directory

        Args:
            package_json_path: Path to the module's package.json

        Returns:
            ModuleMetadata object or None if extraction fails
        """
        module_dir = package_json_path.parent

        try:
            # Read package.json
            with open(package_json_path, encoding="utf-8") as f:
                package_data = json.load(f)

            package_name = package_data.get("name", "")
            if not package_name:
                logger.warning(f"No package name found in {package_json_path}")
                return None

            # Extract dependencies
            dependencies = self._extract_dependencies(package_data)

            # Look for config-schema.json
            schema_path = self._find_config_schema(module_dir)

            # Look for README.md
            readme_path = self._find_readme(module_dir)

            # Extract description from README
            description = self._extract_description(readme_path) if readme_path else ""

            return ModuleMetadata(
                package_name=package_name,
                path=str(module_dir),
                description=description,
                dependencies=dependencies,
                schema_path=str(schema_path) if schema_path else None,
                readme_path=str(readme_path) if readme_path else None,
                package_json_path=str(package_json_path),
            )
        except Exception as e:
            logger.error(f"Error extracting metadata from {package_json_path}: {e}")
            return None

    def _extract_dependencies(self, package_data: dict) -> list[str]:
        """
        Extract Secure AI Foundations module dependencies from package.json

        Args:
            package_data: Parsed package.json data

        Returns:
            List of Secure AI Foundations module dependencies
        """
        dependencies = []

        # Check dependencies section
        deps = package_data.get("dependencies", {})
        for dep_name in deps.keys():
            if dep_name.startswith("@aws-mdaa/"):
                dependencies.append(dep_name)

        # Check devDependencies section
        dev_deps = package_data.get("devDependencies", {})
        for dep_name in dev_deps.keys():
            if dep_name.startswith("@aws-mdaa/"):
                dependencies.append(dep_name)

        return list(set(dependencies))  # Remove duplicates

    def _find_config_schema(self, module_dir: Path) -> Path | None:
        """
        Find config-schema.json file in module directory

        Args:
            module_dir: Path to module directory

        Returns:
            Path to config-schema.json or None
        """
        # Common locations for config-schema.json
        possible_paths = [
            module_dir / "lib" / "config-schema.json",
            module_dir / "config-schema.json",
            module_dir / "src" / "config-schema.json",
        ]

        for path in possible_paths:
            if path.exists():
                return path

        return None

    def _find_readme(self, module_dir: Path) -> Path | None:
        """
        Find README.md file in module directory

        Args:
            module_dir: Path to module directory

        Returns:
            Path to README.md or None
        """
        for readme_name in ["README.md", "readme.md", "Readme.md"]:
            readme_path = module_dir / readme_name
            if readme_path.exists():
                return readme_path

        return None

    def _extract_description(self, readme_path: Path) -> str:
        """
        Extract description from README.md

        Args:
            readme_path: Path to README.md file

        Returns:
            Module description
        """
        try:
            with open(readme_path, encoding="utf-8") as f:
                content = f.read()

            # Extract first paragraph after the title
            lines = content.split("\n")
            description_lines = []
            found_title = False

            for line in lines:
                line = line.strip()

                # Skip until we find the title
                if not found_title:
                    if line.startswith("# "):
                        found_title = True
                    continue

                # Skip empty lines after title
                if not line:
                    if description_lines:
                        break  # End of first paragraph
                    continue

                # Skip other headers
                if line.startswith("#"):
                    break

                # Add to description
                description_lines.append(line)

                # Stop after first paragraph (or reasonable length)
                if len(" ".join(description_lines)) > 200:
                    break

            return " ".join(description_lines)
        except Exception as e:
            logger.debug(f"Error extracting description from {readme_path}: {e}")
            return ""

    def get_module(self, module_name: str) -> ModuleMetadata | None:
        """
        Get metadata for a specific module

        Args:
            module_name: Name of the module (e.g., '@aws-mdaa/datalake')

        Returns:
            ModuleMetadata or None if not found
        """
        return self.modules.get(module_name)

    def get_all_modules(self) -> list[ModuleMetadata]:
        """
        Get all modules in the index

        Returns:
            List of all ModuleMetadata objects
        """
        return list(self.modules.values())

    def search_modules(self, query: str) -> list[ModuleMetadata]:
        """
        Search modules by query string

        Args:
            query: Search query

        Returns:
            List of matching ModuleMetadata objects
        """
        query_lower = query.lower()
        results = []

        for module in self.modules.values():
            # Search in package name, description
            searchable = f"{module.package_name} {module.description}".lower()
            if query_lower in searchable:
                results.append(module)

        return results

    def get_module_dependencies(self, module_name: str) -> list[str]:
        """
        Get dependencies for a specific module

        Args:
            module_name: Name of the module

        Returns:
            List of dependency module names
        """
        module = self.get_module(module_name)
        return module.dependencies if module else []

    def is_initialized(self) -> bool:
        """Check if the index has been built"""
        return self._initialized

    def get_module_count(self) -> int:
        """Get the number of modules in the index"""
        return len(self.modules)

    def to_dict(self) -> dict:
        """
        Export the entire index as a dictionary

        Returns:
            Dictionary with module names as keys and metadata as values
        """
        return {name: metadata.to_dict() for name, metadata in self.modules.items()}

    def _compute_source_signature(self) -> str | None:
        """
        Compute a content signature of the source files the index is built from.

        The module index is built by scanning ``packages/apps`` for module
        ``package.json`` files and, per module, reading the sibling
        ``config-schema.json`` and ``README.md`` (which drive dependencies,
        schema path and description respectively). The signature is a SHA-256
        over each of those source files' path (relative to the apps directory)
        and raw content. This detects source drift even when the module count is
        unchanged, so a stale cache is rebuilt automatically.

        Mirrors ``SchemaManager._compute_source_signature`` for consistency.

        Returns:
            Hex digest string, or None if the apps directory is unavailable
            (in which case freshness cannot be verified).
        """
        if not self.repo_location:
            return None

        apps_dir = Path(self.repo_location) / "packages" / "apps"
        if not apps_dir.exists():
            return None

        hasher = hashlib.sha256()
        for package_json_path in sorted(apps_dir.rglob("package.json"), key=lambda p: str(p)):
            module_dir = package_json_path.parent
            # Include the package.json plus the sibling files the builder reads.
            source_files = [package_json_path]
            schema_path = self._find_config_schema(module_dir)
            if schema_path is not None:
                source_files.append(schema_path)
            readme_path = self._find_readme(module_dir)
            if readme_path is not None:
                source_files.append(readme_path)

            for source_file in source_files:
                try:
                    relative = source_file.relative_to(apps_dir).as_posix()
                    hasher.update(relative.encode("utf-8"))
                    hasher.update(b"\0")
                    hasher.update(source_file.read_bytes())
                    hasher.update(b"\0")
                except OSError as e:
                    logger.warning(f"Could not read source file {source_file} for signature: {e}")

        return hasher.hexdigest()

    def _save_to_json(
        self, registry_dir: str = ".cache/registry_data", source_signature: str | None = None
    ) -> None:
        """
        Save module index to JSON file for fast subsequent startups

        Args:
            registry_dir: Directory to save registry files (default: .cache/registry_data)
            source_signature: Signature of the source files the index was built
                from, recorded in the metadata so a future load can detect drift.
                If None, it is computed from the current source.
        """
        try:
            # Create registry directory if it doesn't exist
            registry_path = Path(registry_dir)
            registry_path.mkdir(parents=True, exist_ok=True)

            # Prepare data with metadata
            data = {
                "metadata": {
                    "timestamp": datetime.now().isoformat(),
                    "repo_location": self.repo_location,
                    "module_count": len(self.modules),
                    # Content signature of the source files the index was built
                    # from: detects source drift the module count alone would
                    # miss (e.g. edited descriptions/dependencies).
                    "source_signature": (
                        source_signature
                        if source_signature is not None
                        else self._compute_source_signature()
                    ),
                },
                "modules": self.to_dict(),
            }

            # Save to JSON
            json_path = registry_path / "module_index.json"
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)

            logger.info(f"Module index saved to {json_path}")
        except Exception as e:
            logger.error(f"Failed to save module index to JSON: {e}")

    def _load_from_json(
        self, registry_dir: str = ".cache/registry_data", current_signature: str | None = None
    ) -> bool:
        """
        Load module index from JSON file

        The cache is only reused when its recorded source signature matches the
        current signature of the source files. This automatically invalidates a
        stale cache when the underlying repository has drifted. When
        ``current_signature`` is None the source files are unavailable, so
        freshness/tampering cannot be verified at all -- the cache is rejected
        (fail closed rather than trust an unverifiable cache).

        Args:
            registry_dir: Directory containing registry files (default: .cache/registry_data)
            current_signature: Signature of the current source files, or None if
                the source is unavailable (causes the cache to be rejected).

        Returns:
            True if loaded successfully, False otherwise
        """
        try:
            json_path = Path(registry_dir) / "module_index.json"

            if not json_path.exists():
                logger.debug(f"Module index JSON not found at {json_path}")
                return False

            with open(json_path, encoding="utf-8") as f:
                data = json.load(f)

            # Extract modules data
            modules_data = data.get("modules", {})
            metadata = data.get("metadata", {})

            # Verify the cache is fresh against the current source signature.
            if current_signature is not None:
                cached_signature = metadata.get("source_signature")
                if cached_signature is None:
                    logger.info(
                        "Module index cache has no source signature (pre-signature cache); "
                        "rebuilding to record one."
                    )
                    return False
                if cached_signature != current_signature:
                    logger.info(
                        "Module index cache is stale: source signature changed since it was "
                        "built. Rebuilding module index from repository."
                    )
                    return False
            else:
                # Source unavailable means we cannot verify this cache was
                # not tampered with or planted. Fail closed rather than loading it
                # unverified.
                logger.warning(
                    "Could not verify module index cache freshness (source files "
                    "unavailable). Rejecting the cache rather than loading it unverified."
                )
                return False

            # Reconstruct ModuleMetadata objects
            self.modules = {}
            for name, module_dict in modules_data.items():
                self.modules[name] = ModuleMetadata(**module_dict)

            self._initialized = True

            logger.info(
                f"Module index loaded from {json_path}. "
                f"Found {len(self.modules)} modules. "
                f"Built at: {metadata.get('timestamp', 'unknown')}"
            )
            return True

        except Exception as e:
            logger.error(f"Failed to load module index from JSON: {e}")
            return False


# Global module index instance (initialized at server startup)
_module_index: ModuleIndex | None = None


def load_or_build_module_index(
    repo_location: str, registry_dir: str = ".cache/registry_data"
) -> ModuleIndex:
    """
    Load module index from JSON cache or build from repository

    This function implements smart loading:
    - Loads from JSON in .cache/registry_data if exists (fast path ~10ms)
    - Builds from repository and saves to .cache/registry_data if not (slow path ~2-5s)

    Args:
        repo_location: Path to Secure AI Foundations repository
        registry_dir: Directory containing registry files (default: .cache/registry_data)

    Returns:
        Initialized ModuleIndex instance
    """
    global _module_index
    _module_index = ModuleIndex(repo_location)

    # Compute the current source signature so a stale cache is detected and
    # rebuilt automatically (mirrors SchemaManager / CapabilityMapper).
    current_signature = _module_index._compute_source_signature()

    # Try to load from JSON first (fast path), only when the signature matches.
    if _module_index._load_from_json(registry_dir, current_signature):
        logger.info("Module index loaded from JSON cache (fast startup)")
        return _module_index

    # Build from repository if JSON doesn't exist or is stale (slow path)
    logger.info("Building module index from repository (first startup or cache stale/missing)")
    _module_index.build_index()

    # Save to the specified registry directory along with the source signature
    _module_index._save_to_json(
        registry_dir,
        source_signature=current_signature or _module_index._compute_source_signature(),
    )

    return _module_index


def initialize_module_index(
    repo_location: str, registry_dir: str = ".cache/registry_data"
) -> ModuleIndex:
    """
    Initialize the global module index

    Args:
        repo_location: Path to Secure AI Foundations repository
        registry_dir: Directory to save registry files (default: .cache/registry_data)

    Returns:
        Initialized ModuleIndex instance
    """
    global _module_index
    _module_index = ModuleIndex(repo_location)
    _module_index.build_index()
    _module_index._save_to_json(registry_dir)
    return _module_index


def get_module_index() -> ModuleIndex | None:
    """
    Get the global module index instance

    Returns:
        ModuleIndex instance or None if not initialized
    """
    return _module_index
