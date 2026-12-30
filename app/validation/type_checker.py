# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Type Checker for Secure AI Foundations Configuration

Validates types and data structures in configuration files.
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)


class TypeChecker:
    """Validates types in configuration data."""

    def __init__(self):
        """Initialize the type checker."""
        pass

    def validate_type(self, value: Any, expected_type: str) -> bool:
        """
        Validate that a value matches the expected type.

        Args:
            value: The value to check
            expected_type: The expected type (string, number, boolean, array, object)

        Returns:
            True if type matches, False otherwise
        """
        type_map = {
            "string": str,
            "number": (int, float),
            "boolean": bool,
            "array": list,
            "object": dict,
        }

        expected = type_map.get(expected_type)
        if expected is None:
            logger.warning(f"Unknown type: {expected_type}")
            return True  # Allow unknown types

        return isinstance(value, expected)

    def validate_config_types(self, config: dict[str, Any], schema: dict[str, Any]) -> list[str]:
        """
        Validate all types in a configuration against a schema.

        Args:
            config: The configuration to validate
            schema: The schema defining expected types

        Returns:
            List of validation errors (empty if valid)
        """
        errors = []

        for key, value in config.items():
            if key in schema:
                expected_type = schema[key].get("type")
                if expected_type and not self.validate_type(value, expected_type):
                    errors.append(
                        f"Type mismatch for '{key}': expected {expected_type}, "
                        f"got {type(value).__name__}"
                    )

        return errors
