# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Tests for Schema-Based Configuration Generator

Tests the schema config generator's ability to:
- Generate module configurations from schemas
- Apply required and optional fields
- Use default values from schemas
- Validate generated configs
"""

from unittest.mock import Mock

import pytest

from app.engines.schema_config_generator import SchemaConfigGenerator
from ingestion.schema_manager import SchemaMetadata


class TestSchemaConfigGenerator:
    """Test suite for SchemaConfigGenerator"""

    @pytest.fixture
    def mock_schema_manager(self):
        """Create a mock schema manager"""
        manager = Mock()

        # Mock schema for athena-workgroup
        athena_schema = SchemaMetadata(
            module_name="@aws-mdaa/athena-workgroup",
            required_fields=["workgroupName", "outputBucket"],
            optional_fields=["encryption", "tags"],
            defaults={"encryption": True},
            field_types={
                "workgroupName": "string",
                "outputBucket": "string",
                "encryption": "boolean",
                "tags": "object",
            },
            field_descriptions={
                "workgroupName": "Name of the Athena workgroup",
                "outputBucket": "S3 bucket for query results",
            },
            placeholders=set(),
            schema_path="/path/to/schema.json",
        )

        manager.get_schema.return_value = athena_schema
        manager.get_required_fields.return_value = athena_schema.required_fields
        manager.get_optional_fields.return_value = athena_schema.optional_fields
        manager.get_defaults.return_value = athena_schema.defaults

        return manager

    @pytest.fixture
    def generator(self, mock_schema_manager):
        """Create a schema config generator"""
        return SchemaConfigGenerator(mock_schema_manager)

    def test_generate_module_config_with_user_values(self, generator):
        """Test generating config with user-provided values"""
        user_values = {"workgroupName": "my-workgroup", "outputBucket": "my-output-bucket"}

        result = generator.generate_module_config(
            "@aws-mdaa/athena-workgroup", user_values=user_values
        )

        assert result.module_name == "@aws-mdaa/athena-workgroup"
        assert result.config["workgroupName"] == "my-workgroup"
        assert result.config["outputBucket"] == "my-output-bucket"
        assert len(result.required_fields_filled) == 2
        assert len(result.validation_errors) == 0

    def test_generate_module_config_with_defaults(self, generator):
        """Test that default values are applied"""
        user_values = {"workgroupName": "my-workgroup", "outputBucket": "my-output-bucket"}

        result = generator.generate_module_config(
            "@aws-mdaa/athena-workgroup", user_values=user_values, include_optional=True
        )

        # encryption should have default value
        assert result.config.get("encryption")
        assert "encryption" in result.defaults_applied

    def test_generate_module_config_with_placeholders(self, generator):
        """Test that placeholders are generated for missing required fields"""
        user_values = {
            "workgroupName": "my-workgroup"
            # outputBucket is missing
        }

        result = generator.generate_module_config(
            "@aws-mdaa/athena-workgroup", user_values=user_values
        )

        # outputBucket should have a placeholder
        assert result.config["outputBucket"].startswith("${")
        assert result.config["outputBucket"].endswith("}")
        assert "outputBucket" in result.placeholders_used

    def test_generate_module_config_validation(self, generator):
        """Test that validation catches missing required fields"""
        # Don't provide any values
        result = generator.generate_module_config("@aws-mdaa/athena-workgroup", user_values={})

        # Should have placeholders for required fields
        assert len(result.placeholders_used) == 2
        assert "workgroupName" in result.placeholders_used
        assert "outputBucket" in result.placeholders_used

    def test_generate_configs_for_multiple_modules(self, generator, mock_schema_manager):
        """Test generating configs for multiple modules"""
        # Add another mock schema
        s3_schema = SchemaMetadata(
            module_name="@aws-mdaa/s3-bucket",
            required_fields=["bucketName"],
            optional_fields=["versioning"],
            defaults={"versioning": False},
            field_types={"bucketName": "string", "versioning": "boolean"},
            field_descriptions={"bucketName": "Name of the S3 bucket"},
            placeholders=set(),
            schema_path="/path/to/s3-schema.json",
        )

        def get_schema_side_effect(module_name):
            if module_name == "@aws-mdaa/athena-workgroup":
                return mock_schema_manager.get_schema.return_value
            elif module_name == "@aws-mdaa/s3-bucket":
                return s3_schema
            return None

        mock_schema_manager.get_schema.side_effect = get_schema_side_effect

        user_values = {
            "@aws-mdaa/athena-workgroup": {
                "workgroupName": "my-workgroup",
                "outputBucket": "my-bucket",
            },
            "@aws-mdaa/s3-bucket": {"bucketName": "my-data-bucket"},
        }

        result = generator.generate_configs_for_modules(
            ["@aws-mdaa/athena-workgroup", "@aws-mdaa/s3-bucket"], user_values=user_values
        )

        assert len(result.module_configs) == 2
        assert result.success
        assert len(result.errors) == 0

    def test_schema_not_found(self, generator, mock_schema_manager):
        """Test handling when schema is not found"""
        mock_schema_manager.get_schema.return_value = None

        result = generator.generate_module_config("@aws-mdaa/nonexistent-module")

        assert len(result.validation_errors) > 0
        assert "Schema not found" in result.validation_errors[0]

    def test_get_required_fields(self, generator):
        """Test getting required fields for a module"""
        fields = generator.get_required_fields("@aws-mdaa/athena-workgroup")

        assert "workgroupName" in fields
        assert "outputBucket" in fields

    def test_get_optional_fields(self, generator):
        """Test getting optional fields for a module"""
        fields = generator.get_optional_fields("@aws-mdaa/athena-workgroup")

        assert "encryption" in fields
        assert "tags" in fields

    def test_get_defaults(self, generator):
        """Test getting default values for a module"""
        defaults = generator.get_defaults("@aws-mdaa/athena-workgroup")

        assert defaults["encryption"]
