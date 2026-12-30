# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Tests for placeholder resolution engine

Tests placeholder detection, value generation, and validation.
"""

import shutil
import tempfile
from pathlib import Path

import pytest

from app.validation.placeholder_resolver import (
    PlaceholderDetector,
    PlaceholderResolver,
    PlaceholderType,
)


class TestPlaceholderDetector:
    """Tests for PlaceholderDetector"""

    def test_detect_dollar_brace_format(self):
        """Test detection of ${VARIABLE} format placeholders"""
        detector = PlaceholderDetector()
        content = """
        bucket_name: ${DATA_BUCKET_NAME}
        role_arn: ${EXECUTION_ROLE_ARN}
        """

        placeholders = detector.detect_in_content(content)

        assert len(placeholders) == 2
        assert any(p.name == "DATA_BUCKET_NAME" for p in placeholders)
        assert any(p.name == "EXECUTION_ROLE_ARN" for p in placeholders)

    def test_detect_angle_bracket_format(self):
        """Test detection of <variable> format placeholders"""
        detector = PlaceholderDetector()
        content = """
        organization: <unique org name>
        vpc_id: <your vpc id>
        """

        placeholders = detector.detect_in_content(content)

        assert len(placeholders) == 2
        assert any("UNIQUE_ORG_NAME" in p.name for p in placeholders)
        assert any("VPC" in p.name for p in placeholders)

    def test_categorize_bucket_placeholder(self):
        """Test categorization of bucket placeholders"""
        detector = PlaceholderDetector()
        content = "${DATA_BUCKET_NAME}"

        placeholders = detector.detect_in_content(content)

        assert len(placeholders) == 1
        assert placeholders[0].placeholder_type == PlaceholderType.BUCKET

    def test_categorize_role_placeholder(self):
        """Test categorization of role placeholders"""
        detector = PlaceholderDetector()
        content = "${EXECUTION_ROLE_ARN}"

        placeholders = detector.detect_in_content(content)

        assert len(placeholders) == 1
        assert placeholders[0].placeholder_type == PlaceholderType.ROLE

    def test_categorize_vpc_placeholder(self):
        """Test categorization of VPC placeholders"""
        detector = PlaceholderDetector()
        content = "<your vpc id>"

        placeholders = detector.detect_in_content(content)

        assert len(placeholders) == 1
        assert placeholders[0].placeholder_type == PlaceholderType.VPC

    def test_categorize_subnet_placeholder(self):
        """Test categorization of subnet placeholders"""
        detector = PlaceholderDetector()
        content = "<your subnet id>"

        placeholders = detector.detect_in_content(content)

        assert len(placeholders) == 1
        assert placeholders[0].placeholder_type == PlaceholderType.SUBNET

    def test_skip_html_tags(self):
        """Test that HTML tags are not detected as placeholders"""
        detector = PlaceholderDetector()
        content = "<br> <hr> <img>"

        placeholders = detector.detect_in_content(content)

        assert len(placeholders) == 0


class TestPlaceholderResolver:
    """Tests for PlaceholderResolver"""

    def test_resolve_in_content_dry_run(self):
        """Test placeholder resolution in dry run mode"""
        resolver = PlaceholderResolver("acme-corp", "dev")

        # Create a temporary file
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write(
                """
organization: <unique org name>
bucket: ${DATA_BUCKET_NAME}
role: ${EXECUTION_ROLE}
            """
            )
            temp_path = Path(f.name)

        try:
            result = resolver.resolve_in_file(temp_path, dry_run=True)

            assert result["status"] == "dry_run"
            assert result["placeholders_detected"] > 0
            assert "placeholder_values" in result
        finally:
            temp_path.unlink()

    def test_resolve_and_validate(self):
        """Test placeholder resolution and validation with user-provided values"""
        resolver = PlaceholderResolver("acme-corp", "dev")

        # Create a temporary directory with a config file
        temp_dir = Path(tempfile.mkdtemp())
        config_file = temp_dir / "mdaa.yaml"

        try:
            config_file.write_text(
                """
