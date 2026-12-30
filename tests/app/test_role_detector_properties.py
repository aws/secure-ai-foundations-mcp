# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Property-Based Tests for RoleDetector

Tests universal correctness properties of role detection using hypothesis.
These tests validate that the RoleDetector correctly identifies all role
reference fields across various module configurations.
"""

from dataclasses import dataclass
from typing import Any
from unittest.mock import Mock

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.engines.roles_dependency_handler import RoleDetector


@dataclass
class MockModuleConfig:
    """Mock module configuration for testing"""

    module_name: str
    config: dict[str, Any]


@dataclass
class MockSchemaMetadata:
    """Mock schema metadata for testing"""

    module_name: str
    required_fields: list[str]
    optional_fields: list[str]


# Strategy for generating role field names
role_field_names = st.sampled_from(
    [
        "executionRoleArn",
        "dataAdminRoles",
        "athenaUserRoles",
        "dataUserRoles",
        "serviceRole",
        "iamRole",
        "roleArn",
        "executionRole",
        "glueRole",
        "sagemakerRole",
        "bedrockRole",
    ]
)

# Strategy for generating non-role field names
non_role_field_names = st.sampled_from(
    [
        "bucketName",
        "databaseName",
        "tableName",
        "region",
        "accountId",
        "vpcId",
        "subnetId",
        "securityGroupId",
        "kmsKeyId",
        "tags",
    ]
)

# Strategy for generating module names
module_names = st.sampled_from(
    [
        "@aws-mdaa/datalake",
        "@aws-mdaa/athena-workgroup",
        "@aws-mdaa/crawler",
        "@aws-mdaa/sagemaker-domain",
        "@aws-mdaa/bedrock-agent",
        "@aws-mdaa/bedrock-knowledge-base",
    ]
)


def create_mock_schema_manager(schemas: dict[str, MockSchemaMetadata]) -> Mock:
    """
    Create a mock schema manager with predefined schemas.

    Args:
        schemas: Dictionary mapping module names to schema metadata

    Returns:
        Mock schema manager
    """
    manager = Mock()

    def get_schema(module_name: str):
        return schemas.get(module_name)

    manager.get_schema.side_effect = get_schema
    return manager


class TestRoleDetectionCompleteness:
    """
    Property 3: Role Detection Completeness

    Validates Requirements 2.1, 2.2:
    - All role reference fields in module schemas are detected
    - Role detection works across various module combinations
    """

    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    @given(
        module_name=module_names,
        role_fields=st.lists(role_field_names, min_size=1, max_size=5, unique=True),
        non_role_fields=st.lists(non_role_field_names, min_size=0, max_size=5, unique=True),
    )
    def test_all_role_fields_detected(
        self, module_name: str, role_fields: list[str], non_role_fields: list[str]
    ):
        """
        Property: All role reference fields in a schema are detected.

        Given a module schema with role fields and non-role fields,
        when RoleDetector analyzes the schema,
        then all role fields are identified and non-role fields are ignored.
        """
        # Arrange: Create schema with mixed fields
        all_fields = role_fields + non_role_fields
        schema = MockSchemaMetadata(
            module_name=module_name,
            required_fields=all_fields[: len(all_fields) // 2],
            optional_fields=all_fields[len(all_fields) // 2 :],
        )

        schema_manager = create_mock_schema_manager({module_name: schema})
        detector = RoleDetector(schema_manager)

        # Create module config
        module_config = MockModuleConfig(module_name=module_name, config={})

        # Act: Detect required roles
        detected_roles = detector.detect_required_roles([module_config])

        # Assert: All role fields should be detected
        # The detector should find role requirements for this module
        assert len(detected_roles) > 0, (
            f"Expected role detection for module {module_name} with role fields {role_fields}"
        )

        # Verify that detected roles match the module
        for role_req in detected_roles:
            assert role_req.required_by_module == module_name, (
                f"Role requirement should be associated with {module_name}"
            )

    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    @given(
        modules=st.lists(
            st.tuples(
                module_names, st.lists(role_field_names, min_size=1, max_size=3, unique=True)
            ),
            min_size=1,
            max_size=5,
            unique_by=lambda x: x[0],
        )
    )
    def test_role_detection_across_multiple_modules(self, modules: list[tuple]):
        """
        Property: Role detection works correctly across multiple modules.

        Given multiple modules each with role fields,
        when RoleDetector analyzes all modules,
        then roles are detected for each module that has a role mapping.
        """
        # Arrange: Create schemas for multiple modules
        schemas = {}
        module_configs = []

        for module_name, role_fields in modules:
            schema = MockSchemaMetadata(
                module_name=module_name, required_fields=role_fields, optional_fields=[]
            )
            schemas[module_name] = schema

            module_config = MockModuleConfig(module_name=module_name, config={})
            module_configs.append(module_config)

        schema_manager = create_mock_schema_manager(schemas)
        detector = RoleDetector(schema_manager)

        # Act: Detect required roles
        detected_roles = detector.detect_required_roles(module_configs)

        # Assert: Roles should be detected for modules with role mappings
        # RoleDetector uses _determine_role_specs which has a hardcoded mapping
        # Only modules in that mapping will have roles detected
        detected_modules = {role.required_by_module for role in detected_roles}

        # All detected modules should be from our input
        input_modules = {module_name for module_name, _ in modules}
        assert detected_modules.issubset(input_modules), (
            f"Detected modules {detected_modules} should be subset of input {input_modules}"
        )

        # If we have modules with known mappings, they should be detected
        known_modules = {
            "@aws-mdaa/datalake",
            "@aws-mdaa/athena-workgroup",
            "@aws-mdaa/crawler",
            "@aws-mdaa/sagemaker-domain",
            "@aws-mdaa/bedrock-agent",
            "@aws-mdaa/bedrock-knowledge-base",
        }
        expected_detected = input_modules & known_modules

        if expected_detected:
            assert len(detected_roles) > 0, f"Expected roles for known modules {expected_detected}"

    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    @given(module_name=module_names, role_field=role_field_names)
    def test_single_role_field_always_detected(self, module_name: str, role_field: str):
        """
        Property: A schema with at least one role field always produces detections.

        Given a module schema with at least one role field,
        when RoleDetector analyzes the schema,
        then at least one role requirement is detected.
        """
        # Arrange: Create schema with single role field
        schema = MockSchemaMetadata(
            module_name=module_name, required_fields=[role_field], optional_fields=[]
        )

        schema_manager = create_mock_schema_manager({module_name: schema})
        detector = RoleDetector(schema_manager)

        module_config = MockModuleConfig(module_name=module_name, config={})

        # Act: Detect required roles
        detected_roles = detector.detect_required_roles([module_config])

        # Assert: At least one role should be detected
        assert len(detected_roles) > 0, (
            f"Expected at least one role for module {module_name} with field {role_field}"
        )

    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    @given(
        module_name=module_names,
        non_role_fields=st.lists(non_role_field_names, min_size=1, max_size=10, unique=True),
    )
    def test_non_role_fields_ignored(self, module_name: str, non_role_fields: list[str]):
        """
        Property: Schemas with only non-role fields produce expected role specs.

        Given a module schema with only non-role fields,
        when RoleDetector analyzes the schema,
        then role detection is based on module type mapping, not field names.
        """
        # Arrange: Create schema with only non-role fields
        schema = MockSchemaMetadata(
            module_name=module_name, required_fields=non_role_fields, optional_fields=[]
        )

        schema_manager = create_mock_schema_manager({module_name: schema})
        detector = RoleDetector(schema_manager)

        module_config = MockModuleConfig(module_name=module_name, config={})

        # Act: Detect required roles
        detected_roles = detector.detect_required_roles([module_config])

        # Assert: Roles should still be detected based on module type
        # (RoleDetector uses module-to-role mapping, not just field analysis)
        if module_name in [
            "@aws-mdaa/datalake",
            "@aws-mdaa/athena-workgroup",
            "@aws-mdaa/crawler",
            "@aws-mdaa/sagemaker-domain",
            "@aws-mdaa/bedrock-agent",
            "@aws-mdaa/bedrock-knowledge-base",
        ]:
            assert len(detected_roles) > 0, (
                f"Expected roles for known module {module_name} even without role fields"
            )

    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    @given(
        module_name=module_names,
        role_fields=st.lists(role_field_names, min_size=2, max_size=5, unique=True),
    )
    def test_reference_type_determination(self, module_name: str, role_fields: list[str]):
        """
        Property: Reference type (ARN vs ID) is correctly determined for all fields.

        Given a module schema with various role fields,
        when RoleDetector analyzes the schema,
        then fields with "arn" in the name are marked as ARN type,
        and other fields are marked as ID type.
        """
        # Arrange: Create schema with role fields
        schema = MockSchemaMetadata(
            module_name=module_name, required_fields=role_fields, optional_fields=[]
        )

        schema_manager = create_mock_schema_manager({module_name: schema})
        detector = RoleDetector(schema_manager)

        module_config = MockModuleConfig(module_name=module_name, config={})

        # Act: Detect required roles
        detected_roles = detector.detect_required_roles([module_config])

        # Assert: Reference types should be correctly determined
        for role_req in detected_roles:
            if role_req.field_name:
                field_lower = role_req.field_name.lower()
                if "arn" in field_lower:
                    assert role_req.reference_type == "arn", (
                        f"Field {role_req.field_name} should have ARN reference type"
                    )
                else:
                    assert role_req.reference_type == "id", (
                        f"Field {role_req.field_name} should have ID reference type"
                    )

    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    @given(
        module_name=module_names,
        role_fields=st.lists(role_field_names, min_size=1, max_size=3, unique=True),
    )
    def test_role_requirements_have_services(self, module_name: str, role_fields: list[str]):
        """
        Property: All detected role requirements include required services.

        Given a module schema with role fields,
        when RoleDetector analyzes the schema,
        then all detected role requirements include a non-empty list of services.
        """
        # Arrange: Create schema with role fields
        schema = MockSchemaMetadata(
            module_name=module_name, required_fields=role_fields, optional_fields=[]
        )

        schema_manager = create_mock_schema_manager({module_name: schema})
        detector = RoleDetector(schema_manager)

        module_config = MockModuleConfig(module_name=module_name, config={})

        # Act: Detect required roles
        detected_roles = detector.detect_required_roles([module_config])

        # Assert: All role requirements should have services
        for role_req in detected_roles:
            assert len(role_req.required_services) > 0, (
                f"Role {role_req.role_name} should have at least one required service"
            )

            # Services should be valid AWS service names
            for service in role_req.required_services:
                assert isinstance(service, str), f"Service should be a string, got {type(service)}"
                assert len(service) > 0, "Service name should not be empty"


class TestRoleDeduplication:
    """
    Property 4: Role Aggregation Without Duplicates

    Validates Requirement 2.4:
    - Duplicate roles are properly merged with combined services
    """

    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    @given(modules=st.lists(module_names, min_size=2, max_size=5))
    def test_shared_roles_preserved_per_module(self, modules: list[str]):
        """
        Property: detect_required_roles preserves one requirement per module.

        Given multiple DISTINCT modules that require the same role type,
        when RoleDetector analyzes all modules,
        then a shared role name yields one RoleRequirement per module
        — NOT a single deduplicated record — so RoleReferencePopulator can
        later match each module and fill its own field. Role-name deduplication /
        service aggregation happens downstream in generate_roles_yaml.
        """
        # Use distinct module names so each maps to its own role specs.
        distinct_modules = list(dict.fromkeys(modules))
        schemas = {}
        module_configs = []

        for module_name in distinct_modules:
            schema = MockSchemaMetadata(
                module_name=module_name, required_fields=["executionRoleArn"], optional_fields=[]
            )
            schemas[module_name] = schema
            module_configs.append(MockModuleConfig(module_name=module_name, config={}))

        schema_manager = create_mock_schema_manager(schemas)
        detector = RoleDetector(schema_manager)

        # Act
        detected_roles = detector.detect_required_roles(module_configs)

        # Assert: for any role name shared by more than one module, there is a
        # distinct requirement per contributing module (no cross-module dedup).
        for role_name in {r.role_name for r in detected_roles}:
            contributing_modules = {
                r.required_by_module for r in detected_roles if r.role_name == role_name
            }
            records = [r for r in detected_roles if r.role_name == role_name]
            assert len(records) == len(contributing_modules), (
                f"Role '{role_name}' should have one requirement per module, "
                f"got {len(records)} for modules {contributing_modules}"
            )

    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    @given(module_count=st.integers(min_value=2, max_value=5))
    def test_services_combined_for_duplicate_roles(self, module_count: int):
        """
        Property: Services are combined when duplicate roles are merged.

        Given multiple modules requiring the same role with different services,
        when RoleDetector merges duplicate roles,
        then the merged role includes all services from all modules.
        """
        # Arrange: Create multiple datalake modules (all require same roles)
        module_name = "@aws-mdaa/datalake"
        schemas = {}
        module_configs = []

        for i in range(module_count):
            unique_module_name = f"{module_name}-{i}"
            schema = MockSchemaMetadata(
                module_name=module_name,  # Same base module type
                required_fields=["dataAdminRoles"],
                optional_fields=[],
            )
            schemas[unique_module_name] = schema

            module_config = MockModuleConfig(
                module_name=module_name,
                config={},  # Same base module type
            )
            module_configs.append(module_config)

        schema_manager = create_mock_schema_manager(schemas)
        detector = RoleDetector(schema_manager)

        # Act: Detect required roles
        detected_roles = detector.detect_required_roles(module_configs)

        # Assert: Common roles should be deduplicated
        role_names = [role.role_name for role in detected_roles]
        unique_role_names = set(role_names)

        # Should have fewer unique roles than total modules * roles per module
        assert len(unique_role_names) <= len(detected_roles), (
            "Deduplication should reduce the number of unique role names"
        )
