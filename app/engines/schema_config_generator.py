# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Schema-Based Configuration Generator for Secure AI Foundations

This module generates module configurations from normalized schema definitions.
It uses the SchemaManager to access schema metadata and generates valid
configuration blocks that comply with schema requirements.

Key Features:
- Generate configurations from schema definitions
- Apply required and optional fields from schemas
- Use default values from schemas
- Validate generated configs against schemas
- Support placeholder resolution
"""

from dataclasses import dataclass, field
from typing import Any

from loguru import logger

from ingestion.schema_manager import SchemaManager, SchemaMetadata


@dataclass
class ModuleConfig:
    """Generated configuration for a single module"""

    module_name: str
    config: dict[str, Any]
    required_fields_filled: list[str] = field(default_factory=list)
    optional_fields_filled: list[str] = field(default_factory=list)
    defaults_applied: list[str] = field(default_factory=list)
    placeholders_used: list[str] = field(default_factory=list)
    # Fields that received a type-correct but empty/neutral placeholder
    # (e.g. [], {}, 0, false) and therefore still need a real user-supplied value.
    # These would otherwise be hidden because they are not detectable ${FIELD} strings.
    fields_needing_values: list[str] = field(default_factory=list)
    validation_errors: list[str] = field(default_factory=list)


@dataclass
class ConfigGenerationResult:
    """Result of configuration generation"""

    module_configs: list[ModuleConfig]
    success: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class SchemaConfigGenerator:
    """
    Schema-Based Configuration Generator

    Generates module configurations from normalized schema definitions.
    Uses SchemaManager for instant access to schema metadata.
    """

    def __init__(self, schema_manager: SchemaManager):
        """
        Initialize the schema config generator

        Args:
            schema_manager: Initialized SchemaManager instance
        """
        self.schema_manager = schema_manager

    def generate_module_config(
        self,
        module_name: str,
        user_values: dict[str, Any] | None = None,
        include_optional: bool = False,
    ) -> ModuleConfig:
        """
        Generate configuration for a single module from its schema

        Args:
            module_name: Name of the module (e.g., '@aws-mdaa/athena-workgroup')
            user_values: Optional dictionary of user-provided values
            include_optional: If True, include optional fields with defaults

        Returns:
            ModuleConfig with generated configuration
        """
        logger.debug(f"Generating config for module: {module_name}")

        # Get schema metadata
        schema = self.schema_manager.get_schema(module_name)
        if not schema:
            logger.error(f"Schema not found for module: {module_name}")
            return ModuleConfig(
                module_name=module_name,
                config={},
                validation_errors=[f"Schema not found for module: {module_name}"],
            )

        user_values = user_values or {}
        config = {}
        required_fields_filled = []
        optional_fields_filled = []
        defaults_applied = []
        placeholders_used = []
        fields_needing_values = []
        validation_errors = []

        # Process required fields
        for field_name in schema.required_fields:
            if field_name in user_values:
                # Use user-provided value
                config[field_name] = user_values[field_name]
                required_fields_filled.append(field_name)
            elif field_name in schema.defaults:
                # Use default value
                config[field_name] = schema.defaults[field_name]
                required_fields_filled.append(field_name)
                defaults_applied.append(field_name)
            else:
                # Missing required field - use a type-aware placeholder
                placeholder = self._generate_placeholder(field_name, schema)
                config[field_name] = placeholder
                required_fields_filled.append(field_name)
                placeholders_used.append(field_name)
                # String placeholders (${FIELD}) are self-describing. Type-correct
                # structural placeholders ([], {}, 0, false) are not, so track them
                # explicitly so the user is told they still need a real value.
                if not self._is_string_placeholder(placeholder):
                    fields_needing_values.append(field_name)

        # Process optional fields if requested
        if include_optional:
            for field_name in schema.optional_fields:
                if field_name in user_values:
                    # Use user-provided value
                    config[field_name] = user_values[field_name]
                    optional_fields_filled.append(field_name)
                elif field_name in schema.defaults:
                    # Use default value
                    config[field_name] = schema.defaults[field_name]
                    optional_fields_filled.append(field_name)
                    defaults_applied.append(field_name)

        # Validate generated config
        validation_errors = self._validate_config(schema, config)

        logger.debug(
            f"Generated config for {module_name}: "
            f"{len(required_fields_filled)} required, "
            f"{len(optional_fields_filled)} optional, "
            f"{len(defaults_applied)} defaults, "
            f"{len(placeholders_used)} placeholders"
        )

        return ModuleConfig(
            module_name=module_name,
            config=config,
            required_fields_filled=required_fields_filled,
            optional_fields_filled=optional_fields_filled,
            defaults_applied=defaults_applied,
            placeholders_used=placeholders_used,
            fields_needing_values=fields_needing_values,
            validation_errors=validation_errors,
        )

    def generate_configs_for_modules(
        self,
        module_names: list[str],
        user_values: dict[str, dict[str, Any]] | None = None,
        include_optional: bool = False,
    ) -> ConfigGenerationResult:
        """
        Generate configurations for multiple modules

        Args:
            module_names: List of module names
            user_values: Optional dictionary mapping module names to their values
            include_optional: If True, include optional fields with defaults

        Returns:
            ConfigGenerationResult with all module configs
        """
        logger.info(f"Generating configs for {len(module_names)} modules...")
        logger.debug(f"Modules: {module_names}")

        user_values = user_values or {}
        module_configs = []
        errors = []
        warnings = []

        for module_name in module_names:
            module_user_values = user_values.get(module_name, {})

            logger.info(f"Generating config for module: {module_name}")

            module_config = self.generate_module_config(
                module_name, user_values=module_user_values, include_optional=include_optional
            )

            module_configs.append(module_config)

            # Log configuration generation details
            logger.info(
                f"Config generated for {module_name}: "
                f"required fields: {len(module_config.required_fields_filled)}, "
                f"optional fields: {len(module_config.optional_fields_filled)}, "
                f"defaults applied: {len(module_config.defaults_applied)}, "
                f"placeholders used: {len(module_config.placeholders_used)}"
            )

            if module_config.placeholders_used:
                logger.info(f"Placeholders in {module_name}: {module_config.placeholders_used}")

            # Collect errors and warnings
            if module_config.validation_errors:
                errors.extend(
                    [f"{module_name}: {error}" for error in module_config.validation_errors]
                )
                logger.error(
                    f"Validation errors for {module_name}: {module_config.validation_errors}"
                )

            if module_config.placeholders_used:
                warnings.append(
                    f"{module_name}: {len(module_config.placeholders_used)} "
                    f"placeholder(s) used: {', '.join(module_config.placeholders_used[:3])}"
                )

        success = len(errors) == 0

        logger.info(
            f"Config generation complete. "
            f"Success: {success}, "
            f"Errors: {len(errors)}, "
            f"Warnings: {len(warnings)}"
        )

        if errors:
            logger.error(f"Configuration generation errors: {errors}")

        return ConfigGenerationResult(
            module_configs=module_configs, success=success, errors=errors, warnings=warnings
        )

    def _generate_placeholder(self, field_name: str, schema: SchemaMetadata) -> Any:
        """
        Generate a type-aware placeholder value for a missing required field

        The placeholder MUST be type-correct for the field's declared schema type so
        the generated YAML is structurally valid for ``mdaa cli synth``. A scalar
        ``${FIELD}`` string is only emitted for string-typed (or unknown-typed) fields;
        structured fields receive an empty/neutral value of the correct type.

        Type -> placeholder mapping:
        - string           -> ``${FIELDNAME}`` (detectable, self-describing string)
        - number/integer   -> ``0``
        - boolean          -> ``False``
        - array            -> ``[]`` (also covers role-reference list fields, e.g.
          ``dataAdminRoles``; the roles handler / RoleReferencePopulator fills these
          when Bedrock/roles are configured)
        - object           -> ``{}``
        - unknown/union    -> ``${FIELDNAME}`` string fallback

        Non-string placeholders are type-correct but empty, so callers record the field
        in ``fields_needing_values`` to keep it discoverable.

        Args:
            field_name: Name of the field
            schema: Schema metadata

        Returns:
            A type-correct placeholder value (str, int, bool, list, or dict)
        """
        field_type = self._normalize_field_type(schema.field_types.get(field_name))

        if field_type == "array":
            # Type-correct empty list. Role-reference list fields (e.g. *Roles) also
            # land here and are populated later by the roles handler when configured.
            return []
        if field_type == "object":
            return {}
        if field_type == "boolean":
            return False
        if field_type in ("number", "integer"):
            return 0

        # string, or unknown/union type -> keep a detectable string placeholder
        placeholder_name = field_name.upper().replace("-", "_")
        return f"${{{placeholder_name}}}"

    @staticmethod
    def _normalize_field_type(field_type: Any) -> str | None:
        """
        Normalize a schema-declared type into a single lowercase type string

        Schema ``type`` values are usually a string but may be a JSON-Schema union list
        (e.g. ``["string", "number"]``). For unions we prefer ``string`` when allowed
        (a ``${FIELD}`` placeholder is valid for it), otherwise the first entry.

        Args:
            field_type: Raw declared type (str, list, or None)

        Returns:
            Lowercase type string, or None if it cannot be determined
        """
        if isinstance(field_type, str):
            return field_type.lower()
        if isinstance(field_type, list):
            lowered = [t.lower() for t in field_type if isinstance(t, str)]
            if "string" in lowered:
                return "string"
            return lowered[0] if lowered else None
        return None

    @staticmethod
    def _is_string_placeholder(value: Any) -> bool:
        """Return True if value is a detectable ``${...}`` string placeholder"""
        return isinstance(value, str) and value.startswith("${") and value.endswith("}")

    def _validate_config(self, schema: SchemaMetadata, config: dict[str, Any]) -> list[str]:
        """
        Validate generated configuration against schema

        Args:
            schema: Schema metadata
            config: Generated configuration

        Returns:
            List of validation errors (empty if valid)
        """
        errors = []

        # Check all required fields are present
        for field_name in schema.required_fields:
            if field_name not in config:
                errors.append(f"Missing required field: {field_name}")

        # Check field types if available
        for field_name, value in config.items():
            if field_name in schema.field_types:
                expected_type = schema.field_types[field_name]
                if not self._check_type(value, expected_type):
                    errors.append(
                        f"Field '{field_name}' has incorrect type. "
                        f"Expected: {expected_type}, Got: {type(value).__name__}"
                    )

        return errors

    def _check_type(self, value: Any, expected_type: str) -> bool:
        """
        Check if value matches expected type

        Args:
            value: Value to check
            expected_type: Expected type string (e.g., 'string', 'number', 'boolean')

        Returns:
            True if type matches
        """
        normalized = self._normalize_field_type(expected_type)
        if normalized is None:
            # Unknown/undeterminable type, skip validation
            return True

        type_mapping = {
            "string": str,
            "number": (int, float),
            "integer": int,
            "boolean": bool,
            "array": list,
            "object": dict,
        }

        expected_python_type = type_mapping.get(normalized)
        if expected_python_type is None:
            # Unknown type, skip validation
            return True

        # A ${...} string placeholder is only valid for a string-typed field. For any
        # non-string declared type it is a genuine type mismatch (structurally wrong
        # YAML) and must be reported rather than silently passed.
        if self._is_string_placeholder(value):
            return normalized == "string"

        return isinstance(value, expected_python_type)

    def get_required_fields(self, module_name: str) -> list[str]:
        """
        Get required fields for a module

        Args:
            module_name: Name of the module

        Returns:
            List of required field names
        """
        return self.schema_manager.get_required_fields(module_name)

    def get_optional_fields(self, module_name: str) -> list[str]:
        """
        Get optional fields for a module

        Args:
            module_name: Name of the module

        Returns:
            List of optional field names
        """
        return self.schema_manager.get_optional_fields(module_name)

    def get_defaults(self, module_name: str) -> dict[str, Any]:
        """
        Get default values for a module

        Args:
            module_name: Name of the module

        Returns:
            Dictionary of default values
        """
        return self.schema_manager.get_defaults(module_name)

    def get_field_description(self, module_name: str, field_name: str) -> str | None:
        """
        Get description for a specific field

        Args:
            module_name: Name of the module
            field_name: Name of the field

        Returns:
            Field description or None
        """
        return self.schema_manager.get_field_description(module_name, field_name)
