# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

from app.utils.config import is_valid_organization_name


class TestIsValidOrganizationName:
    def test_valid_organization_names(self):
        # Test valid organization names
        valid_names = [
            "acme",
            "a1",
            "test-org",
            "dev-team-2",
            "x-123-y-456",
            "abcdefghij1234567890",  # Exactly 20 chars
        ]

        for name in valid_names:
            assert is_valid_organization_name(name) is True

    def test_invalid_organization_names(self):
        # Test invalid organization names
        invalid_names = [
            "",  # Empty string
            "A-team",  # Uppercase not allowed
            "1team",  # Must start with a letter
            "-team",  # Must start with a letter
            "team-",  # Cannot end with hyphen
            "team--name",  # Double hyphens not allowed
            "team_name",  # Underscore not allowed
            "team.name",  # Period not allowed
            "abcdefghij1234567890a",  # Too long (21 chars)
        ]

        for name in invalid_names:
            assert is_valid_organization_name(name) is False

    def test_edge_cases(self):
        # Test edge cases
        edge_cases = [
            ("a", True),  # Minimum length (1 char)
            ("a" * 20, True),  # Maximum length (20 chars)
            ("a" * 21, False),  # Exceeds maximum length
            ("a-", False),  # Ends with hyphen
            ("a--b", False),  # Contains consecutive hyphens
            ("a-1-b-2", True),  # Complex but valid pattern
            ("a-1-b-2-c-3-d-4", True),  # Multiple hyphens
        ]

        for name, expected in edge_cases:
            assert is_valid_organization_name(name) is expected

    def test_special_characters(self):
        # Test with special characters
        special_chars = [
            "org!name",  # Exclamation mark
            "org@name",  # At symbol
            "org#name",  # Hash
            "org$name",  # Dollar sign
            "org%name",  # Percent
            "org^name",  # Caret
            "org&name",  # Ampersand
            "org*name",  # Asterisk
            "org(name",  # Parenthesis
            "org)name",  # Parenthesis
            "org+name",  # Plus
            "org=name",  # Equals
            "org{name",  # Braces
            "org}name",  # Braces
            "org[name",  # Brackets
            "org]name",  # Brackets
            "org|name",  # Pipe
            "org\\name",  # Backslash
            "org;name",  # Semicolon
            "org:name",  # Colon
            "org'name",  # Single quote
            'org"name',  # Double quote
            "org<name",  # Less than
            "org>name",  # Greater than
            "org,name",  # Comma
            "org.name",  # Period
            "org/name",  # Forward slash
            "org?name",  # Question mark
            "org name",  # Space
        ]

        for name in special_chars:
            assert is_valid_organization_name(name) is False
