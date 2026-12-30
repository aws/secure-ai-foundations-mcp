# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Tests for Custom Configuration Builder

Tests the custom config builder's ability to:
- Build configurations from scratch
- Select modules based on requirements
- Resolve dependencies
- Generate configurations from schemas
- Apply placeholder resolution
"""

from unittest.mock import Mock, patch

import pytest
import yaml

from app.engines.custom_config_builder import CustomConfigBuilder
from app.engines.dependency_resolver import DependencyResolutionResult
from app.engines.schema_config_generator import ConfigGenerationResult, ModuleConfig
from ingestion.schema_manager import SchemaMetadata


class TestCustomConfigBuilder:
    """Test suite for CustomConfigBuilder"""

    @pytest.fixture
    def mock_module_index(self):
        """Create a mock module index"""
        index = Mock()

        # Create a mock module with proper path attribute
        mock_module = Mock()
        mock_module.package_name = "@aws-mdaa/test-module"
        mock_module.path = "/path/to/test-module"  # String path, not Mock
        mock_module.version = "1.0.0"
        mock_module.description = "Test module"

        # Configure the index to return the mock module
        index.get_module.return_value = mock_module
        index.modules = {"@aws-mdaa/test-module": mock_module}

        return index

    @pytest.fixture
    def mock_schema_manager(self):
        """Create a mock schema manager"""
        manager = Mock()

        # Mock schema
        schema = SchemaMetadata(
            module_name="@aws-mdaa/test-module",
            required_fields=["name", "region"],
            optional_fields=["tags"],
            defaults={"tags": {}},
            field_types={"name": "string", "region": "string", "tags": "object"},
            field_descriptions={},
            placeholders=set(),
            schema_path="/path/to/schema.json",
        )

        manager.get_schema.return_value = schema

        return manager

    @pytest.fixture
    def builder(self, mock_module_index, mock_schema_manager, tmp_path):
        """Create a custom config builder"""
        return CustomConfigBuilder(
            mock_module_index, mock_schema_manager, output_dir=str(tmp_path / "generated_config")
        )

    @patch("app.engines.custom_config_builder.DependencyResolver")
    @patch("app.engines.custom_config_builder.SchemaConfigGenerator")
    @patch("app.engines.custom_config_builder.PlaceholderResolver")
    def test_build_configuration_success(
        self,
        mock_placeholder_resolver_class,
        mock_schema_generator_class,
        mock_dependency_resolver_class,
        builder,
        tmp_path,
    ):
        """Test successful configuration building"""
        # Mock dependency resolver
        mock_dep_resolver = Mock()
        mock_dep_result = DependencyResolutionResult(
            ordered_modules=["@aws-mdaa/test-module"],
            dependency_graph={"@aws-mdaa/test-module": []},
            transitive_dependencies={},
            success=True,
        )
        mock_dep_resolver.resolve_dependencies.return_value = mock_dep_result
        mock_dependency_resolver_class.return_value = mock_dep_resolver

        # Mock schema generator
        mock_schema_gen = Mock()
        mock_module_config = ModuleConfig(
            module_name="@aws-mdaa/test-module",
            config={"name": "test", "region": "us-east-1"},
            required_fields_filled=["name", "region"],
        )
        mock_config_result = ConfigGenerationResult(
            module_configs=[mock_module_config], success=True
        )
        mock_schema_gen.generate_configs_for_modules.return_value = mock_config_result
        mock_schema_generator_class.return_value = mock_schema_gen

        # Mock placeholder resolver
        mock_placeholder_resolver = Mock()
        mock_placeholder_resolver.resolve_in_directory.return_value = {
            "placeholders_resolved": 0,
            "unresolved_placeholders": [],
        }
        mock_placeholder_resolver.validate_resolution.return_value = {
            "is_valid": True,
            "message": "All placeholders resolved",
        }
        mock_placeholder_resolver_class.return_value = mock_placeholder_resolver

        # Rebuild builder with mocked components
        builder.dependency_resolver = mock_dep_resolver
        builder.schema_generator = mock_schema_gen

        # Build configuration
        result = builder.build_configuration(
            required_modules=["@aws-mdaa/test-module"], organization="test-org", environment="dev"
        )

        assert result.success
        assert len(result.modules_included) == 1
        assert "@aws-mdaa/test-module" in result.modules_included
        assert len(result.errors) == 0

    def test_build_mdaa_yaml_structure(self, builder):
        """Test building mdaa.yaml structure"""
        module_config = ModuleConfig(
            module_name="@aws-mdaa/test-module",
            config={"name": "test", "region": "us-east-1"},
            required_fields_filled=["name", "region"],
        )

        config_result = ConfigGenerationResult(module_configs=[module_config], success=True)

        mdaa_config = builder._build_mdaa_yaml(
            config_result, organization="test-org", environment="dev"
        )

        # Check the Secure AI Foundations structure
        assert mdaa_config["organization"] == "test-org"
        assert "domains" in mdaa_config
        assert "tag_configs" in mdaa_config
        assert mdaa_config["region"] == "default"

        # Check that domains were created
        assert len(mdaa_config["domains"]) > 0

    def test_write_config_file(self, builder, tmp_path):
        """Test writing configuration to file"""
        mdaa_config = {
            "organization": "test-org",
            "region": "default",
            "tag_configs": ["./tags.yaml"],
            "domains": {
                "shared": {
                    "environments": {
                        "dev": {
                            "account": "default",
                            "modules": {"test-module": {"module_path": "@aws-mdaa/test-module"}},
                        }
                    }
                }
            },
        }

        config_path = builder._write_config_file(
            mdaa_config, organization="test-org", environment="dev"
        )

        assert config_path.exists()
        assert config_path.name == "mdaa.yaml"

        # Verify content
        with open(config_path) as f:
            loaded_config = yaml.safe_load(f)

        assert loaded_config["organization"] == "test-org"
        assert "domains" in loaded_config

    def test_get_required_user_values(self, builder):
        """Test getting required user values"""
        builder.schema_generator.get_required_fields = Mock(return_value=["name", "region"])

        required = builder.get_required_user_values(["@aws-mdaa/test-module"])

        assert "@aws-mdaa/test-module" in required
        assert "name" in required["@aws-mdaa/test-module"]
        assert "region" in required["@aws-mdaa/test-module"]

    def test_validate_user_values(self, builder):
        """Test validating user values"""
        builder.schema_generator.get_required_fields = Mock(return_value=["name", "region"])

        user_values = {
            "@aws-mdaa/test-module": {
                "name": "test"
                # region is missing
            }
        }

        missing = builder.validate_user_values(["@aws-mdaa/test-module"], user_values)

        assert "@aws-mdaa/test-module" in missing
        assert "region" in missing["@aws-mdaa/test-module"]
        assert "name" not in missing["@aws-mdaa/test-module"]

    def test_validate_user_values_all_provided(self, builder):
        """Test validation when all values are provided"""
        builder.schema_generator.get_required_fields = Mock(return_value=["name", "region"])

        user_values = {"@aws-mdaa/test-module": {"name": "test", "region": "us-east-1"}}

        missing = builder.validate_user_values(["@aws-mdaa/test-module"], user_values)

        # No missing values
        assert len(missing) == 0

    # --------------------------------------------------------------------- #
    # A poisoned module name must not escape the output directory.
    # --------------------------------------------------------------------- #

    def test_path_traversal_module_name_is_skipped(self, builder):
        """A module name that derives a traversal/absolute key is dropped, not written."""
        from app.engines.schema_config_generator import ConfigGenerationResult, ModuleConfig

        malicious = ModuleConfig(
            module_name="@aws-mdaa/../../evil",
            config={"name": "pwned"},
        )
        benign = ModuleConfig(
            module_name="@aws-mdaa/test-module",
            config={"name": "ok"},
        )
        config_result = ConfigGenerationResult(module_configs=[malicious, benign], success=True)

        mdaa_yaml = builder._build_mdaa_yaml(config_result, "test-org", "dev")

        # Nothing was written outside output_dir.
        for path in builder.output_dir.parent.rglob("*"):
            assert path.is_relative_to(builder.output_dir) or path == builder.output_dir.parent

        # The malicious module key never appears in the generated structure.
        all_module_keys = {
            key
            for domain in mdaa_yaml["domains"].values()
            for env in domain["environments"].values()
            for key in env["modules"]
        }
        assert not any("evil" in key for key in all_module_keys)
        assert "test-module" in all_module_keys

    def test_write_module_config_file_rejects_escaping_key(self, builder):
        """Defense in depth: _write_module_config_file itself refuses to escape its category dir."""
        with pytest.raises(ValueError):
            builder._write_module_config_file(
                {"name": "pwned"}, "data", "../../evil", "@aws-mdaa/evil"
            )
