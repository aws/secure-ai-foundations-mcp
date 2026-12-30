# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Unit tests for RoleReferencePopulator component.

Tests role reference generation and module configuration population.
"""

from dataclasses import dataclass
from typing import Any

import pytest

from app.engines.roles_dependency_handler import RoleReferencePopulator, RoleRequirement

# ============================================================================
# Test Fixtures
# ============================================================================


@dataclass
class MockModuleConfig:
    """Mock module configuration for testing."""

    module_name: str
    config: dict[str, Any]


@pytest.fixture
def populator():
    """Create RoleReferencePopulator instance."""
    return RoleReferencePopulator()


@pytest.fixture
def sample_role_requirements():
    """Create sample role requirements."""
    return [
        RoleRequirement(
            role_name="data-admin",
            required_by_module="@aws-mdaa/datalake",
            required_services=["s3", "glue", "lakeformation"],
            field_name="dataAdminRoles",
            reference_type="id",
        ),
        RoleRequirement(
            role_name="glue-etl",
            required_by_module="@aws-mdaa/crawler",
            required_services=["glue", "s3", "logs"],
            field_name="executionRoleArn",
            reference_type="arn",
        ),
        RoleRequirement(
            role_name="data-scientist",
            required_by_module="@aws-mdaa/sagemaker-domain",
            required_services=["sagemaker", "s3"],
            field_name="executionRole",
            reference_type="id",
        ),
    ]


@pytest.fixture
def sample_module_configs():
    """Create sample module configurations."""
    return [
        MockModuleConfig(
            module_name="@aws-mdaa/datalake",
            config={"name": "my-datalake", "bucketName": "my-bucket"},
        ),
        MockModuleConfig(
            module_name="@aws-mdaa/crawler", config={"name": "my-crawler", "databaseName": "my-db"}
        ),
        MockModuleConfig(
            module_name="@aws-mdaa/sagemaker-domain", config={"domainName": "my-domain"}
        ),
    ]


# ============================================================================
# Test _is_list_field
# ============================================================================


def test_is_list_field_detects_list_patterns(populator):
    """Test that _is_list_field correctly identifies list field patterns."""
    # List fields
    assert populator._is_list_field("dataAdminRoles") is True
    assert populator._is_list_field("athenaUserRoles") is True
    assert populator._is_list_field("dataUserRoles") is True
    assert populator._is_list_field("roles") is True

    # Non-list fields
    assert populator._is_list_field("executionRole") is False
    assert populator._is_list_field("executionRoleArn") is False
    assert populator._is_list_field("role") is False
    assert populator._is_list_field("iamRole") is False


def test_is_list_field_partial_matches(populator):
    """Test that _is_list_field matches exact patterns within field names."""
    # Should match if exact pattern is contained in field name
    assert populator._is_list_field("dataAdminRoles") is True
    assert populator._is_list_field("athenaUserRoles") is True
    assert populator._is_list_field("roles") is True

    # Should not match if pattern is not exact (case-sensitive)
    assert (
        populator._is_list_field("myDataAdminRoles") is False
    )  # "dataAdminRoles" not in "myDataAdminRoles"
    assert populator._is_list_field("executionRole") is False
    assert populator._is_list_field("iamRole") is False


# ============================================================================
# Test _generate_reference
# ============================================================================


def test_generate_reference_same_domain_id_single(populator):
    """Test same-domain ID reference generation for single field."""
    role_req = RoleRequirement(
        role_name="data-admin",
        required_by_module="@aws-mdaa/datalake",
        required_services=["s3"],
        field_name="executionRole",
        reference_type="id",
    )

    reference = populator._generate_reference(
        role_req, organization="my-org", domain="shared", module_name="@aws-mdaa/datalake"
    )

    assert reference == {"id": "generated-role-id:data-admin"}


def test_generate_reference_same_domain_id_list(populator):
    """Test same-domain ID reference generation for list field."""
    role_req = RoleRequirement(
        role_name="data-admin",
        required_by_module="@aws-mdaa/datalake",
        required_services=["s3"],
        field_name="dataAdminRoles",
        reference_type="id",
    )

    reference = populator._generate_reference(
        role_req, organization="my-org", domain="shared", module_name="@aws-mdaa/datalake"
    )

    assert reference == ["generated-role-id:data-admin"]


def test_generate_reference_same_domain_arn(populator):
    """Test same-domain ARN reference generation."""
    role_req = RoleRequirement(
        role_name="glue-etl",
        required_by_module="@aws-mdaa/crawler",
        required_services=["glue"],
        field_name="executionRoleArn",
        reference_type="arn",
    )

    reference = populator._generate_reference(
        role_req, organization="my-org", domain="shared", module_name="@aws-mdaa/crawler"
    )

    assert reference == "ssm:/{{my-org}}/shared/generated-role/glue-etl/arn"


def test_generate_reference_with_different_organizations(populator):
    """Test reference generation with different organization names."""
    role_req = RoleRequirement(
        role_name="data-admin",
        required_by_module="@aws-mdaa/datalake",
        required_services=["s3"],
        field_name="executionRoleArn",
        reference_type="arn",
    )

    # Test with different org names
    ref1 = populator._generate_reference(role_req, "org-alpha", "shared", "@aws-mdaa/datalake")
    ref2 = populator._generate_reference(role_req, "org-beta", "shared", "@aws-mdaa/datalake")

    assert ref1 == "ssm:/{{org-alpha}}/shared/generated-role/data-admin/arn"
    assert ref2 == "ssm:/{{org-beta}}/shared/generated-role/data-admin/arn"


def test_generate_reference_with_different_domains(populator):
    """Test reference generation with different domain names."""
    role_req = RoleRequirement(
        role_name="data-admin",
        required_by_module="@aws-mdaa/datalake",
        required_services=["s3"],
        field_name="executionRoleArn",
        reference_type="arn",
    )

    # Test with different domains
    ref1 = populator._generate_reference(role_req, "my-org", "shared", "@aws-mdaa/datalake")
    ref2 = populator._generate_reference(role_req, "my-org", "analytics", "@aws-mdaa/datalake")

    assert ref1 == "ssm:/{{my-org}}/shared/generated-role/data-admin/arn"
    assert ref2 == "ssm:/{{my-org}}/analytics/generated-role/data-admin/arn"


# ============================================================================
# Test _set_field_value
# ============================================================================


def test_set_field_value_simple_field(populator):
    """Test setting a simple field value."""
    config = {"name": "test"}

    populator._set_field_value(config, "executionRole", {"id": "role-123"})

    assert config["executionRole"] == {"id": "role-123"}


def test_set_field_value_nested_field(populator):
    """Test setting a nested field value with dot notation."""
    config = {"name": "test"}

    populator._set_field_value(config, "security.role", {"id": "role-123"})

    assert config["security"]["role"] == {"id": "role-123"}


def test_set_field_value_deeply_nested_field(populator):
    """Test setting a deeply nested field value."""
    config = {}

    populator._set_field_value(config, "a.b.c.d", "value")

    assert config["a"]["b"]["c"]["d"] == "value"


def test_set_field_value_existing_nested_structure(populator):
    """Test setting a field in existing nested structure."""
    config = {"security": {"encryption": "enabled"}}

    populator._set_field_value(config, "security.role", {"id": "role-123"})

    assert config["security"]["role"] == {"id": "role-123"}
    assert config["security"]["encryption"] == "enabled"


def test_set_field_value_overwrites_existing(populator):
    """Test that setting a field overwrites existing value."""
    config = {"executionRole": "old-value"}

    populator._set_field_value(config, "executionRole", {"id": "new-value"})

    assert config["executionRole"] == {"id": "new-value"}


# ============================================================================
# Test _populate_module_config
# ============================================================================


def test_populate_module_config_single_role(populator):
    """Test populating a module config with a single role."""
    module_config = MockModuleConfig(module_name="@aws-mdaa/crawler", config={"name": "my-crawler"})

    roles = [
        RoleRequirement(
            role_name="glue-etl",
            required_by_module="@aws-mdaa/crawler",
            required_services=["glue"],
            field_name="executionRoleArn",
            reference_type="arn",
        )
    ]

    updated = populator._populate_module_config(
        module_config, roles, organization="my-org", domain="shared"
    )

    assert updated.config["name"] == "my-crawler"
    assert (
        updated.config["executionRoleArn"] == "ssm:/{{my-org}}/shared/generated-role/glue-etl/arn"
    )


def test_populate_module_config_multiple_roles(populator):
    """Test populating a module config with multiple roles."""
    module_config = MockModuleConfig(
        module_name="@aws-mdaa/datalake", config={"name": "my-datalake"}
    )

    roles = [
        RoleRequirement(
            role_name="data-admin",
            required_by_module="@aws-mdaa/datalake",
            required_services=["s3"],
            field_name="dataAdminRoles",
            reference_type="id",
        ),
        RoleRequirement(
            role_name="glue-etl",
            required_by_module="@aws-mdaa/datalake",
            required_services=["glue"],
            field_name="executionRoleArn",
            reference_type="arn",
        ),
    ]

    updated = populator._populate_module_config(
        module_config, roles, organization="my-org", domain="shared"
    )

    assert updated.config["name"] == "my-datalake"
    assert updated.config["dataAdminRoles"] == ["generated-role-id:data-admin"]
    assert (
        updated.config["executionRoleArn"] == "ssm:/{{my-org}}/shared/generated-role/glue-etl/arn"
    )


def test_populate_module_config_no_field_name(populator):
    """Test that roles without field_name are skipped."""
    module_config = MockModuleConfig(
        module_name="@aws-mdaa/datalake", config={"name": "my-datalake"}
    )

    roles = [
        RoleRequirement(
            role_name="data-admin",
            required_by_module="@aws-mdaa/datalake",
            required_services=["s3"],
            field_name=None,  # No field name
            reference_type="id",
        )
    ]

    updated = populator._populate_module_config(
        module_config, roles, organization="my-org", domain="shared"
    )

    # Config should be unchanged except for being a copy
    assert updated.config == {"name": "my-datalake"}


def test_populate_module_config_preserves_original(populator):
    """Test that populating doesn't modify the original config."""
    original_config = {"name": "my-crawler"}
    module_config = MockModuleConfig(module_name="@aws-mdaa/crawler", config=original_config)

    roles = [
        RoleRequirement(
            role_name="glue-etl",
            required_by_module="@aws-mdaa/crawler",
            required_services=["glue"],
            field_name="executionRoleArn",
            reference_type="arn",
        )
    ]

    updated = populator._populate_module_config(
        module_config, roles, organization="my-org", domain="shared"
    )

    # Original should be unchanged
    assert "executionRoleArn" not in original_config
    # Updated should have the new field
    assert "executionRoleArn" in updated.config


