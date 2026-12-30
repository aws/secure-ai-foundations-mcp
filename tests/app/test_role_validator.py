# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Unit tests for RoleValidator component.
"""

from dataclasses import dataclass
from typing import Any

from app.engines.roles_dependency_handler import RoleValidator


@dataclass
class MockModuleConfig:
    """Mock module configuration for testing."""

    module_name: str
    config: dict[str, Any]


class TestRoleValidator:
    """Test suite for RoleValidator."""

    def setup_method(self):
        """Set up test fixtures."""
        self.validator = RoleValidator()

    # ========================================================================
    # Reference Extraction Tests
    # ========================================================================

    def test_extract_references_id_object_format(self):
        """Test extraction of ID-based references in object format."""
        module_configs = [
            MockModuleConfig(
                module_name="@aws-mdaa/datalake",
                config={"executionRole": {"id": "generated-role-id:glue-etl"}},
            )
        ]

        references = self.validator._extract_references(module_configs)

        assert len(references) == 1
        assert "generated-role-id:glue-etl" in references

    def test_extract_references_ssm_arn_format(self):
        """Test extraction of SSM-based ARN references."""
        module_configs = [
            MockModuleConfig(
                module_name="@aws-mdaa/crawler",
                config={"executionRoleArn": "ssm:/{{org}}/shared/generated-role/glue-etl/arn"},
            )
        ]

        references = self.validator._extract_references(module_configs)

        assert len(references) == 1
        assert "ssm:/{{org}}/shared/generated-role/glue-etl/arn" in references

    def test_extract_references_list_format(self):
        """Test extraction of role references in list format."""
        module_configs = [
            MockModuleConfig(
                module_name="@aws-mdaa/datalake",
                config={
                    "dataAdminRoles": [
                        "generated-role-id:data-admin",
                        "generated-role-id:data-user",
                    ]
                },
            )
        ]

        references = self.validator._extract_references(module_configs)

        assert len(references) == 2
        assert "generated-role-id:data-admin" in references
        assert "generated-role-id:data-user" in references

    def test_extract_references_nested_config(self):
        """Test extraction from deeply nested configuration."""
        module_configs = [
            MockModuleConfig(
                module_name="@aws-mdaa/sagemaker-domain",
                config={
                    "teams": [
                        {
                            "name": "team1",
                            "executionRole": {"id": "generated-role-id:team-execution"},
                        },
                        {
                            "name": "team2",
                            "executionRole": {"id": "generated-role-id:data-scientist"},
                        },
                    ]
                },
            )
        ]

        references = self.validator._extract_references(module_configs)

        assert len(references) == 2
        assert "generated-role-id:team-execution" in references
        assert "generated-role-id:data-scientist" in references

    def test_extract_references_multiple_modules(self):
        """Test extraction from multiple module configurations."""
        module_configs = [
            MockModuleConfig(
                module_name="@aws-mdaa/datalake",
                config={"executionRole": {"id": "generated-role-id:glue-etl"}},
            ),
            MockModuleConfig(
                module_name="@aws-mdaa/athena-workgroup",
                config={"athenaUserRoles": ["generated-role-id:data-user"]},
            ),
        ]

        references = self.validator._extract_references(module_configs)

        assert len(references) == 2
        assert "generated-role-id:glue-etl" in references
        assert "generated-role-id:data-user" in references

    def test_extract_references_no_roles(self):
        """Test extraction when no role references exist."""
        module_configs = [
            MockModuleConfig(
                module_name="@aws-mdaa/s3-bucket",
                config={"bucketName": "my-bucket", "encryption": "AES256"},
            )
        ]

        references = self.validator._extract_references(module_configs)

        assert len(references) == 0

    # ========================================================================
    # Role Name Extraction Tests
    # ========================================================================

    def test_extract_role_name_from_id_reference(self):
        """Test extracting role name from ID-based reference."""
        reference = "generated-role-id:data-admin"

        role_name = self.validator._extract_role_name(reference)

        assert role_name == "data-admin"

    def test_extract_role_name_from_ssm_arn_reference(self):
        """Test extracting role name from SSM ARN reference."""
        reference = "ssm:/{{org}}/shared/generated-role/glue-etl/arn"

        role_name = self.validator._extract_role_name(reference)

        assert role_name == "glue-etl"

    def test_extract_role_name_from_ssm_id_reference(self):
        """Test extracting role name from SSM ID reference."""
        reference = "ssm:/{{org}}/shared/generated-role/data-scientist/id"

        role_name = self.validator._extract_role_name(reference)

        assert role_name == "data-scientist"

    def test_extract_role_name_invalid_reference(self):
        """Test extracting role name from invalid reference."""
        reference = "invalid-reference"

        role_name = self.validator._extract_role_name(reference)

        assert role_name is None

    def test_extract_role_name_with_hyphens(self):
        """Test extracting role name with hyphens."""
        reference = "generated-role-id:agent-execution-role"

        role_name = self.validator._extract_role_name(reference)

        assert role_name == "agent-execution-role"

    # ========================================================================
    # Reference Pattern Validation Tests
    # ========================================================================

    def test_validate_reference_patterns_valid_id(self):
        """Test validation of valid ID-based references."""
        references = ["generated-role-id:data-admin", "generated-role-id:glue-etl"]

        errors = self.validator._validate_reference_patterns(references)

        assert len(errors) == 0

    def test_validate_reference_patterns_valid_ssm(self):
        """Test validation of valid SSM-based references."""
        references = [
            "ssm:/{{org}}/shared/generated-role/data-admin/arn",
            "ssm:/{{org}}/shared/generated-role/glue-etl/id",
        ]

        errors = self.validator._validate_reference_patterns(references)

        assert len(errors) == 0

    def test_validate_reference_patterns_missing_role_name(self):
        """Test validation of ID reference with missing role name."""
        references = ["generated-role-id:"]

        errors = self.validator._validate_reference_patterns(references)

        assert len(errors) == 1
        assert "missing role name" in errors[0]

    def test_validate_reference_patterns_invalid_characters(self):
        """Test validation of role name with invalid characters."""
        references = ["generated-role-id:data@admin"]

        errors = self.validator._validate_reference_patterns(references)

        assert len(errors) == 1
        assert "invalid characters" in errors[0]

    def test_validate_reference_patterns_missing_generated_role_path(self):
        """Test validation of SSM reference without generated-role path."""
        references = ["ssm:/{{org}}/shared/role/data-admin/arn"]

        errors = self.validator._validate_reference_patterns(references)

        assert len(errors) == 1
        assert "missing '/generated-role/'" in errors[0]

    def test_validate_reference_patterns_missing_attribute_suffix(self):
        """Test validation of SSM reference without attribute suffix."""
        references = ["ssm:/{{org}}/shared/generated-role/data-admin"]

        errors = self.validator._validate_reference_patterns(references)

        assert len(errors) == 1
        assert "missing attribute suffix" in errors[0]

    def test_validate_reference_patterns_unknown_pattern(self):
        """Test validation of unknown reference pattern."""
        references = ["custom-role-ref:data-admin"]

        errors = self.validator._validate_reference_patterns(references)

        assert len(errors) == 1
        assert "Unknown role reference pattern" in errors[0]

    # ========================================================================
    # Policy Security Validation Tests
    # ========================================================================

    def test_validate_policy_security_with_suppression(self):
        """Test policy with wildcard resources and proper suppression."""
        roles_yaml = {
            "generatePolicies": {
                "GlueJobPolicy": {
                    "policyDocument": {
                        "Statement": [{"Effect": "Allow", "Action": ["glue:*"], "Resource": "*"}]
                    },
                    "suppressions": [
                        {"id": "AwsSolutions-IAM5", "reason": "Glue jobs need broad permissions"}
                    ],
                }
            }
        }

        warnings = self.validator._validate_policy_security(roles_yaml)

        # Should still warn about overly permissive action even with suppression
        assert len(warnings) == 1
        assert "overly permissive action" in warnings[0]

    def test_validate_policy_security_without_suppression(self):
        """Test policy with wildcard resources without suppression."""
        roles_yaml = {
            "generatePolicies": {
                "DataAdminPolicy": {
                    "policyDocument": {
                        "Statement": [
                            {
                                "Effect": "Allow",
                                "Action": ["s3:GetObject"],
                                "Resource": "arn:aws:s3:::*/*",
                            }
                        ]
                    },
                    "suppressions": [],
                }
            }
        }

        warnings = self.validator._validate_policy_security(roles_yaml)

        assert len(warnings) == 1
        assert "wildcard resources" in warnings[0]
        assert "AwsSolutions-IAM5" in warnings[0]

    def test_validate_policy_security_privileged_wildcard_not_resolved_by_suppression(self):
        """A suppression must not silence a privileged-service wildcard warning.

        A cdk-nag suppression only silences the scanner at synth time; it must
        not wave through an account-wide grant on a privileged service
        (iam/sts/kms/secretsmanager/organizations/account/lambda) in this
        app's own re-check, no matter what suppression id is attached.
        """
        roles_yaml = {
            "generatePolicies": {
                "AdminLikePolicy": {
                    "policyDocument": {
                        "Statement": [
                            {
                                "Effect": "Allow",
                                "Action": ["secretsmanager:GetSecretValue"],
                                "Resource": "*",
                            }
                        ]
                    },
                    "suppressions": [
                        {"id": "AwsSolutions-IAM5", "reason": "Needed for the app to work"}
                    ],
                }
            }
        }

        warnings = self.validator._validate_policy_security(roles_yaml)

        assert len(warnings) == 1
        assert "privileged service" in warnings[0]
        assert "secretsmanager" in warnings[0]

    def test_validate_policy_security_overly_permissive_actions(self):
        """Test policy with overly permissive actions."""
        roles_yaml = {
            "generatePolicies": {
                "AdminPolicy": {
                    "policyDocument": {
                        "Statement": [
                            {
                                "Effect": "Allow",
                                "Action": "*",
                                "Resource": "arn:aws:s3:::my-bucket/*",
                            }
                        ]
                    },
                    "suppressions": [],
                }
            }
        }

        warnings = self.validator._validate_policy_security(roles_yaml)

        assert len(warnings) >= 1
        assert any("overly permissive action" in w for w in warnings)

    def test_validate_policy_security_service_wildcard_actions(self):
        """Test policy with service-level wildcard actions."""
        roles_yaml = {
            "generatePolicies": {
                "S3Policy": {
                    "policyDocument": {
                        "Statement": [
                            {
                                "Effect": "Allow",
                                "Action": "s3:*",
                                "Resource": "arn:aws:s3:::my-bucket/*",
                            }
                        ]
                    },
                    "suppressions": [],
                }
            }
        }

        warnings = self.validator._validate_policy_security(roles_yaml)

        assert len(warnings) >= 1
        assert any("overly permissive action" in w for w in warnings)

    def test_validate_policy_security_no_issues(self):
        """Test policy with specific resources and actions."""
        roles_yaml = {
            "generatePolicies": {
                "RestrictedPolicy": {
                    "policyDocument": {
                        "Statement": [
                            {
                                "Effect": "Allow",
                                "Action": ["s3:GetObject", "s3:PutObject"],
                                "Resource": "arn:aws:s3:::my-bucket/data/file.txt",
                            }
                        ]
                    },
                    "suppressions": [],
                }
            }
        }

        warnings = self.validator._validate_policy_security(roles_yaml)

        assert len(warnings) == 0

    # ========================================================================
    # Complete Validation Tests
    # ========================================================================

    def test_validate_all_references_have_definitions(self):
        """Test validation passes when all references have definitions."""
        module_configs = [
            MockModuleConfig(
                module_name="@aws-mdaa/datalake",
                config={
                    "executionRole": {"id": "generated-role-id:glue-etl"},
                    "dataAdminRoles": ["generated-role-id:data-admin"],
                },
            )
        ]

        roles_yaml = {
            "generatePolicies": {},
            "generateRoles": {
                "glue-etl": {"trustedPrincipal": "service:glue.amazonaws.com"},
                "data-admin": {"trustedPrincipal": "this_account"},
            },
        }

        result = self.validator.validate(module_configs, roles_yaml)

        assert result.is_valid
        assert len(result.errors) == 0

    def test_validate_missing_role_definition(self):
        """Test validation fails when role definition is missing."""
        module_configs = [
            MockModuleConfig(
                module_name="@aws-mdaa/datalake",
                config={"executionRole": {"id": "generated-role-id:glue-etl"}},
            )
        ]

        roles_yaml = {
            "generatePolicies": {},
            "generateRoles": {"data-admin": {"trustedPrincipal": "this_account"}},
        }

        result = self.validator.validate(module_configs, roles_yaml)

        assert not result.is_valid
        assert len(result.errors) == 1
        assert "undefined role 'glue-etl'" in result.errors[0]

    def test_validate_unused_role_definition_warning(self):
        """Test validation warns about unused role definitions."""
        module_configs = [
            MockModuleConfig(
                module_name="@aws-mdaa/datalake",
                config={"executionRole": {"id": "generated-role-id:glue-etl"}},
            )
        ]

        roles_yaml = {
            "generatePolicies": {},
            "generateRoles": {
                "glue-etl": {"trustedPrincipal": "service:glue.amazonaws.com"},
                "data-admin": {"trustedPrincipal": "this_account"},
                "unused-role": {"trustedPrincipal": "this_account"},
            },
        }

        result = self.validator.validate(module_configs, roles_yaml)

        assert result.is_valid
        assert len(result.warnings) >= 1
        assert any("unused-role" in w and "not referenced" in w for w in result.warnings)

    def test_validate_empty_generated_policies_warning(self):
        """A generated role with an empty generatedPolicies list is flagged."""
        module_configs = [
            MockModuleConfig(
                module_name="@aws-mdaa/datalake",
                config={"executionRole": {"id": "generated-role-id:glue-etl"}},
            )
        ]

        roles_yaml = {
            "generatePolicies": {},
            "generateRoles": {
                "glue-etl": {
                    "trustedPrincipal": "service:glue.amazonaws.com",
                    "generatedPolicies": [],
                }
            },
        }

        result = self.validator.validate(module_configs, roles_yaml)

        assert result.is_valid  # empty policies is a warning, not an error
        assert any("glue-etl" in w and "no permissions" in w for w in result.warnings)

    def test_validate_aws_managed_only_role_not_flagged(self):
        """A role with only awsManagedPolicies (no generatedPolicies) is legitimate."""
        module_configs = [
            MockModuleConfig(
                module_name="@aws-mdaa/datalake",
                config={"executionRole": {"id": "generated-role-id:glue-etl"}},
            )
        ]

        roles_yaml = {
            "generatePolicies": {},
            "generateRoles": {
                "glue-etl": {
                    "trustedPrincipal": "service:glue.amazonaws.com",
                    "awsManagedPolicies": ["service-role/AWSGlueServiceRole"],
                }
            },
        }

        result = self.validator.validate(module_configs, roles_yaml)

        assert not any("no permissions" in w for w in result.warnings)

    def test_validate_missing_generated_policies_warning(self):
        """A generated role missing generatedPolicies entirely is flagged."""
        module_configs = [
            MockModuleConfig(
                module_name="@aws-mdaa/datalake",
                config={"executionRole": {"id": "generated-role-id:glue-etl"}},
            )
        ]

        roles_yaml = {
            "generatePolicies": {},
            "generateRoles": {"glue-etl": {"trustedPrincipal": "service:glue.amazonaws.com"}},
        }

        result = self.validator.validate(module_configs, roles_yaml)

        assert any("glue-etl" in w and "no permissions" in w for w in result.warnings)

    def test_validate_populated_generated_policies_not_flagged(self):
        """A generated role with attached policies is NOT flagged for empty policies."""
        module_configs = [
            MockModuleConfig(
                module_name="@aws-mdaa/datalake",
                config={"executionRole": {"id": "generated-role-id:glue-etl"}},
            )
        ]

        roles_yaml = {
            "generatePolicies": {},
            "generateRoles": {
                "glue-etl": {
                    "trustedPrincipal": "service:glue.amazonaws.com",
                    "generatedPolicies": ["GlueEtlPolicy"],
                }
            },
        }

        result = self.validator.validate(module_configs, roles_yaml)

        assert not any("no generated policies" in w for w in result.warnings)

    def test_validate_malformed_reference_pattern(self):
        """Test validation fails with malformed reference patterns."""
        module_configs = [
            MockModuleConfig(
                module_name="@aws-mdaa/datalake",
                config={"executionRole": {"id": "generated-role-id:"}},
            )
        ]

        roles_yaml = {"generatePolicies": {}, "generateRoles": {}}

        result = self.validator.validate(module_configs, roles_yaml)

        assert not result.is_valid
        assert len(result.errors) >= 1
        assert any("missing role name" in e for e in result.errors)

    def test_validate_complete_configuration(self):
        """Test validation of complete valid configuration."""
        module_configs = [
            MockModuleConfig(
                module_name="@aws-mdaa/datalake",
                config={
                    "executionRole": {"id": "generated-role-id:glue-etl"},
                    "dataAdminRoles": ["generated-role-id:data-admin"],
                    "dataUserRoles": ["generated-role-id:data-user"],
                },
            ),
            MockModuleConfig(
                module_name="@aws-mdaa/athena-workgroup",
                config={"athenaUserRoles": ["generated-role-id:data-user"]},
            ),
        ]

        roles_yaml = {
            "generatePolicies": {
                "GlueJobPolicy": {
                    "policyDocument": {
                        "Statement": [{"Effect": "Allow", "Action": ["glue:*"], "Resource": "*"}]
                    },
                    "suppressions": [{"id": "AwsSolutions-IAM5", "reason": "Required for Glue"}],
                }
            },
            "generateRoles": {
                "glue-etl": {"trustedPrincipal": "service:glue.amazonaws.com"},
                "data-admin": {"trustedPrincipal": "this_account"},
                "data-user": {"trustedPrincipal": "this_account"},
            },
        }

        result = self.validator.validate(module_configs, roles_yaml)

        assert result.is_valid
        assert len(result.errors) == 0

    def test_validate_empty_configuration(self):
        """Test validation of empty configuration."""
        module_configs = []
        roles_yaml = {"generatePolicies": {}, "generateRoles": {}}

        result = self.validator.validate(module_configs, roles_yaml)

        assert result.is_valid
        assert len(result.errors) == 0
