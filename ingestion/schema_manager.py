# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Schema Manager for Secure AI Foundations MCP

This module manages configuration schemas for Secure AI Foundations modules. It parses schema files
once at startup, normalizes them into structured format, and stores them in memory
for fast, deterministic access during configuration generation.

Key Principles:
- Parse schema files ONCE at startup
- Normalize into structured JSON format
- Store in memory for instant access
- Never re-parse during normal operation
- Never give raw schema files to LLM
"""

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from loguru import logger


class SchemaRegistryError(Exception):
    """
    Raised when the schema registry cannot be built into a usable state.

    This is a distinct, loud error condition (as opposed to a soft warning),
    used primarily when the aggregated ``schemas/@aws-mdaa/`` directory is
    missing or yields zero schemas. Downstream validation/completeness logic
    depends on schemas being present, so an empty registry must never pass
    silently.
    """


@dataclass
class SchemaMetadata:
    """Normalized metadata for a module's configuration schema"""

    module_name: str
    required_fields: list[str] = field(default_factory=list)
    optional_fields: list[str] = field(default_factory=list)
    defaults: dict[str, Any] = field(default_factory=dict)
    field_types: dict[str, str] = field(default_factory=dict)
    field_descriptions: dict[str, str] = field(default_factory=dict)
    placeholders: set[str] = field(default_factory=set)
    schema_path: str | None = None

    def to_dict(self) -> dict:
        """Convert to dictionary"""
        data = asdict(self)
        # Convert set to list for JSON serialization
        data["placeholders"] = list(data["placeholders"])
        return data


