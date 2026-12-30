# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Tests for LLMPolicyGenerator

Tests the LLM-based policy generator's ability to:
- Generate IAM policies using mocked LLM client
- Build prompts with different role types
- Parse LLM responses (valid JSON, markdown code blocks, malformed JSON)
- Validate generated policy structure
- Handle fallback behavior on LLM failure
"""

import json
from unittest.mock import Mock

import pytest

from app.engines.llm_policy_generator import (
    GeneratedPolicy,
    LLMPolicyGenerator,
    PolicyGenerationError,
    PolicyGenerationRequest,
)


class TestLLMPolicyGenerator:
    """Test suite for LLMPolicyGenerator"""

    @pytest.fixture(autouse=True)
    def _guardrail_optional(self, monkeypatch):
        """These tests exercise policy-generation logic against a mocked
        Bedrock client, not guardrail enforcement, so opt out of the
        (secure-by-default) requirement that a guardrail id be configured."""
        monkeypatch.setenv("MDAA_GUARDRAIL_OPTIONAL", "true")

    @pytest.fixture(autouse=True)
    def _default_policy_cache_dir(self, monkeypatch, tmp_path):
        """The default policy cache dir is now an absolute, per-user
        path rather than cwd-relative. Route it under tmp_path by default so
        tests that build an LLMPolicyGenerator without an explicit cache_dir
        don't write into the real $HOME. Tests that specifically cover the
        default-path behavior override this via their own monkeypatch call,
        which takes effect within the same test."""
        monkeypatch.setenv("MDAA_POLICY_CACHE_DIR", str(tmp_path / "default_policy_cache"))

    @pytest.fixture
    def mock_llm_client(self):
        """Create a mock Anthropic client"""
        client = Mock()
        return client

    @pytest.fixture
    def sample_configs_path(self, tmp_path):
        """Create temporary sample configs directory with test data"""
        # Create directory structure
        basic_datalake = tmp_path / "basic_datalake"
        basic_datalake.mkdir(parents=True)

        # Create sample roles.yaml for basic_datalake
        roles_yaml = {
            "generatePolicies": {
                "DataAdminPolicy": {
                    "policyDocument": {
                        "Statement": [
                            {"Effect": "Allow", "Action": ["s3:*", "glue:*"], "Resource": "*"}
                        ]
                    },
                    "suppressions": [
                        {"id": "AwsSolutions-IAM5", "reason": "Data admin needs broad access"}
                    ],
                },
                "GlueJobPolicy": {
                    "policyDocument": {
                        "Statement": [
                            {
                                "Effect": "Allow",
                                "Action": ["logs:CreateLogGroup"],
                                "Resource": "arn:aws:logs:*:*:/aws-glue/*",
                            }
                        ]
                    },
                    "suppressions": [],
                },
            },
            "generateRoles": {
                "data-admin": {
                    "trustedPrincipal": "this_account",
                    "generatedPolicies": ["DataAdminPolicy"],
                },
                "glue-etl": {
                    "trustedPrincipal": "service:glue.amazonaws.com",
                    "awsManagedPolicies": ["service-role/AWSGlueServiceRole"],
                    "generatedPolicies": ["GlueJobPolicy"],
                },
            },
        }

        import yaml

        with open(basic_datalake / "roles.yaml", "w") as f:
            yaml.dump(roles_yaml, f)

        return str(tmp_path)

    @pytest.fixture
    def generator(self, mock_llm_client, sample_configs_path, tmp_path):
        """Create LLMPolicyGenerator instance"""
        # Use a test-specific cache directory
        cache_dir = tmp_path / "test_cache"
        return LLMPolicyGenerator(
            llm_client=mock_llm_client,
            sample_configs_path=sample_configs_path,
            model="claude-3-5-sonnet-20241022",
            cache_dir=str(cache_dir),
        )

    # ========================================================================
    # Test: Policy Generation with Mocked LLM Client
    # ========================================================================

    def test_generate_policy_success(self, generator, mock_llm_client):
        """Test successful policy generation with mocked LLM"""
        # Mock LLM response
        llm_response = {
            "policy_name": "TestRolePolicy",
            "policy_document": {
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Action": ["s3:GetObject"],
                        "Resource": "arn:aws:s3:::bucket/*",
                    }
                ]
            },
            "suppressions": [
                {"id": "AwsSolutions-IAM5", "reason": "Wildcard needed for bucket objects"}
            ],
            "reasoning": "Policy grants read access to S3 bucket",
        }

        # Mock Bedrock response structure
        bedrock_response = {"content": [{"text": json.dumps(llm_response)}]}

        mock_body = Mock()
        mock_body.read.return_value = json.dumps(bedrock_response).encode()
        mock_response = {"body": mock_body}
        mock_llm_client.invoke_model.return_value = mock_response

        # Create request
        request = PolicyGenerationRequest(
            role_type="test-role",
            required_services=["s3"],
            trust_principal="this_account",
            context="Test role for unit testing",
        )

        # Generate policy
        policy = generator.generate_policy(request)

        # Assertions
        assert policy.policy_name == "TestRolePolicy"
        assert len(policy.policy_document["Statement"]) == 1
        assert policy.policy_document["Statement"][0]["Effect"] == "Allow"
        assert len(policy.suppressions) == 1
        assert policy.reasoning == "Policy grants read access to S3 bucket"

        # Verify LLM was called
        mock_llm_client.invoke_model.assert_called_once()

    def test_generate_policy_with_multiple_services(self, generator, mock_llm_client):
        """Test policy generation with multiple required services"""
        llm_response = {
            "policy_name": "MultiServicePolicy",
            "policy_document": {
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Action": ["s3:GetObject", "glue:GetTable", "athena:StartQueryExecution"],
                        "Resource": "arn:aws:athena:us-east-1:123456789012:workgroup/primary",
                    }
                ]
            },
            "suppressions": [],
            "reasoning": "Multi-service access policy",
        }

        # Mock Bedrock response structure
        bedrock_response = {"content": [{"text": json.dumps(llm_response)}]}

        mock_body = Mock()
        mock_body.read.return_value = json.dumps(bedrock_response).encode()
        mock_response = {"body": mock_body}
        mock_llm_client.invoke_model.return_value = mock_response

        request = PolicyGenerationRequest(
            role_type="data-user",
            required_services=["s3", "glue", "athena"],
            trust_principal="this_account",
            context="Data user role",
        )

        policy = generator.generate_policy(request)

        assert policy.policy_name == "MultiServicePolicy"
        assert len(policy.policy_document["Statement"]) == 1

    # ========================================================================
    # Test: Prompt Building with Different Role Types
    # ========================================================================

    def test_build_prompt_with_known_role_type(self, generator):
        """Test prompt building for role type with few-shot example"""
        request = PolicyGenerationRequest(
            role_type="data-admin",
            required_services=["s3", "glue"],
            trust_principal="this_account",
            context="Admin role for data lake",
        )

        prompt = generator._build_prompt(request)

        # Verify prompt contains key elements
        assert "data-admin" in prompt
        assert "s3" in prompt
        assert "glue" in prompt
        assert "this_account" in prompt
        assert "Admin role for data lake" in prompt
        assert "EXAMPLE" in prompt  # Should include few-shot example
        assert "DataAdminPolicy" in prompt  # From loaded example

    def test_build_prompt_with_unknown_role_type(self, generator):
        """Test prompt building for role type without few-shot example"""
        request = PolicyGenerationRequest(
            role_type="custom-role",
            required_services=["dynamodb"],
            trust_principal="service:lambda.amazonaws.com",
            context="Custom Lambda execution role",
        )

        prompt = generator._build_prompt(request)

        # Verify prompt contains key elements
        assert "custom-role" in prompt
        assert "dynamodb" in prompt
        assert "service:lambda.amazonaws.com" in prompt
        assert "Custom Lambda execution role" in prompt
        # Should not include EXAMPLE section for unknown role type
        assert prompt.count("EXAMPLE") == 0 or "DataAdminPolicy" not in prompt

    def test_build_prompt_includes_security_requirements(self, generator):
        """Test that prompt includes security best practices"""
        request = PolicyGenerationRequest(
            role_type="test-role",
            required_services=["s3"],
            trust_principal="this_account",
            context="Test",
        )

        prompt = generator._build_prompt(request)

        # Verify security requirements are mentioned
        assert "least-privilege" in prompt.lower() or "least privilege" in prompt.lower()
        assert "CDK NAG" in prompt or "suppressions" in prompt
        assert "OUTPUT FORMAT" in prompt

    # ========================================================================
    # Test: LLM Response Parsing
    # ========================================================================

    def test_parse_llm_response_valid_json(self, generator):
        """Test parsing valid JSON response"""
        response = json.dumps(
            {
                "policy_name": "ValidPolicy",
                "policy_document": {
                    "Statement": [{"Effect": "Allow", "Action": ["s3:GetObject"], "Resource": "*"}]
                },
                "suppressions": [],
                "reasoning": "Test policy",
            }
        )

        policy = generator._parse_llm_response(response, "test-role")

        assert policy.policy_name == "ValidPolicy"
        assert policy.policy_document["Statement"][0]["Effect"] == "Allow"
        assert policy.reasoning == "Test policy"

    def test_parse_llm_response_markdown_code_block(self, generator):
        """Test parsing JSON wrapped in markdown code block"""
        response = """