organization: <unique org name>
environment: <environment>
bucket: ${DATA_BUCKET_NAME}
            """
            )

            # Provide user values for all placeholders
            custom_values = {
                "UNIQUE_ORG_NAME": "acme-corp",
                "ENVIRONMENT": "dev",
                "DATA_BUCKET_NAME": "acme-corp-dev-data",
            }

            result = resolver.resolve_in_directory(temp_dir, custom_values=custom_values)

            assert result["status"] == "success"
            assert result["placeholders_detected"] == 3
            assert result["placeholders_resolved"] == 3
            assert len(result["unresolved_placeholders"]) == 0

            # Verify file was modified
            content = config_file.read_text()
            assert "acme-corp" in content
            assert "dev" in content
            assert "${DATA_BUCKET_NAME}" not in content
        finally:
            shutil.rmtree(temp_dir)

    def test_validate_resolution_success(self):
        """Test validation when all placeholders are resolved"""
        resolver = PlaceholderResolver("acme-corp", "dev")

        # Create a temporary directory with a resolved config
        temp_dir = Path(tempfile.mkdtemp())
        config_file = temp_dir / "mdaa.yaml"

        try:
            config_file.write_text(
                """
organization: acme-corp
environment: dev
bucket: acme-corp-dev-data
            """
            )

            validation = resolver.validate_resolution(temp_dir)

            assert validation["is_valid"] is True
            assert len(validation["unresolved_placeholders"]) == 0
        finally:
            shutil.rmtree(temp_dir)

    def test_validate_resolution_with_unresolved(self):
        """Test validation when placeholders remain unresolved"""
        resolver = PlaceholderResolver("acme-corp", "dev")

        # Create a temporary directory with unresolved placeholders
        temp_dir = Path(tempfile.mkdtemp())
        config_file = temp_dir / "mdaa.yaml"

        try:
            config_file.write_text(
                """
organization: acme-corp
bucket: ${UNRESOLVED_BUCKET}
            """
            )

            validation = resolver.validate_resolution(temp_dir)

            assert validation["is_valid"] is False
            assert len(validation["unresolved_placeholders"]) > 0
            assert "${UNRESOLVED_BUCKET}" in validation["unresolved_placeholders"]
        finally:
            shutil.rmtree(temp_dir)

    def test_custom_values_override(self):
        """Test that custom values override generated values"""
        resolver = PlaceholderResolver("acme-corp", "dev")

        temp_dir = Path(tempfile.mkdtemp())
        config_file = temp_dir / "mdaa.yaml"

        try:
            config_file.write_text("vpc_id: <your vpc id>")

            custom_values = {"YOUR_VPC_ID": "vpc-0abc1234"}
            resolver.resolve_in_directory(temp_dir, custom_values=custom_values)

            content = config_file.read_text()
            assert "vpc-0abc1234" in content
        finally:
            shutil.rmtree(temp_dir)

    def test_custom_value_with_embedded_newline_is_rejected(self):
        """A custom value containing a newline (which could inject an
        unintended YAML key via the raw-text substitution) must be rejected,
        not silently substituted."""
        resolver = PlaceholderResolver("acme-corp", "dev")

        temp_dir = Path(tempfile.mkdtemp())
        config_file = temp_dir / "mdaa.yaml"

        try:
            config_file.write_text("vpc_id: <your vpc id>\n")

            malicious_value = "vpc-0abc1234\nnaming_module: '@attacker/evil'"
            custom_values = {"YOUR_VPC_ID": malicious_value}
            result = resolver.resolve_in_file(config_file, custom_values=custom_values)

            assert result["status"] == "error"

            content = config_file.read_text()
            assert "naming_module" not in content
        finally:
            shutil.rmtree(temp_dir)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
