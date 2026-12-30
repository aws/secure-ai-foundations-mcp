# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Placeholder Mapper for Secure AI Foundations Sample Configurations

This module scans Secure AI Foundations sample configurations to detect and catalog all placeholders,
creating a mapping from placeholder text to normalized parameter names.

Similar to capability_mapper.py, this module:
1. Scans the repository at startup
2. Builds a comprehensive placeholder mapping
3. Saves to JSON for fast subsequent loads
4. Provides smart loading (JSON if exists, build from repo if not)
"""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from loguru import logger

from app.validation.placeholder_resolver import PlaceholderDetector, PlaceholderType


class PlaceholderMapper:
    """
    Maps placeholder text to normalized parameter names

    This class scans Secure AI Foundations sample configurations to identify all placeholder patterns
    and creates a deterministic mapping for use in configuration generation.
    """

    def __init__(self, repo_location: str):
        """
        Initialize the placeholder mapper

        Args:
            repo_location: Path to Secure AI Foundations repository
        """
        self.repo_location = repo_location
        self.placeholder_to_param: dict[str, str] = {}
        self.param_to_placeholder: dict[str, str] = {}
        self.placeholder_descriptions: dict[str, str] = {}
        self.placeholder_types: dict[str, str] = {}
        self.user_provided_params: set[str] = set()
        self.kit_placeholders: dict[str, list[str]] = {}
        self._initialized = False
        self.detector = PlaceholderDetector()

    def build_mapping(
        self, save_to_file: str = ".cache/registry_data/placeholder_mapping.json"
    ) -> None:
        """
        Build the placeholder mapping by scanning sample configurations

        This method:
        1. Scans all sample_configs directories
        2. Detects placeholders in YAML files
        3. Normalizes placeholder text to parameter names
        4. Categorizes placeholders by type
        5. Saves to JSON file for persistence

        Args:
            save_to_file: Path to save the mapping as JSON
        """
        logger.info("Building placeholder mapping from sample configurations...")

        sample_configs_path = Path(self.repo_location) / "sample_configs"

        if not sample_configs_path.exists():
            logger.error(f"Sample configs directory not found: {sample_configs_path}")
            return

        # Clear existing mappings
        self.placeholder_to_param = {}
        self.param_to_placeholder = {}
        self.placeholder_descriptions = {}
        self.placeholder_types = {}
        self.user_provided_params = set()
        self.kit_placeholders = {}

        all_placeholders = {}  # Track frequency

        # Scan each starter kit
        for kit_dir in sorted(sample_configs_path.iterdir()):
            if not kit_dir.is_dir():
                continue

            kit_name = kit_dir.name
            kit_placeholders_set = set()

            # Find all YAML files in this kit
            yaml_files = list(kit_dir.glob("**/*.yaml")) + list(kit_dir.glob("**/*.yml"))

            for yaml_file in yaml_files:
                try:
                    placeholders = self.detector.detect_in_file(yaml_file)

                    for p in placeholders:
                        kit_placeholders_set.add(p.original_text)

                        # Track frequency
                        if p.original_text not in all_placeholders:
                            all_placeholders[p.original_text] = {
                                "count": 0,
                                "type": p.placeholder_type,
                                "kits": [],
                            }
                        all_placeholders[p.original_text]["count"] += 1
                        if kit_name not in all_placeholders[p.original_text]["kits"]:
                            all_placeholders[p.original_text]["kits"].append(kit_name)

                except Exception as e:
                    logger.debug(f"Could not scan {yaml_file}: {e}")

            self.kit_placeholders[kit_name] = sorted(kit_placeholders_set)

        # Build mappings from detected placeholders
        self._build_mappings_from_placeholders(all_placeholders)

        self._initialized = True
        logger.info(
            f"Placeholder mapping built successfully. Mapped {len(self.placeholder_to_param)} placeholders."
        )

        # Always save to JSON file for persistence
        self.save_to_json(save_to_file)

    def _build_mappings_from_placeholders(self, all_placeholders: dict[str, dict]) -> None:
        """
        Build normalized mappings from detected placeholders

        Args:
            all_placeholders: Dictionary of placeholder data
        """
        # Define normalization rules for common placeholder patterns
        normalization_rules = {
            # Organization variations -> organization
            r"<unique[-\s]org[-\s]name>": "organization",
            r"<your[-\s]org[-\s]name>": "organization",
            r"<add[-\s]org>": "organization",
            r"<org>": "organization",
            # VPC variations -> vpc_id
            r"<your\s+vpc\s+id>": "vpc_id",
            r"<vpc\s+id>": "vpc_id",
            # Subnet variations
            r"<your\s+subnet\s+id\s*(\d*)>": lambda m: (
                f"subnet_id_{m.group(1)}" if m.group(1) else "subnet_id"
            ),
            r"<subnet\s+id\s+(\d+)>": lambda m: f"subnet_id_{m.group(1)}",
            # App/DB specific subnets
            r"<your\s+app\s+subnet\s+id\s+(\d+)>": lambda m: f"app_subnet_id_{m.group(1)}",
            r"<your\s+db\s+subnet\s+id\s+(\d+)>": lambda m: f"db_subnet_id_{m.group(1)}",
            # Security groups
            r"<your\s+app\s+sg>": "app_security_group",
            r"<your\s+db\s+sg>": "db_security_group",
            # Team names
            r"<your\s+datascience\s+team\s+name>": "datascience_team_name",
            # Models
            r"<your_model>": "llm_model",
            r"<kb_embedding_model>": "kb_embedding_model",
            r"<kb_parsing_model>": "kb_parsing_model",
            # Region
            r"<region>": "region",
            r"<your[-\s]aws[-\s]region[-\s]name>": "region",
            # Terraform state
            r"<your[-\s]tf[-\s]state[-\s]bucket[-\s]name>": "tf_state_bucket",
            r"<your[-\s]tf[-\s]state[-\s]lock[-\s]ddb[-\s]table>": "tf_state_lock_table",
        }

        for placeholder_text, data in all_placeholders.items():
            param_name = self._normalize_placeholder(placeholder_text, normalization_rules)
            placeholder_type = data["type"]

            # Store mappings
            self.placeholder_to_param[placeholder_text] = param_name

            # Use most common placeholder format for reverse mapping
            if param_name not in self.param_to_placeholder:
                self.param_to_placeholder[param_name] = placeholder_text

            # Store type
            self.placeholder_types[param_name] = placeholder_type.value

            # Generate description
            if param_name not in self.placeholder_descriptions:
                self.placeholder_descriptions[param_name] = self._generate_description(
                    param_name, placeholder_type
                )

            # Determine if user-provided
            if self._requires_user_input(placeholder_type):
                self.user_provided_params.add(param_name)

    def _normalize_placeholder(self, placeholder_text: str, rules: dict) -> str:
        """
        Normalize a placeholder text to a parameter name

        Args:
            placeholder_text: Original placeholder text
            rules: Normalization rules

        Returns:
            Normalized parameter name
        """
        text_lower = placeholder_text.lower()

        # Try pattern matching rules
        for pattern, replacement in rules.items():
            match = re.match(pattern, text_lower)
            if match:
                if callable(replacement):
                    return replacement(match)
                else:
                    return replacement

        # Default normalization: remove brackets, convert to snake_case
        clean = (
            placeholder_text.replace("<", "").replace(">", "").replace("${", "").replace("}", "")
        )
        param_name = clean.lower().replace(" ", "_").replace("-", "_")

        return param_name

    def _generate_description(self, param_name: str, placeholder_type: PlaceholderType) -> str:
        """
        Generate a human-readable description for a parameter

        Args:
            param_name: Parameter name
            placeholder_type: Type of placeholder

        Returns:
            Description string
        """
        # Predefined descriptions for common parameters
        descriptions = {
            "organization": "Globally unique organization name (lowercase, alphanumeric with hyphens, max 20 chars)",
            "vpc_id": "VPC ID where resources will be deployed (e.g., vpc-12345678)",
            "subnet_id": "Subnet ID for resource deployment (e.g., subnet-12345678)",
            "region": "AWS region (e.g., us-east-1)",
            "datascience_team_name": "Name of the data science team (e.g., ds-team-alpha)",
            "llm_model": "Bedrock LLM model ID (e.g., anthropic.claude-3-5-sonnet-20240620-v1:0)",
            "kb_embedding_model": "Knowledge base embedding model (e.g., amazon.titan-embed-text-v2:0)",
            "kb_parsing_model": "Knowledge base parsing model (e.g., anthropic.claude-3-5-sonnet-20240620-v1:0)",
        }

        if param_name in descriptions:
            return descriptions[param_name]

        # Generate based on type
        if placeholder_type == PlaceholderType.VPC:
            return f"VPC ID for {param_name.replace('_', ' ')}"
        elif placeholder_type == PlaceholderType.SUBNET:
            return f"Subnet ID for {param_name.replace('_', ' ')}"
        elif placeholder_type == PlaceholderType.BUCKET:
            return f"S3 bucket name for {param_name.replace('_', ' ')}"
        elif placeholder_type == PlaceholderType.ROLE:
            return f"IAM role name for {param_name.replace('_', ' ')}"
        elif placeholder_type == PlaceholderType.ARN:
            return f"ARN for {param_name.replace('_', ' ')}"
        elif placeholder_type == PlaceholderType.SECRET:
            return f"Secret value for {param_name.replace('_', ' ')}"
        else:
            return f"Value for {param_name.replace('_', ' ')}"

    def _requires_user_input(self, placeholder_type: PlaceholderType) -> bool:
        """
        Determine if a placeholder type requires user input

        Args:
            placeholder_type: Type of placeholder

        Returns:
            True if user input is required (always True - all placeholders require user input)
        """
        # ALL placeholders require user input
        # We don't auto-generate values - we ask the user to provide them
        return True

    def get_param_name(self, placeholder_text: str) -> str | None:
        """
        Get the normalized parameter name for a placeholder

        Args:
            placeholder_text: Original placeholder text

        Returns:
            Parameter name or None if not found
        """
        return self.placeholder_to_param.get(placeholder_text)

    def get_placeholder_text(self, param_name: str) -> str | None:
        """
        Get the placeholder text for a parameter name

        Args:
            param_name: Parameter name

        Returns:
            Placeholder text or None if not found
        """
        return self.param_to_placeholder.get(param_name)

    def get_description(self, param_name: str) -> str:
        """
        Get the description for a parameter

        Args:
            param_name: Parameter name

        Returns:
            Description string
        """
        return self.placeholder_descriptions.get(param_name, f"Value for {param_name}")

    def requires_user_input(self, param_name: str) -> bool:
        """
        Check if a parameter requires user input

        Args:
            param_name: Parameter name

        Returns:
            True if user input is required
        """
        return param_name in self.user_provided_params

    def get_kit_placeholders(self, kit_name: str) -> list[str]:
        """
        Get all placeholders for a specific starter kit

        Args:
            kit_name: Starter kit name

        Returns:
            List of placeholder texts
        """
        return self.kit_placeholders.get(kit_name, [])

    def get_all_param_names(self) -> list[str]:
        """
        Get all parameter names

        Returns:
            List of parameter names
        """
        return sorted(self.param_to_placeholder.keys())

    def is_initialized(self) -> bool:
        """Check if the placeholder mapping has been built"""
        return self._initialized

    def to_dict(self) -> dict[str, Any]:
        """
        Export all mappings as a dictionary

        Returns:
            Dictionary with all mapping data
        """
        return {
            "placeholder_to_param": self.placeholder_to_param,
            "param_to_placeholder": self.param_to_placeholder,
            "placeholder_descriptions": self.placeholder_descriptions,
            "placeholder_types": self.placeholder_types,
            "user_provided_params": list(self.user_provided_params),
            "kit_placeholders": self.kit_placeholders,
        }

    def save_to_json(self, output_path: str) -> None:
        """
        Save the placeholder mapping to a JSON file

        Args:
            output_path: Path where the JSON file should be saved
        """
        output_file = Path(output_path)
        output_file.parent.mkdir(parents=True, exist_ok=True)

        # Create a structured export with metadata
        export_data = {
            "metadata": {
                "total_placeholders": len(self.placeholder_to_param),
                "total_params": len(self.param_to_placeholder),
                "total_kits": len(self.kit_placeholders),
                "user_provided_count": len(self.user_provided_params),
                "generated_at": datetime.now().isoformat(),
                "initialized": self._initialized,
                "repo_location": self.repo_location,
            },
            "mappings": self.to_dict(),
        }

        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(export_data, f, indent=2, sort_keys=True)

        logger.info(f"Placeholder mapping saved to {output_path}")
        logger.info(f"  - {len(self.placeholder_to_param)} placeholders")
        logger.info(f"  - {len(self.param_to_placeholder)} parameters")
        logger.info(f"  - {len(self.user_provided_params)} require user input")

    def load_from_json(self, input_path: str) -> None:
        """
        Load the placeholder mapping from a JSON file

        Args:
            input_path: Path to the JSON file to load
        """
        input_file = Path(input_path)
        if not input_file.exists():
            logger.error(f"JSON file not found: {input_path}")
            return

        try:
            with open(input_file, encoding="utf-8") as f:
                data = json.load(f)

            # Load the mappings
            if "mappings" in data:
                mappings = data["mappings"]
                self.placeholder_to_param = mappings.get("placeholder_to_param", {})
                self.param_to_placeholder = mappings.get("param_to_placeholder", {})
                self.placeholder_descriptions = mappings.get("placeholder_descriptions", {})
                self.placeholder_types = mappings.get("placeholder_types", {})
                self.user_provided_params = set(mappings.get("user_provided_params", []))
                self.kit_placeholders = mappings.get("kit_placeholders", {})
                self._initialized = True

                logger.info(f"Placeholder mapping loaded from {input_path}")
                logger.info(f"  - {len(self.placeholder_to_param)} placeholders")
                logger.info(f"  - {len(self.param_to_placeholder)} parameters")
            else:
                logger.error(f"Invalid JSON format in {input_path}")
        except Exception as e:
            logger.error(f"Error loading placeholder mapping from {input_path}: {e}")


# Global placeholder mapper instance (initialized at server startup)
_placeholder_mapper: PlaceholderMapper | None = None


def initialize_placeholder_mapper(
    repo_location: str, save_to_file: str = ".cache/registry_data/placeholder_mapping.json"
) -> PlaceholderMapper:
    """
    Initialize the global placeholder mapper

    Args:
        repo_location: Path to Secure AI Foundations repository
        save_to_file: Path to save the mapping as JSON

    Returns:
        Initialized PlaceholderMapper instance
    """
    global _placeholder_mapper
    _placeholder_mapper = PlaceholderMapper(repo_location)
    _placeholder_mapper.build_mapping(save_to_file=save_to_file)
    return _placeholder_mapper


def load_or_build_placeholder_mapper(
    repo_location: str, json_path: str = ".cache/registry_data/placeholder_mapping.json"
) -> PlaceholderMapper:
    """
    Load placeholder mapper from JSON if exists, otherwise build from scratch

    This function provides smart initialization:
    - If JSON file exists: Load from JSON (fast ~10ms)
    - If JSON file doesn't exist: Build from repo and save to JSON (slower ~1-2s)

    Args:
        repo_location: Path to Secure AI Foundations repository
        json_path: Path to the JSON file

    Returns:
        Initialized PlaceholderMapper instance
    """
    global _placeholder_mapper
    _placeholder_mapper = PlaceholderMapper(repo_location)

    json_file = Path(json_path)

    if json_file.exists():
        logger.info(f"Loading placeholder mapping from {json_path}")
        _placeholder_mapper.load_from_json(json_path)
    else:
        logger.info("JSON file not found. Building placeholder mapping from repository.")
        _placeholder_mapper.build_mapping(save_to_file=json_path)

    return _placeholder_mapper


def get_placeholder_mapper() -> PlaceholderMapper | None:
    """
    Get the global placeholder mapper instance

    Returns:
        PlaceholderMapper instance or None if not initialized
    """
    return _placeholder_mapper