Here's the policy:

```json
{
    "policy_name": "MarkdownPolicy",
    "policy_document": {
        "Statement": [
            {
                "Effect": "Allow",
                "Action": ["s3:ListBucket"],
                "Resource": "arn:aws:s3:::bucket"
            }
        ]
    },
    "suppressions": [],
    "reasoning": "Markdown wrapped policy"
}
```

This policy provides list access.
"""

        policy = generator._parse_llm_response(response, "test-role")

        assert policy.policy_name == "MarkdownPolicy"
        assert policy.policy_document["Statement"][0]["Action"] == ["s3:ListBucket"]
        assert policy.reasoning == "Markdown wrapped policy"

    def test_parse_llm_response_missing_policy_name(self, generator):
        """Test parsing response with missing policy_name (should generate default)"""
        response = json.dumps(
            {
                "policy_document": {
                    "Statement": [{"Effect": "Allow", "Action": ["s3:GetObject"], "Resource": "*"}]
                },
                "suppressions": [],
                "reasoning": "Test",
            }
        )

        policy = generator._parse_llm_response(response, "my-test-role")

        # Should generate policy name from role type
        assert policy.policy_name == "MyTestRolePolicy"
        assert policy.policy_document is not None

    def test_parse_llm_response_malformed_json(self, generator):
        """Test parsing malformed JSON raises error"""
        response = "This is not valid JSON { incomplete"

        with pytest.raises(PolicyGenerationError) as exc_info:
            generator._parse_llm_response(response, "test-role")

        assert "Invalid JSON" in str(exc_info.value) or "Could not extract JSON" in str(
            exc_info.value
        )

    def test_parse_llm_response_missing_policy_document(self, generator):
        """Test parsing response without policy_document raises error"""
        response = json.dumps(
            {"policy_name": "InvalidPolicy", "suppressions": [], "reasoning": "Missing document"}
        )

        with pytest.raises(PolicyGenerationError) as exc_info:
            generator._parse_llm_response(response, "test-role")

        assert "policy_document" in str(exc_info.value)

    # ========================================================================
    # Test: Policy Validation
    # ========================================================================

    def test_validate_generated_policy_valid(self, generator):
        """Test validation of valid policy"""
        policy = GeneratedPolicy(
            policy_name="ValidPolicy",
            policy_document={
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Action": ["s3:GetObject"],
                        "Resource": "arn:aws:s3:::bucket/*",
                    }
                ]
            },
            suppressions=[{"id": "AwsSolutions-IAM5", "reason": "Wildcard needed"}],
            reasoning="Test policy",
        )

        errors = generator._validate_generated_policy(policy)

        assert len(errors) == 0

    def test_validate_generated_policy_missing_statement(self, generator):
        """Test validation fails when Statement is missing"""
        policy = GeneratedPolicy(
            policy_name="InvalidPolicy", policy_document={}, suppressions=[], reasoning="Test"
        )

        errors = generator._validate_generated_policy(policy)

        assert len(errors) > 0
        assert any("Statement" in error for error in errors)

    def test_validate_generated_policy_empty_statement(self, generator):
        """Test validation fails when Statement is empty"""
        policy = GeneratedPolicy(
            policy_name="InvalidPolicy",
            policy_document={"Statement": []},
            suppressions=[],
            reasoning="Test",
        )

        errors = generator._validate_generated_policy(policy)

        assert len(errors) > 0
        assert any("at least one statement" in error for error in errors)

    def test_validate_generated_policy_invalid_effect(self, generator):
        """Test validation fails with invalid Effect"""
        policy = GeneratedPolicy(
            policy_name="InvalidPolicy",
            policy_document={
                "Statement": [{"Effect": "Maybe", "Action": ["s3:GetObject"], "Resource": "*"}]
            },
            suppressions=[],
            reasoning="Test",
        )

        errors = generator._validate_generated_policy(policy)

        assert len(errors) > 0
        assert any("invalid Effect" in error for error in errors)

    def test_validate_generated_policy_missing_action(self, generator):
        """Test validation fails when Action is missing"""
        policy = GeneratedPolicy(
            policy_name="InvalidPolicy",
            policy_document={"Statement": [{"Effect": "Allow", "Resource": "*"}]},
            suppressions=[],
            reasoning="Test",
        )

        errors = generator._validate_generated_policy(policy)

        assert len(errors) > 0
        assert any("Action" in error for error in errors)

    def test_validate_generated_policy_missing_resource(self, generator):
        """Test validation fails when Resource is missing"""
        policy = GeneratedPolicy(
            policy_name="InvalidPolicy",
            policy_document={"Statement": [{"Effect": "Allow", "Action": ["s3:GetObject"]}]},
            suppressions=[],
            reasoning="Test",
        )

        errors = generator._validate_generated_policy(policy)

        assert len(errors) > 0
        assert any("Resource" in error for error in errors)

    def test_validate_generated_policy_invalid_suppressions(self, generator):
        """Test validation fails with invalid suppressions structure"""
        policy = GeneratedPolicy(
            policy_name="InvalidPolicy",
            policy_document={
                "Statement": [{"Effect": "Allow", "Action": ["s3:GetObject"], "Resource": "*"}]
            },
            suppressions=[{"id": "AwsSolutions-IAM5"}],  # Missing 'reason'
            reasoning="Test",
        )

        errors = generator._validate_generated_policy(policy)

        assert len(errors) > 0
        assert any("reason" in error.lower() for error in errors)

    # ========================================================================
    # Test: Fallback Behavior on LLM Failure
    # ========================================================================

    def test_generate_policy_llm_api_failure(self, generator, mock_llm_client):
        """Test that LLM API failure raises PolicyGenerationError"""
        # Mock LLM to raise exception
        mock_llm_client.messages.create.side_effect = Exception("API Error")

        request = PolicyGenerationRequest(
            role_type="test-role",
            required_services=["s3"],
            trust_principal="this_account",
            context="Test",
        )

        with pytest.raises(PolicyGenerationError) as exc_info:
            generator.generate_policy(request)

        assert "unavailable" in str(exc_info.value) or "failed" in str(exc_info.value)

    def test_generate_policy_validation_failure(self, generator, mock_llm_client):
        """Test that validation failure raises PolicyGenerationError"""
        # Mock LLM to return invalid policy
        llm_response = {
            "policy_name": "InvalidPolicy",
            "policy_document": {"Statement": []},  # Empty statement - invalid
            "suppressions": [],
            "reasoning": "Test",
        }

        # Mock Bedrock response structure
        bedrock_response = {"content": [{"text": json.dumps(llm_response)}]}

        mock_body = Mock()
        mock_body.read.return_value = json.dumps(bedrock_response).encode()
        mock_response = {"body": mock_body}
        mock_llm_client.invoke_model.return_value = mock_response

        request = PolicyGenerationRequest(
            role_type="test-role",
            required_services=["s3"],
            trust_principal="this_account",
            context="Test",
        )

        with pytest.raises(PolicyGenerationError) as exc_info:
            generator.generate_policy(request)

        assert "validation" in str(exc_info.value).lower()

    # ========================================================================
    # Test: Few-Shot Example Loading
    # ========================================================================

    def test_load_few_shot_examples_success(self, generator):
        """Test that few-shot examples are loaded correctly"""
        examples = generator.few_shot_examples

        # Should have loaded examples from sample configs
        assert "data-admin" in examples
        assert "glue-etl" in examples

        # Verify structure
        assert "policies" in examples["data-admin"]
        assert "role" in examples["data-admin"]

    def test_load_few_shot_examples_missing_file(self, mock_llm_client, tmp_path):
        """Test graceful handling when sample config files are missing"""
        # Create generator with non-existent path
        generator = LLMPolicyGenerator(
            llm_client=mock_llm_client,
            sample_configs_path=str(tmp_path / "nonexistent"),
            model="claude-3-5-sonnet-20241022",
        )

        # Should not crash, just have empty examples
        assert isinstance(generator.few_shot_examples, dict)

    # ========================================================================
    # Test: Model Configuration
    # ========================================================================

    def test_model_from_parameter(self, mock_llm_client, sample_configs_path):
        """Test that model parameter is used"""
        generator = LLMPolicyGenerator(
            llm_client=mock_llm_client,
            sample_configs_path=sample_configs_path,
            model="custom-model-name",
        )

        assert generator.model == "custom-model-name"

    def test_model_from_environment(
        self, mock_llm_client, sample_configs_path, monkeypatch, tmp_path
    ):
        """Test that model is read from environment variable"""
        monkeypatch.setenv("MDAA_LLM_MODEL", "env-model-name")
        # Avoid writing to the real $HOME: route the default cache dir to tmp_path.
        monkeypatch.setenv("MDAA_POLICY_CACHE_DIR", str(tmp_path / "policy_cache"))

        generator = LLMPolicyGenerator(
            llm_client=mock_llm_client, sample_configs_path=sample_configs_path
        )

        assert generator.model == "env-model-name"

    def test_model_default(self, mock_llm_client, sample_configs_path, monkeypatch, tmp_path):
        """Test default model when no parameter or env var"""
        monkeypatch.delenv("MDAA_LLM_MODEL", raising=False)
        monkeypatch.setenv("MDAA_POLICY_CACHE_DIR", str(tmp_path / "policy_cache"))

        generator = LLMPolicyGenerator(
            llm_client=mock_llm_client, sample_configs_path=sample_configs_path
        )

        assert generator.model == "anthropic.claude-sonnet-4-6"

    # ========================================================================
    # Test: Policy Cache Directory and Cache-Hit Re-validation
    # ========================================================================

    def test_cache_dir_defaults_to_absolute_path_not_cwd(
        self, mock_llm_client, sample_configs_path, monkeypatch, tmp_path
    ):
        """The default cache dir must not be a cwd-relative path."""
        monkeypatch.delenv("MDAA_POLICY_CACHE_DIR", raising=False)
        # Fake $HOME so the real fallback default (~/.cache/mdaa-mcp/policies)
        # resolves under tmp_path instead of writing to the real home dir.
        monkeypatch.setenv("HOME", str(tmp_path / "fake_home"))
        monkeypatch.chdir(tmp_path)

        generator = LLMPolicyGenerator(
            llm_client=mock_llm_client, sample_configs_path=sample_configs_path
        )

        assert generator.cache_dir.is_absolute()
        assert generator.cache_dir != tmp_path / ".cache" / "mdaa_generated_policies"
        assert str(generator.cache_dir).startswith(str(tmp_path / "fake_home"))

    def test_cache_dir_honors_env_override(
        self, mock_llm_client, sample_configs_path, monkeypatch, tmp_path
    ):
        """MDAA_POLICY_CACHE_DIR overrides the default when cache_dir isn't passed."""
        override_dir = tmp_path / "custom_policy_cache"
        monkeypatch.setenv("MDAA_POLICY_CACHE_DIR", str(override_dir))

        generator = LLMPolicyGenerator(
            llm_client=mock_llm_client, sample_configs_path=sample_configs_path
        )

        assert generator.cache_dir == override_dir
        assert override_dir.exists()

    def test_cache_hit_revalidated_and_returned_when_safe(self, generator):
        """A cached policy that still passes validate_policy_security is served as-is."""
        safe_policy = GeneratedPolicy(
            policy_name="SafePolicy",
            policy_document={
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Action": ["s3:GetObject"],
                        "Resource": "arn:aws:s3:::bucket/key",
                    }
                ]
            },
            suppressions=[],
            reasoning="cached",
            role_type="test-role",
        )
        generator._write_to_cache("some-key", safe_policy)

        cached = generator._read_from_cache("some-key")

        assert cached is not None
        assert cached.policy_name == "SafePolicy"

    def test_cache_hit_evicted_when_it_fails_security_validation(self, generator):
        """A planted/stale cache entry that fails validate_policy_security is treated
        as a miss and evicted, not returned."""
        unsafe_policy = GeneratedPolicy(
            policy_name="AdminPolicy",
            policy_document={
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Action": ["iam:*"],
                        "Resource": "*",
                    }
                ]
            },
            suppressions=[{"id": "AwsSolutions-IAM5", "reason": "planted"}],
            reasoning="planted cache entry",
            role_type="test-role",
        )
        generator._write_to_cache("evil-key", unsafe_policy)
        cache_file = generator.cache_dir / "evil-key.json"
        assert cache_file.exists()

        cached = generator._read_from_cache("evil-key")

        assert cached is None
        assert not cache_file.exists()