# ============================================================================
# Test populate_references
# ============================================================================


def test_populate_references_multiple_modules(
    populator, sample_module_configs, sample_role_requirements
):
    """Test populating references across multiple modules."""
    updated_configs = populator.populate_references(
        sample_module_configs, sample_role_requirements, organization="my-org", domain="shared"
    )

    assert len(updated_configs) == 3

    # Check datalake config
    datalake = next(c for c in updated_configs if c.module_name == "@aws-mdaa/datalake")
    assert datalake.config["dataAdminRoles"] == ["generated-role-id:data-admin"]

    # Check crawler config
    crawler = next(c for c in updated_configs if c.module_name == "@aws-mdaa/crawler")
    assert (
        crawler.config["executionRoleArn"] == "ssm:/{{my-org}}/shared/generated-role/glue-etl/arn"
    )

    # Check sagemaker config
    sagemaker = next(c for c in updated_configs if c.module_name == "@aws-mdaa/sagemaker-domain")
    assert sagemaker.config["executionRole"] == {"id": "generated-role-id:data-scientist"}


def test_populate_references_module_without_roles(populator):
    """Test that modules without role requirements are unchanged."""
    module_configs = [
        MockModuleConfig(module_name="@aws-mdaa/datalake", config={"name": "my-datalake"}),
        MockModuleConfig(module_name="@aws-mdaa/other-module", config={"name": "other"}),
    ]

    role_requirements = [
        RoleRequirement(
            role_name="data-admin",
            required_by_module="@aws-mdaa/datalake",
            required_services=["s3"],
            field_name="dataAdminRoles",
            reference_type="id",
        )
    ]

    updated_configs = populator.populate_references(
        module_configs, role_requirements, organization="my-org", domain="shared"
    )

    # Other module should be unchanged
    other = next(c for c in updated_configs if c.module_name == "@aws-mdaa/other-module")
    assert other.config == {"name": "other"}


