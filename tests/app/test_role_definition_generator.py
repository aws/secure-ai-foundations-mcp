# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Unit tests for RoleDefinitionGenerator component.
"""

from unittest.mock import Mock

import pytest

from app.engines.llm_policy_generator import GeneratedPolicy, PolicyGenerationError
from app.engines.roles_dependency_handler import (
    RoleDefinitionGenerator,
    RoleGenerationError,
    RoleRequirement,
)


class TestRoleDefinitionGenerator:
    """Test suite for RoleDefinitionGenerator."""

    @pytest.fixture
    def mock_llm_generator(self):
        """Create mock LLM policy generator."""
        return Mock()

    @pytest.fixture
    def generator(self, mock_llm_generator):
        """Create RoleDefinitionGenerator instance."""
        return RoleDefinitionGenerator(mock_llm_generator)

    def test_init(self, generator):
        """Test initialization."""
        assert generator.llm_generator is not None
        assert generator.trust_principal_mapping is not None
        assert len(generator.trust_principal_mapping) > 0

    def test_build_trust_principal_mapping(self, generator):
        """Test trust principal mapping contains expected role types."""
        mapping = generator.trust_principal_mapping

        # Check common role types
        assert mapping["glue-etl"] == "service:glue.amazonaws.com"
        assert mapping["data-admin"] == "this_account"
        assert mapping["data-user"] == "this_account"
        assert mapping["data-scientist"] == "this_account"
        assert mapping["team-execution"] == "service:sagemaker.amazonaws.com"
        assert mapping["agent-execution-role"] == "service:bedrock.amazonaws.com"
        assert mapping["kb-execution-role"] == "service:bedrock.amazonaws.com"
        assert mapping["agent-lambda-role"] == "service:lambda.amazonaws.com"

    def test_get_aws_managed_policies(self, generator):
        """Test AWS managed policy retrieval."""
        # Only a scoped AWS service-role policy is hardcoded.
        assert generator._get_aws_managed_policies("glue-etl") == [
            "service-role/AWSGlueServiceRole"
        ]

        # Account-wide job-function and *FullAccess policies are not
        # attached; these roles rely on their generated/fallback policy instead.
        assert generator._get_aws_managed_policies("data-admin") == []
        assert generator._get_aws_managed_policies("team-execution") == []
        assert generator._get_aws_managed_policies("data-user") == []
        assert generator._get_aws_managed_policies("unknown-role") == []

    def test_get_role_suppressions(self, generator):
        """Test CDK NAG suppression retrieval."""
        # No role hardcodes an AWS-managed-policy attachment anymore, so none
        # carries an AwsSolutions-IAM4 suppression.
        assert generator._get_role_suppressions("data-admin") == []
        assert generator._get_role_suppressions("team-execution") == []
        assert generator._get_role_suppressions("data-user") == []
        assert generator._get_role_suppressions("glue-etl") == []

    def test_get_fallback_policy(self, generator):
        """Test fallback policy generation."""
        policy = generator._get_fallback_policy("test-role", ["s3", "glue"])

        # Check structure
        assert "policyDocument" in policy
        assert "Statement" in policy["policyDocument"]
        assert len(policy["policyDocument"]["Statement"]) == 1

        # explicit control-plane read allowlist, no wildcard verbs.
        statement = policy["policyDocument"]["Statement"][0]
        assert statement["Effect"] == "Allow"
        assert "s3:ListAllMyBuckets" in statement["Action"]
        assert "glue:GetDatabases" in statement["Action"]
        assert not any("*" in action for action in statement["Action"])
        assert statement["Resource"] == "*"

        # No automatic IAM5 suppression: synth must fail until reviewed.
        assert policy["suppressions"] == []
        assert policy["review_required"] is True
        assert policy["review_marker"]

    def test_get_fallback_policy_excludes_privileged_services(self, generator):
        """A privileged service gets no wildcard grant in the deterministic fallback."""
        policy = generator._get_fallback_policy("test-role", ["iam", "s3"])

        statement = policy["policyDocument"]["Statement"][0]
        assert not any(action.lower().startswith("iam:") for action in statement["Action"])
        assert "s3:ListAllMyBuckets" in statement["Action"]
        assert policy["excluded_services"] == ["iam"]

    def test_get_fallback_policy_all_privileged_returns_empty_placeholder(self, generator):
        """If every required service is privileged, return an empty, reviewable policy."""
        policy = generator._get_fallback_policy("test-role", ["iam", "kms"])

        assert policy["policyDocument"]["Statement"] == []
        assert policy["suppressions"] == []

    def test_generate_roles_yaml_success(self, generator, mock_llm_generator):
        """Test successful roles.yaml generation."""
        # Setup mock LLM generator
        mock_policy = GeneratedPolicy(
            policy_name="DataAdminPolicy",
            policy_document={
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Action": ["s3:GetObject"],
                        "Resource": "arn:aws:s3:::bucket/*",
                    }
                ]
            },
            suppressions=[],
            reasoning="Test policy",
        )
        mock_llm_generator.generate_policy.return_value = mock_policy

        # Create test requirements
        required_roles = [
            RoleRequirement(
                role_name="data-admin",
                required_by_module="@aws-mdaa/datalake",
                required_services=["s3", "glue"],
                field_name="dataAdminRoles",
                reference_type="id",
            )
        ]

        # Generate roles.yaml
        result = generator.generate_roles_yaml(required_roles)

        # Verify structure
        assert "generatePolicies" in result
        assert "generateRoles" in result

        # Verify policies
        assert "DataAdminPolicy" in result["generatePolicies"]

        # Verify roles
        assert "data-admin" in result["generateRoles"]
        role_def = result["generateRoles"]["data-admin"]
        assert role_def["trustedPrincipal"] == "this_account"
        assert "awsManagedPolicies" not in role_def
        assert "DataAdminPolicy" in role_def["generatedPolicies"]

    def test_generate_roles_yaml_with_llm_failure(self, generator, mock_llm_generator):
        """Test roles.yaml generation with LLM failure fallback."""
        # Setup mock LLM generator to fail
        mock_llm_generator.generate_policy.side_effect = PolicyGenerationError("LLM failed")

        # Create test requirements
        required_roles = [
            RoleRequirement(
                role_name="glue-etl",
                required_by_module="@aws-mdaa/crawler",
                required_services=["glue", "s3"],
                field_name="executionRoleArn",
                reference_type="arn",
            )
        ]

        # Generate roles.yaml (should use fallback)
        result = generator.generate_roles_yaml(required_roles)

        # Verify structure
        assert "generatePolicies" in result
        assert "generateRoles" in result

        # Verify fallback policy was created
        assert len(result["generatePolicies"]) == 1
        policy_name = list(result["generatePolicies"].keys())[0]
        policy = result["generatePolicies"][policy_name]

        # Check fallback policy structure
        assert "policyDocument" in policy
        assert policy["suppressions"] == []
        assert policy["review_required"] is True

        # Verify role
        assert "glue-etl" in result["generateRoles"]
        role_def = result["generateRoles"]["glue-etl"]
        assert role_def["trustedPrincipal"] == "service:glue.amazonaws.com"
        assert "service-role/AWSGlueServiceRole" in role_def["awsManagedPolicies"]

    def test_generate_roles_yaml_multiple_roles(self, generator, mock_llm_generator):
        """Test roles.yaml generation with multiple roles."""

        # Setup mock LLM generator
        def mock_generate_policy(request):
            return GeneratedPolicy(
                policy_name=f"{request.role_type.replace('-', '').title()}Policy",
                policy_document={
                    "Statement": [
                        {
                            "Effect": "Allow",
                            "Action": [f"{service}:*" for service in request.required_services],
                            "Resource": "*",
                        }
                    ]
                },
                suppressions=[],
                reasoning=f"Policy for {request.role_type}",
            )

        mock_llm_generator.generate_policy.side_effect = mock_generate_policy

        # Create test requirements with multiple roles
        required_roles = [
            RoleRequirement(
                role_name="data-admin",
                required_by_module="@aws-mdaa/datalake",
                required_services=["s3", "glue"],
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
                role_name="glue-etl",
                required_by_module="@aws-mdaa/crawler",
                required_services=["glue", "s3"],
                field_name="executionRoleArn",
                reference_type="arn",
            ),
        ]

        # Generate roles.yaml
        result = generator.generate_roles_yaml(required_roles)

        # Verify all roles are present
        assert len(result["generateRoles"]) == 3
        assert "data-admin" in result["generateRoles"]
        assert "data-user" in result["generateRoles"]
        assert "glue-etl" in result["generateRoles"]

        # Verify all policies are present
        assert len(result["generatePolicies"]) == 3

    def test_generate_roles_yaml_deduplicates_services(self, generator, mock_llm_generator):
        """Test that duplicate roles merge their required services."""
        # Setup mock LLM generator
        captured_requests = []

        def mock_generate_policy(request):
            captured_requests.append(request)
            return GeneratedPolicy(
                policy_name=f"{request.role_type.replace('-', '').title()}Policy",
                policy_document={"Statement": []},
                suppressions=[],
                reasoning="Test",
            )

        mock_llm_generator.generate_policy.side_effect = mock_generate_policy

        # Create requirements with same role from different modules
        required_roles = [
            RoleRequirement(
                role_name="data-admin",
                required_by_module="@aws-mdaa/datalake",
                required_services=["s3", "glue"],
                field_name="dataAdminRoles",
                reference_type="id",
            ),
            RoleRequirement(
                role_name="data-admin",
                required_by_module="@aws-mdaa/athena-workgroup",
                required_services=["athena", "s3"],
                field_name="dataAdminRoles",
                reference_type="id",
            ),
        ]

        # Generate roles.yaml
        result = generator.generate_roles_yaml(required_roles)

        # Verify only one role definition
        assert len(result["generateRoles"]) == 1
        assert "data-admin" in result["generateRoles"]

        # Verify services were merged
        assert len(captured_requests) == 1
        request = captured_requests[0]
        assert set(request.required_services) == {"s3", "glue", "athena"}

    def test_policy_links_via_explicit_id_not_name_substring(self, generator, mock_llm_generator):
        """(a) A policy whose name does NOT substring-match the role_type still links.

        Reproduces finding #8: the LLM picks a policy name like "DataLakeAdminPolicy"
        which does not contain the role needle "dataadmin" for role "data-admin".
        The explicit role->policy linkage must still attach it.
        """
        mock_policy = GeneratedPolicy(
            policy_name="DataLakeAdminPolicy",  # does NOT contain "dataadmin"
            policy_document={
                "Statement": [{"Effect": "Allow", "Action": ["s3:GetObject"], "Resource": "*"}]
            },
            suppressions=[],
            reasoning="Test policy",
            role_type="data-admin",
        )
        mock_llm_generator.generate_policy.return_value = mock_policy

        required_roles = [
            RoleRequirement(
                role_name="data-admin",
                required_by_module="@aws-mdaa/datalake",
                required_services=["s3", "glue"],
                field_name="dataAdminRoles",
                reference_type="id",
            )
        ]

        result = generator.generate_roles_yaml(required_roles)

        role_def = result["generateRoles"]["data-admin"]
        # Old substring logic would have left generatedPolicies empty here.
        assert "generatedPolicies" in role_def
        assert role_def["generatedPolicies"] == ["DataLakeAdminPolicy"]

    def test_every_role_ends_with_at_least_one_policy(self, generator, mock_llm_generator):
        """(b) Every generated role must end with >= 1 attached policy.

        Uses non-substring-matching policy names for all roles.
        """

        def mock_generate_policy(request):
            # Deliberately choose names that do not contain the role needle.
            name_map = {
                "data-admin": "LakeGuardianPolicy",
                "data-user": "AnalystAccessPolicy",
                "glue-etl": "PipelineRunnerPolicy",
            }
            return GeneratedPolicy(
                policy_name=name_map[request.role_type],
                policy_document={
                    "Statement": [{"Effect": "Allow", "Action": ["s3:GetObject"], "Resource": "*"}]
                },
                suppressions=[],
                reasoning="Test",
                role_type=request.role_type,
            )

        mock_llm_generator.generate_policy.side_effect = mock_generate_policy

        required_roles = [
            RoleRequirement("data-admin", "@aws-mdaa/datalake", ["s3"], "dataAdminRoles", "id"),
            RoleRequirement("data-user", "@aws-mdaa/datalake", ["glue"], "dataUserRoles", "id"),
            RoleRequirement("glue-etl", "@aws-mdaa/crawler", ["s3"], "executionRoleArn", "arn"),
        ]

        result = generator.generate_roles_yaml(required_roles)

        for role_type, role_def in result["generateRoles"].items():
            assert role_def.get("generatedPolicies"), (
                f"Role '{role_type}' has no attached generated policies"
            )
            assert len(role_def["generatedPolicies"]) >= 1

    def test_zero_policy_post_condition_raises(self, generator):
        """(c) The zero-policy post-condition fails loudly when a role gets none."""
        with pytest.raises(RoleGenerationError) as exc_info:
            # role "data-admin" present but absent from the role_policy_map
            generator._verify_role_policy_linkage(["data-admin"], {})

        assert "data-admin" in str(exc_info.value)

    def test_generate_roles_raises_on_missing_linkage(self, generator):
        """_generate_roles surfaces the post-condition when a role has no policy."""
        with pytest.raises(RoleGenerationError):
            generator._generate_roles(
                role_types=["data-admin"],
                policies={"SomeOtherPolicy": {}},
                role_policy_map={},  # data-admin unlinked
            )
