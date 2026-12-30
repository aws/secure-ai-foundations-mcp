# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Capability Mapper for Secure AI Foundations Modules

This module creates a deterministic mapping from user requirements/capabilities
to valid Secure AI Foundations modules. It parses module metadata (package.json keywords, README files)
to build a capability-to-module dictionary.

The mapper ensures that only modules present in the Module Index can be selected,
preventing LLMs from inventing non-existent module names.
"""

import hashlib
import json
import re
from typing import Any

from loguru import logger

from ingestion.module_index import ModuleIndex, ModuleMetadata


def compute_module_signature(module_index: ModuleIndex) -> str:
    """
    Compute a content signature of the module set in the given index.

    The signature is a SHA-256 over the sorted, serialized metadata of every
    module. Unlike a plain module count, this detects content changes (renamed
    modules, edited descriptions/dependencies) even when the count is unchanged.

    Args:
        module_index: Initialized ModuleIndex instance

    Returns:
        Hex digest string
    """
    modules = sorted(module_index.get_all_modules(), key=lambda m: m.package_name)
    hasher = hashlib.sha256()
    for module in modules:
        payload = json.dumps(module.to_dict(), sort_keys=True, ensure_ascii=True)
        hasher.update(payload.encode("utf-8"))
        hasher.update(b"\0")
    return hasher.hexdigest()


class CapabilityMapper:
    """
    Maps user requirements and capabilities to valid Secure AI Foundations modules

    This class builds a deterministic mapping from capability keywords to module names
    by parsing module metadata including package.json keywords and README content.
    """

    def __init__(self, module_index: ModuleIndex):
        """
        Initialize the capability mapper

        Args:
            module_index: Initialized ModuleIndex instance
        """
        self.module_index = module_index
        self.capability_map: dict[str, list[str]] = {}
        self.service_mapping: dict[str, list[str]] = {}
        self._initialized = False

    def build_mapping(
        self, save_to_file: str = ".cache/registry_data/capability_mapping.json"
    ) -> None:
        """
        Build the capability-to-module mapping

        This method:
        1. Parses module package.json keywords field
        2. Parses module README files for capability descriptions
        3. Creates deterministic mapping dictionary
        4. Stores in memory for fast lookup
        5. Saves to JSON file for persistence

        Args:
            save_to_file: Path to save the mapping as JSON (default: registry_data/capability_mapping.json)
        """
        if not self.module_index.is_initialized():
            logger.error("Module index not initialized. Cannot build capability mapping.")
            return

        logger.info("Building capability-to-module mapping...")

        # Clear existing mapping
        self.capability_map = {}

        # Process each module in the index
        for module in self.module_index.get_all_modules():
            capabilities = self._extract_capabilities_from_module(module)

            # Add module to capability map for each capability
            for capability in capabilities:
                capability_key = capability.lower().strip()
                if capability_key not in self.capability_map:
                    self.capability_map[capability_key] = []

                if module.package_name not in self.capability_map[capability_key]:
                    self.capability_map[capability_key].append(module.package_name)

        self._initialized = True
        logger.info(
            f"Capability mapping built successfully. Mapped {len(self.capability_map)} capabilities."
        )

        # Build primary service-to-module mapping
        self._build_service_mapping()

        # Always save to JSON file for persistence
        self.save_to_json(save_to_file)

    def _extract_capabilities_from_module(self, module: ModuleMetadata) -> set[str]:
        """
        Extract capabilities from a module's metadata

        Args:
            module: ModuleMetadata object

        Returns:
            Set of capability keywords
        """
        capabilities = set()

        # Extract from package.json keywords
        if module.package_json_path:
            keywords = self._extract_keywords_from_package_json(module.package_json_path)
            capabilities.update(keywords)

        # Extract from README content
        if module.readme_path:
            readme_capabilities = self._extract_capabilities_from_readme(module.readme_path)
            capabilities.update(readme_capabilities)

        # Extract from module name (e.g., @aws-mdaa/athena-workgroup -> athena)
        name_capabilities = self._extract_capabilities_from_name(module.package_name)
        capabilities.update(name_capabilities)

        # Extract from description
        if module.description:
            desc_capabilities = self._extract_capabilities_from_text(module.description)
            capabilities.update(desc_capabilities)

        return capabilities

    def _extract_keywords_from_package_json(self, package_json_path: str) -> set[str]:
        """
        Extract keywords from package.json

        Args:
            package_json_path: Path to package.json file

        Returns:
            Set of keywords
        """
        keywords = set()

        try:
            with open(package_json_path, encoding="utf-8") as f:
                package_data = json.load(f)

            # Extract keywords field
            if "keywords" in package_data and isinstance(package_data["keywords"], list):
                for keyword in package_data["keywords"]:
                    if isinstance(keyword, str):
                        keywords.add(keyword.lower().strip())
        except Exception as e:
            logger.debug(f"Error extracting keywords from {package_json_path}: {e}")

        return keywords

    def _extract_capabilities_from_readme(self, readme_path: str) -> set[str]:
        """
        Extract capabilities from README.md content

        Args:
            readme_path: Path to README.md file

        Returns:
            Set of capability keywords
        """
        capabilities = set()

        try:
            with open(readme_path, encoding="utf-8") as f:
                content = f.read()

            # Extract capabilities from text
            capabilities.update(self._extract_capabilities_from_text(content))

        except Exception as e:
            logger.debug(f"Error extracting capabilities from {readme_path}: {e}")

        return capabilities

    def _extract_capabilities_from_text(self, text: str) -> set[str]:
        """
        Extract capability keywords from text content

        Args:
            text: Text content to analyze

        Returns:
            Set of capability keywords
        """
        capabilities = set()

        # Common AWS service names and data platform capabilities
        capability_patterns = [
            # AWS Services
            r"\b(s3|athena|glue|lakeformation|lake formation|redshift|sagemaker|bedrock)\b",
            r"\b(quicksight|opensearch|dynamodb|lambda|step functions|stepfunctions)\b",
            r"\b(eventbridge|cloudtrail|cloudwatch|iam|ec2|vpc|rds|aurora)\b",
            r"\b(kinesis|firehose|emr|databrew|dms|datasync|transfer|sftp)\b",
            r"\b(macie|datazone|api gateway|apigateway)\b",
            # Data platform capabilities
            r"\b(data lake|datalake|data warehouse|datawarehouse|lakehouse)\b",
            r"\b(analytics|visualization|reporting|dashboard|query)\b",
            r"\b(governance|compliance|security|access control|audit)\b",
            r"\b(machine learning|ml|ai|artificial intelligence|data science)\b",
            r"\b(etl|data processing|data pipeline|workflow|orchestration)\b",
            r"\b(storage|catalog|metadata|schema|database)\b",
            r"\b(streaming|batch|real-time|realtime)\b",
            r"\b(notebook|studio|workspace|development)\b",
            r"\b(crawler|job|transform|integration)\b",
            r"\b(bootstrap|foundation|core|utility|networking)\b",
        ]

        text_lower = text.lower()

        for pattern in capability_patterns:
            matches = re.finditer(pattern, text_lower, re.IGNORECASE)
            for match in matches:
                capability = match.group(1).strip()
                capabilities.add(capability)

        return capabilities

    def _extract_capabilities_from_name(self, package_name: str) -> set[str]:
        """
        Extract capabilities from module package name

        Args:
            package_name: Module package name (e.g., @aws-mdaa/athena-workgroup)

        Returns:
            Set of capability keywords
        """
        capabilities = set()

        # Remove @aws-mdaa/ prefix
        name = package_name.replace("@aws-mdaa/", "")

        # Split by hyphens and underscores
        parts = re.split(r"[-_]", name)

        # Add each part as a capability
        for part in parts:
            if part and len(part) > 2:  # Skip very short parts
                capabilities.add(part.lower())

        # Add the full name without prefix
        capabilities.add(name.lower())

        # Common name mappings
        name_mappings = {
            "datalake": ["data lake", "s3", "storage"],
            "athena": ["query", "analytics", "sql"],
            "glue": ["catalog", "metadata", "crawler", "etl"],
            "lakeformation": ["lake formation", "governance", "access control"],
            "redshift": ["data warehouse", "datawarehouse", "analytics"],
            "sagemaker": ["machine learning", "ml", "data science", "ai"],
            "bedrock": ["ai", "llm", "generative ai", "genai"],
            "quicksight": ["visualization", "dashboard", "reporting", "bi"],
            "opensearch": ["search", "analytics", "logging"],
            "datazone": ["data catalog", "governance", "discovery"],
            "audit": ["compliance", "logging", "cloudtrail"],
            "bootstrap": ["foundation", "core", "setup"],
        }

        for key, aliases in name_mappings.items():
            if key in name.lower():
                capabilities.update(aliases)

        return capabilities

    def _build_service_mapping(self) -> None:
        """
        Build a focused mapping from AWS service names to their primary Secure AI Foundations modules.

        Unlike the broad capability_map (which maps every module that *mentions* a service),
        this maps each AWS service to only the module(s) that *implement* that service.
        Uses regex patterns against module package names for precise matching.
        """
        # Patterns: AWS service name -> regex patterns matching Secure AI Foundations module short names
        service_patterns: dict[str, list[str]] = {
            "S3": [r"^datalake$"],
            "GLUE": [r"^glue-catalog$"],
            "ATHENA": [r"^athena-workgroup$"],
            "REDSHIFT": [r"^datawarehouse$"],
            "SAGEMAKER": [r"^sagemaker$", r"^sagemaker-project$"],
            "LAKEFORMATION": [r"^lakeformation-settings$", r"^lakeformation-access-control$"],
            "IAM": [r"^roles$"],
            "CLOUDWATCH": [r"^dataops-dashboard$"],
            "CLOUDTRAIL": [r"^audit-trail$"],
            "OPENSEARCH": [r"^opensearch$"],
            "DYNAMODB": [r"^dataops-dynamodb$"],
            "LAMBDA": [r"^dataops-lambda$"],
            "STEP_FUNCTIONS": [r"^dataops-stepfunction$"],
            "EVENTBRIDGE": [r"^eventbridge$"],
            "EC2": [r"^ec2$"],
            "QUICKSIGHT": [
                r"^quicksight-account$",
                r"^quicksight-namespace$",
                r"^quicksight-project$",
            ],
            "BEDROCK": [r"^bedrock-builder$", r"^bedrock-settings$"],
            "MACIE": [r"^macie-session$"],
            "DATAZONE": [r"^datazone$"],
            "DATASYNC": [r"^datasync$"],
            "DMS": [r"^dataops-dms$"],
            "DATABREW": [r"^dataops-databrew$"],
            "API_GATEWAY": [r"^m2m-api$"],
            "SFTP": [r"^sftp-server$", r"^sftp-users$"],
            "SERVICE_CATALOG": [r"^service-catalog$"],
        }

        # Services with no Secure AI Foundations module
        unmappable = [
            "EMR",
            "KINESIS",
            "VPC",
            "SNS",
            "SQS",
            "RDS",
            "ECS",
            "EKS",
            "KMS",
            "SECRETS_MANAGER",
            "CLOUDFORMATION",
        ]

        all_module_names = sorted(m.package_name for m in self.module_index.get_all_modules())

        self.service_mapping = {}

        for service, patterns in service_patterns.items():
            matched = []
            for pattern in patterns:
                for module_name in all_module_names:
                    short = module_name.replace("@aws-mdaa/", "")
                    if re.search(pattern, short) and module_name not in matched:
                        matched.append(module_name)
            self.service_mapping[service] = matched

        for service in unmappable:
            if service not in self.service_mapping:
                self.service_mapping[service] = []

        mapped_count = sum(1 for v in self.service_mapping.values() if v)
        logger.info(f"Service mapping built: {mapped_count} services mapped to modules")

    def resolve_capability(self, capability: str, semantic: bool = True) -> list[str]:
        """
        Resolve a capability to a list of valid module names

        Supports semantic interpretation with fallback to exact matches.
        All returned modules are guaranteed to exist in the module index.

        Args:
            capability: Capability keyword or requirement
            semantic: If True, use semantic matching; if False, use exact match only

        Returns:
            List of valid module names that provide this capability
        """
        capability_key = capability.lower().strip()

        # Step 1: Try exact match first
        if capability_key in self.capability_map:
            modules = self.capability_map[capability_key].copy()
            # Validate all modules exist in index
            return self._validate_and_filter_modules(modules)

        # Step 2: If semantic matching is enabled, try fuzzy matching
        if semantic:
            matches = []

            # Find capabilities that contain the query or vice versa
            for cap_key, modules in self.capability_map.items():
                if capability_key in cap_key or cap_key in capability_key:
                    matches.extend(modules)

            # Remove duplicates while preserving order
            seen = set()
            result = []
            for module in matches:
                if module not in seen:
                    seen.add(module)
                    result.append(module)

            # Validate all modules exist in index
            return self._validate_and_filter_modules(result)

        # Step 3: No matches found
        return []

    def _validate_and_filter_modules(self, module_names: list[str]) -> list[str]:
        """
        Validate that modules exist in the module index and filter out invalid ones

        This prevents LLM from inventing module names not in the index.

        Args:
            module_names: List of module names to validate

        Returns:
            List of valid module names that exist in the index
        """
        valid_modules = []

        for module_name in module_names:
            module = self.module_index.get_module(module_name)
            if module is not None:
                valid_modules.append(module_name)
            else:
                logger.warning(f"Module {module_name} not found in index. Filtering out.")

        return valid_modules

    def resolve_capabilities(self, capabilities: list[str], semantic: bool = True) -> list[str]:
        """
        Resolve multiple capabilities to a list of valid module names

        Ensures all returned modules exist in the module index.

        Args:
            capabilities: List of capability keywords or requirements
            semantic: If True, use semantic matching; if False, use exact match only

        Returns:
            List of unique valid module names that provide these capabilities
        """
        all_modules = []

        for capability in capabilities:
            modules = self.resolve_capability(capability, semantic=semantic)
            all_modules.extend(modules)

        # Remove duplicates while preserving order
        seen = set()
        result = []
        for module in all_modules:
            if module not in seen:
                seen.add(module)
                result.append(module)

        return result

    def get_all_capabilities(self) -> list[str]:
        """
        Get all capabilities in the mapping

        Returns:
            List of all capability keywords
        """
        return sorted(self.capability_map.keys())

    def get_modules_for_capability(self, capability: str) -> list[str]:
        """
        Get modules that provide a specific capability (exact match)

        Args:
            capability: Capability keyword

        Returns:
            List of module names
        """
        capability_key = capability.lower().strip()
        return self.capability_map.get(capability_key, []).copy()

    def validate_modules(self, module_names: list[str]) -> dict[str, bool]:
        """
        Validate that module names exist in the module index

        Args:
            module_names: List of module names to validate

        Returns:
            Dictionary mapping module names to validation status
        """
        validation_results = {}

        for module_name in module_names:
            module = self.module_index.get_module(module_name)
            validation_results[module_name] = module is not None

        return validation_results

    def resolve_with_validation(self, capability: str, semantic: bool = True) -> dict[str, Any]:
        """
        Resolve a capability and return detailed information including validation

        Args:
            capability: Capability keyword or requirement
            semantic: If True, use semantic matching; if False, use exact match only

        Returns:
            Dictionary with resolution details:
            - modules: List of valid module names
            - match_type: 'exact' or 'semantic'
            - all_valid: True if all resolved modules exist in index
        """
        capability_key = capability.lower().strip()
        match_type = "none"
        modules = []

        # Try exact match first
        if capability_key in self.capability_map:
            modules = self.capability_map[capability_key].copy()
            match_type = "exact"
        elif semantic:
            # Try semantic matching
            matches = []
            for cap_key, cap_modules in self.capability_map.items():
                if capability_key in cap_key or cap_key in capability_key:
                    matches.extend(cap_modules)

            # Remove duplicates
            seen = set()
            for module in matches:
                if module not in seen:
                    seen.add(module)
                    modules.append(module)

            if modules:
                match_type = "semantic"

        # Validate all modules
        valid_modules = self._validate_and_filter_modules(modules)
        all_valid = len(valid_modules) == len(modules)

        return {
            "capability": capability,
            "modules": valid_modules,
            "match_type": match_type,
            "all_valid": all_valid,
            "filtered_count": len(modules) - len(valid_modules),
        }

    def is_initialized(self) -> bool:
        """Check if the capability mapping has been built"""
        return self._initialized

    def get_capability_count(self) -> int:
        """Get the number of capabilities in the mapping"""
        return len(self.capability_map)

    def get_service_mapping(self) -> dict[str, list[str]]:
        """Get the primary service-to-module mapping."""
        return self.service_mapping

    def to_dict(self) -> dict[str, list[str]]:
        """
        Export the capability mapping as a dictionary

        Returns:
            Dictionary with capabilities as keys and module lists as values
        """
        return self.capability_map.copy()

    def save_to_json(self, output_path: str) -> None:
        """
        Save the capability mapping to a JSON file

        Args:
            output_path: Path where the JSON file should be saved
        """
        import json
        from pathlib import Path

        output_file = Path(output_path)
        output_file.parent.mkdir(parents=True, exist_ok=True)

        # Create a structured export with metadata
        export_data = {
            "metadata": {
                "total_capabilities": len(self.capability_map),
                "total_modules": len(
                    {module for modules in self.capability_map.values() for module in modules}
                ),
                "module_index_count": len(self.module_index.get_all_modules()),
                # Content signature of the module set: detects changes that the
                # module count alone would miss (e.g. a renamed module or edited
                # metadata with the same count).
                "module_signature": compute_module_signature(self.module_index),
                "generated_at": self._get_timestamp(),
                "initialized": self._initialized,
            },
            "capability_mapping": self.capability_map,
            "service_mapping": self.service_mapping,
        }

        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(export_data, f, indent=2, sort_keys=True)

        logger.info(f"Capability mapping saved to {output_path}")

    def load_from_json(self, input_path: str) -> None:
        """
        Load the capability mapping from a JSON file

        Args:
            input_path: Path to the JSON file to load
        """
        import json
        from pathlib import Path

        input_file = Path(input_path)
        if not input_file.exists():
            logger.error(f"JSON file not found: {input_path}")
            return

        try:
            with open(input_file, encoding="utf-8") as f:
                data = json.load(f)

            # Load the capability mapping
            if "capability_mapping" in data:
                self.capability_map = data["capability_mapping"]
                self.service_mapping = data.get("service_mapping", {})
                self._initialized = True
                logger.info(f"Capability mapping loaded from {input_path}")
                logger.info(
                    f"Loaded {len(self.capability_map)} capabilities, {len(self.service_mapping)} service mappings"
                )
            else:
                # Handle legacy format (direct mapping)
                self.capability_map = data
                self._initialized = True
                logger.info(f"Capability mapping loaded from {input_path} (legacy format)")
        except Exception as e:
            logger.error(f"Error loading capability mapping from {input_path}: {e}")

    def _get_timestamp(self) -> str:
        """Get current timestamp in ISO format"""
        from datetime import datetime

        return datetime.now().isoformat()


# Global capability mapper instance (initialized at server startup)
_capability_mapper: CapabilityMapper | None = None


def initialize_capability_mapper(
    module_index: ModuleIndex, save_to_file: str = ".cache/registry_data/capability_mapping.json"
) -> CapabilityMapper:
    """
    Initialize the global capability mapper

    Args:
        module_index: Initialized ModuleIndex instance
        save_to_file: Path to save the mapping as JSON (default: registry_data/capability_mapping.json)

    Returns:
        Initialized CapabilityMapper instance
    """
    global _capability_mapper
    _capability_mapper = CapabilityMapper(module_index)
    _capability_mapper.build_mapping(save_to_file=save_to_file)
    return _capability_mapper


def load_or_build_capability_mapper(
    module_index: ModuleIndex, json_path: str = ".cache/registry_data/capability_mapping.json"
) -> CapabilityMapper:
    """
    Load capability mapper from JSON if exists, otherwise build from scratch

    This function provides smart initialization:
    - If JSON file exists AND is up-to-date with the module index: Load from JSON (fast)
    - If JSON file exists but is stale (module count mismatch): Rebuild from repo
    - If JSON file doesn't exist: Build from repo and save to JSON (slower)

    Args:
        module_index: Initialized ModuleIndex instance
        json_path: Path to the JSON file (default: registry_data/capability_mapping.json)

    Returns:
        Initialized CapabilityMapper instance
    """
    import json
    from pathlib import Path

    global _capability_mapper
    _capability_mapper = CapabilityMapper(module_index)

    json_file = Path(json_path)

    if json_file.exists():
        # Check if the cached mapping is stale using a content signature of the
        # module set (not just the count, which misses same-count changes).
        needs_rebuild = False
        try:
            with open(json_file, encoding="utf-8") as f:
                cached_data = json.load(f)
            metadata = cached_data.get("metadata", {})
            current_signature = compute_module_signature(module_index)
            cached_signature = metadata.get("module_signature")

            if cached_signature is None:
                # Pre-signature cache: fall back to the count comparison but
                # rebuild so a signature gets recorded going forward.
                cached_index_count = metadata.get(
                    "module_index_count", metadata.get("total_modules", 0)
                )
                current_module_count = len(module_index.get_all_modules())
                logger.info(
                    "Capability mapping has no module signature (pre-signature cache); "
                    f"rebuilding to record one (cached count={cached_index_count}, "
                    f"current count={current_module_count})."
                )
                needs_rebuild = True
            elif cached_signature != current_signature:
                logger.info(
                    "Capability mapping is stale: module set signature changed. Rebuilding."
                )
                needs_rebuild = True
        except Exception as e:
            logger.warning(f"Could not validate cached capability mapping: {e}. Rebuilding.")
            needs_rebuild = True

        if needs_rebuild:
            _capability_mapper.build_mapping(save_to_file=json_path)
        else:
            logger.info(f"Loading capability mapping from {json_path}")
            _capability_mapper.load_from_json(json_path)
    else:
        logger.info("JSON file not found. Building capability mapping from repository.")
        _capability_mapper.build_mapping(save_to_file=json_path)

    return _capability_mapper


def get_capability_mapper() -> CapabilityMapper | None:
    """
    Get the global capability mapper instance

    Returns:
        CapabilityMapper instance or None if not initialized
    """
    return _capability_mapper