def test_populate_references_empty_inputs(populator):
    """Test populate_references with empty inputs."""
    # Empty module configs
    result = populator.populate_references([], [], "my-org", "shared")
    assert result == []

    # Empty role requirements
    module_configs = [
        MockModuleConfig(module_name="@aws-mdaa/datalake", config={"name": "my-datalake"})
    ]
    result = populator.populate_references(module_configs, [], "my-org", "shared")
    assert len(result) == 1
    assert result[0].config == {"name": "my-datalake"}


def test_populate_references_preserves_module_order(populator):
    """Test that populate_references preserves module order."""
    module_configs = [
        MockModuleConfig(module_name="module-a", config={}),
        MockModuleConfig(module_name="module-b", config={}),
        MockModuleConfig(module_name="module-c", config={}),
    ]

    updated = populator.populate_references(module_configs, [], "my-org", "shared")

    assert [c.module_name for c in updated] == ["module-a", "module-b", "module-c"]


# ============================================================================
# Integration Tests
# ============================================================================


def test_end_to_end_reference_population(populator):
    """Test complete end-to-end reference population workflow."""
    # Setup: Create realistic module configs and role requirements
    module_configs = [
        MockModuleConfig(
            module_name="@aws-mdaa/datalake",
            config={
                "name": "production-datalake",
                "bucketName": "prod-data-bucket",
                "encryption": "enabled",
            },
        ),
        MockModuleConfig(
            module_name="@aws-mdaa/athena-workgroup",
            config={"workgroupName": "analytics-workgroup"},
        ),
    ]

    role_requirements = [
        RoleRequirement(
            role_name="data-admin",
            required_by_module="@aws-mdaa/datalake",
            required_services=["s3", "glue", "lakeformation"],
            field_name="dataAdminRoles",
            reference_type="id",
        ),
        RoleRequirement(
            role_name="data-user",
            required_by_module="@aws-mdaa/datalake",
            required_services=["glue", "athena"],
            field_name="dataUserRoles",
            reference_type="id",
        ),
        RoleRequirement(
            role_name="data-admin",
            required_by_module="@aws-mdaa/athena-workgroup",
            required_services=["athena", "s3"],
            field_name="athenaUserRoles",
            reference_type="id",
        ),
    ]

    # Execute
    updated_configs = populator.populate_references(
        module_configs, role_requirements, organization="acme-corp", domain="analytics"
    )

    # Verify datalake config
    datalake = next(c for c in updated_configs if c.module_name == "@aws-mdaa/datalake")
    assert datalake.config["name"] == "production-datalake"
    assert datalake.config["bucketName"] == "prod-data-bucket"
    assert datalake.config["encryption"] == "enabled"
    assert datalake.config["dataAdminRoles"] == ["generated-role-id:data-admin"]
    assert datalake.config["dataUserRoles"] == ["generated-role-id:data-user"]

    # Verify athena config
    athena = next(c for c in updated_configs if c.module_name == "@aws-mdaa/athena-workgroup")
    assert athena.config["workgroupName"] == "analytics-workgroup"
    assert athena.config["athenaUserRoles"] == ["generated-role-id:data-admin"]