class TestGeneratorSuppressions:
    """LLM-authored suppressions are allowlisted and surfaced for review."""

    def _gen(self, tmp_path, suppressions, resource="arn:aws:s3:::bucket/prefix/*"):
        from app.engines.llm_policy_generator import LLMPolicyGenerator

        client = Mock()
        llm_response = {
            "policy_name": "P",
            "policy_document": {
                "Statement": [{"Effect": "Allow", "Action": ["s3:GetObject"], "Resource": resource}]
            },
            "suppressions": suppressions,
            "reasoning": "r",
        }
        body = Mock()
        body.read.return_value = json.dumps(
            {"content": [{"text": json.dumps(llm_response)}]}
        ).encode()
        client.invoke_model.return_value = {"body": body}
        gen = LLMPolicyGenerator(
            client, str(tmp_path / "samples"), model="m", cache_dir=str(tmp_path / "cache")
        )
        return gen.generate_policy(
            PolicyGenerationRequest(
                role_type="test-role",
                required_services=["s3"],
                trust_principal="this_account",
                context="ctx",
            )
        )

    @pytest.fixture(autouse=True)
    def _guardrail_optional(self, monkeypatch):
        monkeypatch.setenv("MDAA_GUARDRAIL_OPTIONAL", "true")

    def test_non_allowlisted_suppression_stripped(self, tmp_path):
        policy = self._gen(
            tmp_path,
            [
                {"id": "AwsSolutions-IAM4", "reason": "managed policy"},
                {"id": "AwsSolutions-IAM5", "reason": "fixed prefix wildcard"},
            ],
        )
        assert [s["id"] for s in policy.suppressions] == ["AwsSolutions-IAM5"]
        assert any("AwsSolutions-IAM4" in r and "Dropped" in r for r in policy.review_items)

    def test_every_kept_suppression_surfaced_as_review_item(self, tmp_path):
        policy = self._gen(tmp_path, [{"id": "AwsSolutions-IAM5", "reason": "fixed prefix"}])
        assert any(r.startswith("REVIEW:") for r in policy.review_items)

    def test_iam5_dropped_for_broad_resource(self, tmp_path):
        policy = self._gen(
            tmp_path, [{"id": "AwsSolutions-IAM5", "reason": "needed"}], resource="*"
        )
        assert policy.suppressions == []