class SchemaManager:
    """
    Schema Manager for Secure AI Foundations MCP

    Manages configuration schemas by parsing them once at startup and storing
    in memory for fast, deterministic access. Provides normalized schema data
    to configuration generation components.
    """

    def __init__(self, repo_location: str, cache_dir: str = ".cache/registry_data"):
        """
        Initialize the schema manager

        Args:
            repo_location: Path to the Secure AI Foundations repository (from _REPO_LOCATION global)
            cache_dir: Directory to store cached normalized schemas (default: .cache/registry_data)
        """
        self.repo_location = repo_location
        self.cache_dir = Path(cache_dir)
        self.cache_file = self.cache_dir / "normalized_schemas.json"
        # Sidecar file recording the source signature of the schema files that
        # produced the cache. Kept separate so the existing cache format is
        # untouched.
        self.signature_file = self.cache_dir / "normalized_schemas.sig.json"
        self.schemas: dict[str, SchemaMetadata] = {}
        self._initialized = False

    def build_schema_registry(self, force_refresh: bool = False) -> None:
        """
        Build the schema registry by scanning and parsing all schema files

        This method:
        1. Tries to load from cache file first (if exists and not force_refresh)
        2. If cache miss, scans schemas/@aws-mdaa/ directory in the repository
        3. Loads all module schema JSON files
        4. Parses and normalizes each schema into structured format
        5. Stores in memory for instant retrieval
        6. Saves normalized schemas to cache file for next startup

        This is called ONCE at server startup.

        Args:
            force_refresh: If True, ignore cache and re-parse from repository

        Raises:
            SchemaRegistryError: If the schemas directory is missing or the
                registry ends up empty after scanning.
        """
        # Compute the current source signature so we can detect schema drift
        # between the repository and any existing cache.
        current_signature = self._compute_source_signature()

        # Try to load from cache first (only when the signature still matches)
        if not force_refresh and self._load_from_cache(current_signature):
            logger.info(f"Schema registry loaded from cache. Found {len(self.schemas)} schemas.")
            self._initialized = True
            return

        if not self.repo_location:
            logger.error("Repository location not set. Cannot build schema registry.")
            return

        repo_path = Path(self.repo_location)
        if not repo_path.exists():
            logger.error(f"Repository path does not exist: {self.repo_location}")
            return

        # Resolve the schemas directory (primary or alternative location)
        schemas_dir = self._resolve_schemas_dir()
        if schemas_dir is None:
            msg = (
                f"Secure AI Foundations schema directory not found under {repo_path}/schemas/@aws-mdaa "
                f"(or {repo_path}/packages/schemas/@aws-mdaa). Cannot build schema registry. "
                "Verify the Secure AI Foundations repository is complete and MDAA_REPO_LOCATION points at it."
            )
            logger.error(msg)
            raise SchemaRegistryError(msg)

        logger.info(f"Building schema registry from: {schemas_dir}")

        # Scan schemas directory for JSON files
        self._scan_schemas_directory(schemas_dir)

        # Loudly fail on an empty registry: downstream validation/completeness
        # silently finding nothing is worse than a clear, actionable error.
        if not self.schemas:
            msg = (
                f"Schema registry is EMPTY after scanning {schemas_dir}. "
                "No Secure AI Foundations schemas were loaded, so config validation and completeness "
                "checks cannot work. Verify the Secure AI Foundations repository contains "
                "schemas/@aws-mdaa/*.json files."
            )
            logger.error(msg)
            raise SchemaRegistryError(msg)

        # Save to cache along with the source signature
        self._save_to_cache(current_signature or self._compute_source_signature())

        self._initialized = True
        logger.info(f"Schema registry built successfully. Found {len(self.schemas)} schemas.")

    def _resolve_schemas_dir(self) -> Path | None:
        """
        Resolve the aggregated schemas directory.

        Returns:
            Path to schemas/@aws-mdaa (primary or alternative location), or None
            if neither exists / repo location is unset.
        """
        if not self.repo_location:
            return None

        repo_path = Path(self.repo_location)
        primary = repo_path / "schemas" / "@aws-mdaa"
        if primary.exists():
            return primary

        alternative = repo_path / "packages" / "schemas" / "@aws-mdaa"
        if alternative.exists():
            return alternative

        return None

    def _compute_source_signature(self) -> str | None:
        """
        Compute a content signature of the source schema files.

        The signature is a SHA-256 over each schema file's path (relative to the
        schemas directory) and its raw content. This detects schema drift even
        when the number of files is unchanged, so a stale cache is rebuilt
        automatically.

        Returns:
            Hex digest string, or None if the schemas directory is unavailable
            (in which case freshness cannot be verified).
        """
        schemas_dir = self._resolve_schemas_dir()
        if schemas_dir is None:
            return None

        hasher = hashlib.sha256()
        for schema_file in sorted(schemas_dir.rglob("*.json"), key=lambda p: str(p)):
            try:
                relative = schema_file.relative_to(schemas_dir).as_posix()
                hasher.update(relative.encode("utf-8"))
                hasher.update(b"\0")
                hasher.update(schema_file.read_bytes())
                hasher.update(b"\0")
            except OSError as e:
                logger.warning(f"Could not read schema file {schema_file} for signature: {e}")

        return hasher.hexdigest()

    def _load_cached_signature(self) -> str | None:
        """Load the source signature recorded alongside the cache, if any."""
        if not self.signature_file.exists():
            return None

        try:
            with open(self.signature_file, encoding="utf-8") as f:
                data = json.load(f)
            return data.get("source_signature")
        except Exception as e:
            logger.warning(f"Failed to read schema cache signature: {e}")
            return None

    def _load_from_cache(self, current_signature: str | None = None) -> bool:
        """
        Load normalized schemas from cache file

        The cache is only reused when its recorded source signature matches the
        current signature of the schema files. This automatically invalidates a
        stale cache when the underlying schemas have drifted.

        Args:
            current_signature: Signature of the current source schema files, or
                None if it could not be computed (source unavailable).

        Returns:
            True if cache was loaded successfully, False otherwise
        """
        if not self.cache_file.exists():
            logger.debug(f"Cache file not found: {self.cache_file}")
            return False

        cached_signature = self._load_cached_signature()
        if current_signature is not None:
            if cached_signature is None:
                logger.info(
                    "Schema cache has no source signature (pre-signature cache); "
                    "rebuilding to record one."
                )
                return False
            if cached_signature != current_signature:
                logger.info(
                    "Schema cache is stale: source signature changed since it was built. "
                    "Rebuilding schema registry from repository."
                )
                return False
        else:
            # Source unavailable means we cannot verify the cache was not
            # tampered with or planted. Fail closed rather than trusting an
            # unverifiable cache.
            logger.warning(
                "Could not verify schema cache freshness (source schemas unavailable). "
                "Rejecting the cache rather than loading it unverified."
            )
            return False

        try:
            logger.info(f"Loading schemas from cache: {self.cache_file}")
            with open(self.cache_file, encoding="utf-8") as f:
                cached_data = json.load(f)

            # Deserialize cached data into SchemaMetadata objects
            for module_name, schema_dict in cached_data.items():
                # Convert placeholders list back to set
                if "placeholders" in schema_dict:
                    schema_dict["placeholders"] = set(schema_dict["placeholders"])

                self.schemas[module_name] = SchemaMetadata(**schema_dict)

            logger.info(f"Successfully loaded {len(self.schemas)} schemas from cache")
            return True
        except Exception as e:
            logger.warning(f"Failed to load cache file: {e}")
            logger.info("Will rebuild schema registry from repository")
            return False

    def _save_to_cache(self, source_signature: str | None = None) -> None:
        """
        Save normalized schemas to cache file

        Args:
            source_signature: Signature of the source schema files, written to a
                sidecar file so a future load can detect schema drift.
        """
        try:
            # Create cache directory if it doesn't exist
            self.cache_dir.mkdir(parents=True, exist_ok=True)

            # Export schemas to dictionary format
            cache_data = self.to_dict()

            # Write to cache file
            with open(self.cache_file, "w", encoding="utf-8") as f:
                json.dump(cache_data, f, indent=2)

            # Write the source signature sidecar
            with open(self.signature_file, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "source_signature": source_signature,
                        "schema_count": len(self.schemas),
                    },
                    f,
                    indent=2,
                )

            logger.info(f"Saved {len(self.schemas)} schemas to cache: {self.cache_file}")
        except Exception as e:
            logger.warning(f"Failed to save cache file: {e}")
            logger.info("Schema registry will be rebuilt on next startup")

    def _scan_schemas_directory(self, schemas_dir: Path) -> None:
        """
        Scan schemas directory for schema files

        Args:
            schemas_dir: Path to schemas/@aws-mdaa directory
        """
        # Find all JSON schema files
        for schema_file in schemas_dir.rglob("*.json"):
            try:
                schema_metadata = self._parse_and_normalize_schema(schema_file)
                if schema_metadata:
                    self.schemas[schema_metadata.module_name] = schema_metadata
                    logger.debug(f"Indexed schema: {schema_metadata.module_name}")
            except Exception as e:
                logger.warning(f"Failed to process schema file {schema_file}: {e}")

    def _parse_and_normalize_schema(self, schema_file: Path) -> SchemaMetadata | None:
        """
        Parse a schema file and normalize it into structured format

        Args:
            schema_file: Path to the schema JSON file

        Returns:
            SchemaMetadata object or None if parsing fails
        """
        try:
            with open(schema_file, encoding="utf-8") as f:
                schema_data = json.load(f)

            # Extract module name from schema or file path
            module_name = self._extract_module_name(schema_data, schema_file)
            if not module_name:
                logger.warning(f"Could not determine module name for {schema_file}")
                return None

            # Parse schema properties
            required_fields = self._extract_required_fields(schema_data)
            optional_fields = self._extract_optional_fields(schema_data, required_fields)
            defaults = self._extract_defaults(schema_data)
            field_types = self._extract_field_types(schema_data)
            field_descriptions = self._extract_field_descriptions(schema_data)
            placeholders = self._extract_placeholders(schema_data)

            return SchemaMetadata(
                module_name=module_name,
                required_fields=required_fields,
                optional_fields=optional_fields,
                defaults=defaults,
                field_types=field_types,
                field_descriptions=field_descriptions,
                placeholders=placeholders,
                schema_path=str(schema_file),
            )
        except Exception as e:
            logger.error(f"Error parsing schema file {schema_file}: {e}")
            return None

    def _extract_module_name(self, schema_data: dict, schema_file: Path) -> str | None:
        """
        Extract module name from schema data or file path

        Args:
            schema_data: Parsed schema JSON
            schema_file: Path to schema file

        Returns:
            Module name (e.g., '@aws-mdaa/athena-workgroup')
        """
        # Try to get from schema data
        if "module" in schema_data:
            return schema_data["module"]

        if "name" in schema_data:
            name = schema_data["name"]
            # Ensure it has the @aws-mdaa/ prefix
            if not name.startswith("@aws-mdaa/"):
                name = f"@aws-mdaa/{name}"
            return name

        # Try to infer from file path
        # Expected pattern: schemas/@aws-mdaa/<module-name>.json
        parts = schema_file.parts
        try:
            mdaa_index = parts.index("@aws-mdaa")
            if mdaa_index + 1 < len(parts):
                # Get the filename and remove .json extension
                filename = parts[mdaa_index + 1]
                module_name = filename.replace(".json", "")
                return f"@aws-mdaa/{module_name}"
        except (ValueError, IndexError):
            pass

        return None

    def _extract_required_fields(self, schema_data: dict) -> list[str]:
        """
        Extract required fields from schema

        Args:
            schema_data: Parsed schema JSON

        Returns:
            List of required field names
        """
        required = []

        # Check for 'required' array at root level
        if "required" in schema_data and isinstance(schema_data["required"], list):
            required.extend(schema_data["required"])

        # Check properties for required flag
        properties = schema_data.get("properties", {})
        for field_name, field_spec in properties.items():
            if isinstance(field_spec, dict):
                if field_spec.get("required", False):
                    if field_name not in required:
                        required.append(field_name)

        return required

    def _extract_optional_fields(self, schema_data: dict, required_fields: list[str]) -> list[str]:
        """
        Extract optional fields from schema

        Args:
            schema_data: Parsed schema JSON
            required_fields: List of required fields

        Returns:
            List of optional field names
        """
        optional = []

        properties = schema_data.get("properties", {})
        for field_name in properties.keys():
            if field_name not in required_fields:
                optional.append(field_name)

        return optional

    def _extract_defaults(self, schema_data: dict) -> dict[str, Any]:
        """
        Extract default values from schema

        Args:
            schema_data: Parsed schema JSON

        Returns:
            Dictionary of field names to default values
        """
        defaults = {}

        properties = schema_data.get("properties", {})
        for field_name, field_spec in properties.items():
            if isinstance(field_spec, dict) and "default" in field_spec:
                defaults[field_name] = field_spec["default"]

        return defaults

    def _extract_field_types(self, schema_data: dict) -> dict[str, str]:
        """
        Extract field types from schema

        Args:
            schema_data: Parsed schema JSON

        Returns:
            Dictionary of field names to type strings
        """
        field_types = {}

        properties = schema_data.get("properties", {})
        for field_name, field_spec in properties.items():
            if isinstance(field_spec, dict) and "type" in field_spec:
                field_types[field_name] = field_spec["type"]

        return field_types

    def _extract_field_descriptions(self, schema_data: dict) -> dict[str, str]:
        """
        Extract field descriptions from schema

        Args:
            schema_data: Parsed schema JSON

        Returns:
            Dictionary of field names to descriptions
        """
        descriptions = {}

        properties = schema_data.get("properties", {})
        for field_name, field_spec in properties.items():
            if isinstance(field_spec, dict) and "description" in field_spec:
                descriptions[field_name] = field_spec["description"]

        return descriptions

    def _extract_placeholders(self, schema_data: dict) -> set[str]:
        """
        Extract placeholders from schema (e.g., ${VARIABLE_NAME})

        Args:
            schema_data: Parsed schema JSON

        Returns:
            Set of placeholder variable names
        """
        placeholders = set()

        # Recursively search for placeholder patterns
        self._find_placeholders_recursive(schema_data, placeholders)

        return placeholders

    def _find_placeholders_recursive(self, obj: Any, placeholders: set[str]) -> None:
        """
        Recursively find placeholder patterns in nested data structures

        Args:
            obj: Object to search (dict, list, str, etc.)
            placeholders: Set to accumulate found placeholders
        """
        if isinstance(obj, dict):
            for value in obj.values():
                self._find_placeholders_recursive(value, placeholders)
        elif isinstance(obj, list):
            for item in obj:
                self._find_placeholders_recursive(item, placeholders)
        elif isinstance(obj, str):
            # Look for ${VARIABLE_NAME} pattern
            import re

            matches = re.findall(r"\$\{([A-Z_][A-Z0-9_]*)\}", obj)
            placeholders.update(matches)

    def get_schema(self, module_name: str) -> SchemaMetadata | None:
        """
        Get normalized schema metadata for a specific module

        Args:
            module_name: Name of the module (e.g., '@aws-mdaa/athena-workgroup')

        Returns:
            SchemaMetadata or None if not found
        """
        return self.schemas.get(module_name)

    def get_all_schemas(self) -> list[SchemaMetadata]:
        """
        Get all schemas in the registry

        Returns:
            List of all SchemaMetadata objects
        """
        return list(self.schemas.values())

    def get_required_fields(self, module_name: str) -> list[str]:
        """
        Get required fields for a specific module

        Args:
            module_name: Name of the module

        Returns:
            List of required field names, empty list if module not found
        """
        schema = self.get_schema(module_name)
        return schema.required_fields if schema else []

    def get_optional_fields(self, module_name: str) -> list[str]:
        """
        Get optional fields for a specific module

        Args:
            module_name: Name of the module

        Returns:
            List of optional field names, empty list if module not found
        """
        schema = self.get_schema(module_name)
        return schema.optional_fields if schema else []

    def get_defaults(self, module_name: str) -> dict[str, Any]:
        """
        Get default values for a specific module

        Args:
            module_name: Name of the module

        Returns:
            Dictionary of default values, empty dict if module not found
        """
        schema = self.get_schema(module_name)
        return schema.defaults if schema else {}

    def get_field_type(self, module_name: str, field_name: str) -> str | None:
        """
        Get the type of a specific field

        Args:
            module_name: Name of the module
            field_name: Name of the field

        Returns:
            Field type string or None if not found
        """
        schema = self.get_schema(module_name)
        if schema:
            return schema.field_types.get(field_name)
        return None

    def get_field_description(self, module_name: str, field_name: str) -> str | None:
        """
        Get the description of a specific field

        Args:
            module_name: Name of the module
            field_name: Name of the field

        Returns:
            Field description or None if not found
        """
        schema = self.get_schema(module_name)
        if schema:
            return schema.field_descriptions.get(field_name)
        return None

    def get_placeholders(self, module_name: str) -> set[str]:
        """
        Get placeholders for a specific module

        Args:
            module_name: Name of the module

        Returns:
            Set of placeholder variable names, empty set if module not found
        """
        schema = self.get_schema(module_name)
        return schema.placeholders if schema else set()

    def is_initialized(self) -> bool:
        """Check if the schema registry has been built"""
        return self._initialized

    def get_schema_count(self) -> int:
        """Get the number of schemas in the registry"""
        return len(self.schemas)

    def clear_cache(self) -> bool:
        """
        Clear the schema cache file

        Returns:
            True if cache was cleared successfully, False otherwise
        """
        try:
            if self.cache_file.exists():
                self.cache_file.unlink()
                # Remove the signature sidecar too so a rebuild records a fresh one
                if self.signature_file.exists():
                    self.signature_file.unlink()
                logger.info(f"Cache file cleared: {self.cache_file}")
                return True
            else:
                logger.info("No cache file to clear")
                return False
        except Exception as e:
            logger.error(f"Failed to clear cache file: {e}")
            return False

    def refresh_schemas(self) -> None:
        """
        Force refresh schemas from repository (ignoring cache)

        This clears the cache and rebuilds the schema registry from the repository.
        Use this when Secure AI Foundations schemas have been updated.
        """
        logger.info("Forcing schema refresh from repository...")
        self.clear_cache()
        self.schemas.clear()
        self._initialized = False
        self.build_schema_registry(force_refresh=True)

    def to_dict(self) -> dict:
        """
        Export the entire schema registry as a dictionary

        Returns:
            Dictionary with module names as keys and schema metadata as values
        """
        return {name: metadata.to_dict() for name, metadata in self.schemas.items()}

    def search_by_module_name(self, query: str, fuzzy: bool = True) -> list[SchemaMetadata]:
        """
        Search for schemas by module name with optional fuzzy matching

        Args:
            query: Module name or partial name to search for
            fuzzy: If True, perform fuzzy matching; if False, exact match only

        Returns:
            List of matching SchemaMetadata objects, sorted by relevance
        """
        if not query:
            return []

        query_lower = query.lower()
        results = []

        if fuzzy:
            # Fuzzy matching: find modules containing the query string
            for module_name, schema in self.schemas.items():
                module_lower = module_name.lower()

                # Exact match gets highest priority
                if module_lower == query_lower:
                    results.append((schema, 100))
                # Starts with query gets high priority
                elif module_lower.startswith(query_lower):
                    results.append((schema, 90))
                # Contains query gets medium priority
                elif query_lower in module_lower:
                    results.append((schema, 70))
                # Check if query matches part after @aws-mdaa/
                elif module_lower.startswith("@aws-mdaa/"):
                    module_suffix = module_lower[10:]  # Remove '@aws-mdaa/' prefix
                    if module_suffix == query_lower:
                        results.append((schema, 95))
                    elif module_suffix.startswith(query_lower):
                        results.append((schema, 85))
                    elif query_lower in module_suffix:
                        results.append((schema, 65))

            # Sort by relevance score (descending)
            results.sort(key=lambda x: x[1], reverse=True)
            return [schema for schema, _ in results]
        else:
            # Exact match only
            schema = self.schemas.get(query)
            return [schema] if schema else []

    def search_by_property(self, property_name: str) -> list[SchemaMetadata]:
        """
        Find modules that have a specific property/field

        Args:
            property_name: Name of the property to search for

        Returns:
            List of SchemaMetadata objects that contain the specified property
        """
        if not property_name:
            return []

        results = []
        property_lower = property_name.lower()

        for schema in self.schemas.values():
            # Check in required fields
            if any(field.lower() == property_lower for field in schema.required_fields):
                results.append(schema)
                continue

            # Check in optional fields
            if any(field.lower() == property_lower for field in schema.optional_fields):
                results.append(schema)
                continue

            # Check in field types keys
            if any(field.lower() == property_lower for field in schema.field_types.keys()):
                results.append(schema)
                continue

        return results

    def search_by_properties(self, property_names: list[str]) -> list[SchemaMetadata]:
        """
        Find modules that have all specified properties/fields

        Args:
            property_names: List of property names to search for

        Returns:
            List of SchemaMetadata objects that contain ALL specified properties
        """
        if not property_names:
            return []

        results = []
        properties_lower = [p.lower() for p in property_names]

        for schema in self.schemas.values():
            # Get all fields for this schema
            all_fields = set(
                [f.lower() for f in schema.required_fields]
                + [f.lower() for f in schema.optional_fields]
                + [f.lower() for f in schema.field_types.keys()]
            )

            # Check if all required properties are present
            if all(prop in all_fields for prop in properties_lower):
                results.append(schema)

        return results

    def search_by_capability(self, capability: str) -> list[SchemaMetadata]:
        """
        Find schemas for a specific capability using deterministic keyword matching

        This method searches for modules that match a capability by checking:
        - Module name contains the capability keyword
        - Field names or descriptions contain the capability keyword

        Args:
            capability: Capability keyword to search for (e.g., 'athena', 'bedrock', 's3')

        Returns:
            List of SchemaMetadata objects related to the capability, sorted by relevance
        """
        if not capability:
            return []

        capability_lower = capability.lower()
        results = []

        for schema in self.schemas.values():
            score = 0

            # Check module name (highest priority)
            module_lower = schema.module_name.lower()
            if capability_lower in module_lower:
                # Exact match in module name suffix (after @aws-mdaa/)
                if module_lower.startswith("@aws-mdaa/"):
                    module_suffix = module_lower[10:]
                    if capability_lower == module_suffix or module_suffix.startswith(
                        capability_lower + "-"
                    ):
                        score += 100
                    elif capability_lower in module_suffix:
                        score += 80
                else:
                    score += 70

            # Check field names (medium priority)
            all_fields = schema.required_fields + schema.optional_fields
            for field_name in all_fields:
                if capability_lower in field_name.lower():
                    score += 10

            # Check field descriptions (lower priority)
            for description in schema.field_descriptions.values():
                if capability_lower in description.lower():
                    score += 5

            if score > 0:
                results.append((schema, score))

        # Sort by relevance score (descending)
        results.sort(key=lambda x: x[1], reverse=True)
        return [schema for schema, _ in results]

    def search_by_field_type(self, field_type: str) -> list[SchemaMetadata]:
        """
        Find modules that have fields of a specific type

        Args:
            field_type: Type to search for (e.g., 'string', 'boolean', 'number', 'array', 'object')

        Returns:
            List of SchemaMetadata objects that have fields of the specified type
        """
        if not field_type:
            return []

        results = []
        type_lower = field_type.lower()

        for schema in self.schemas.values():
            # Check if any field has the specified type
            if any(ftype.lower() == type_lower for ftype in schema.field_types.values()):
                results.append(schema)

        return results

    def search_by_placeholder(self, placeholder: str) -> list[SchemaMetadata]:
        """
        Find modules that use a specific placeholder

        Args:
            placeholder: Placeholder variable name to search for (without ${} syntax)

        Returns:
            List of SchemaMetadata objects that contain the specified placeholder
        """
        if not placeholder:
            return []

        results = []
        placeholder_upper = placeholder.upper()

        for schema in self.schemas.values():
            if placeholder_upper in schema.placeholders:
                results.append(schema)

        return results

    def search_schemas(
        self,
        module_name: str | None = None,
        property_name: str | None = None,
        capability: str | None = None,
        field_type: str | None = None,
        placeholder: str | None = None,
        fuzzy: bool = True,
    ) -> list[SchemaMetadata]:
        """
        Unified search interface for finding schemas by multiple criteria

        This method combines multiple search criteria and returns schemas that match
        ALL specified criteria (AND logic).

        Args:
            module_name: Module name or partial name to search for
            property_name: Property/field name to search for
            capability: Capability keyword to search for
            field_type: Field type to search for
            placeholder: Placeholder variable name to search for
            fuzzy: If True, use fuzzy matching for module names

        Returns:
            List of SchemaMetadata objects matching all criteria
        """
        # Start with all schema module names
        result_names = set(self.schemas.keys())

        # Apply module name filter
        if module_name:
            module_results = self.search_by_module_name(module_name, fuzzy=fuzzy)
            module_names = {s.module_name for s in module_results}
            result_names &= module_names

        # Apply property filter
        if property_name:
            property_results = self.search_by_property(property_name)
            property_names = {s.module_name for s in property_results}
            result_names &= property_names

        # Apply capability filter
        if capability:
            capability_results = self.search_by_capability(capability)
            capability_names = {s.module_name for s in capability_results}
            result_names &= capability_names

        # Apply field type filter
        if field_type:
            type_results = self.search_by_field_type(field_type)
            type_names = {s.module_name for s in type_results}
            result_names &= type_names

        # Apply placeholder filter
        if placeholder:
            placeholder_results = self.search_by_placeholder(placeholder)
            placeholder_names = {s.module_name for s in placeholder_results}
            result_names &= placeholder_names

        # Convert back to SchemaMetadata objects
        return [self.schemas[name] for name in result_names if name in self.schemas]


# Global schema manager instance (initialized at server startup)
_schema_manager: SchemaManager | None = None


def initialize_schema_manager(
    repo_location: str, cache_dir: str = ".cache/registry_data"
) -> SchemaManager:
    """
    Initialize the global schema manager

    Args:
        repo_location: Path to Secure AI Foundations repository
        cache_dir: Directory to store cached schemas (default: .cache/registry_data)

    Returns:
        Initialized SchemaManager instance
    """
    global _schema_manager
    _schema_manager = SchemaManager(repo_location, cache_dir)
    _schema_manager.build_schema_registry()
    return _schema_manager


def get_schema_manager() -> SchemaManager | None:
    """
    Get the global schema manager instance

    Returns:
        SchemaManager instance or None if not initialized
    """
    return _schema_manager