# ============================================================================
# Shared roles populate references in EVERY module that needs them
# ============================================================================
from dataclasses import dataclass as _dataclass  # noqa: E402

from app.engines.roles_dependency_handler import RoleDetector  # noqa: E402


@_dataclass
class _MockSchema:
    module_name: str
    required_fields: list
    optional_fields: list


class _MockSchemaManager:
    def __init__(self, schemas):
        self._schemas = schemas

    def get_schema(self, module_name):
        return self._schemas.get(module_name)


def test_shared_role_populated_in_both_modules(populator):
    """A role name shared by two modules is filled in BOTH modules' configs.

    Before the fix, detect_required_roles deduplicated by role name and kept only
    the first module in required_by_module, so the second module received no
    references. This exercises detect + populate end-to-end.
    """
    schemas = {
        "@aws-mdaa/datalake": _MockSchema(
            module_name="@aws-mdaa/datalake",
            # glueEtlRole gives the datalake-only glue-etl spec its own field, so it
            # does not fall back onto dataAdminRoles (a separate fallback quirk).
            required_fields=["dataAdminRoles", "dataUserRoles", "glueEtlRole"],
            optional_fields=[],
        ),
        "@aws-mdaa/athena-workgroup": _MockSchema(
            module_name="@aws-mdaa/athena-workgroup",
            required_fields=["dataAdminRoles", "dataUserRoles"],
            optional_fields=[],
        ),
    }
    detector = RoleDetector(_MockSchemaManager(schemas))

    module_configs = [
        MockModuleConfig(module_name="@aws-mdaa/datalake", config={"name": "dl"}),
        MockModuleConfig(module_name="@aws-mdaa/athena-workgroup", config={"name": "wg"}),
    ]

    required_roles = detector.detect_required_roles(module_configs)
    updated = populator.populate_references(
        module_configs, required_roles, organization="acme", domain="shared"
    )

    datalake = next(c for c in updated if c.module_name == "@aws-mdaa/datalake")
    athena = next(c for c in updated if c.module_name == "@aws-mdaa/athena-workgroup")

    # BOTH modules must have populated (non-placeholder) role references.
    assert datalake.config.get("dataAdminRoles") == ["generated-role-id:data-admin"]
    assert datalake.config.get("dataUserRoles") == ["generated-role-id:data-user"]
    assert athena.config.get("dataAdminRoles") == ["generated-role-id:data-admin"]
    assert athena.config.get("dataUserRoles") == ["generated-role-id:data-user"]
