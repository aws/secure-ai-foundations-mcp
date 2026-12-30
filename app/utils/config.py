# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Configuration validation utilities for Secure AI Foundations MCP
"""

import re

ORGANIZATION_NAME_PATTERN = r"[a-z][a-z0-9]*(-[a-z0-9]+)*"
ORGANIZATION_NAME_MAX_LENGTH = 20


def is_valid_organization_name(organization_name: str) -> bool:
    """
    Validate organization name format.

    Organization names must:
    - Start with a lowercase letter
    - Contain only lowercase letters, numbers, and hyphens
    - Not exceed 20 characters
    - Be globally unique (for S3 bucket naming)

    Args:
        organization_name: The organization name to validate

    Returns:
        True if valid, False otherwise
    """
    return (
        len(organization_name) <= ORGANIZATION_NAME_MAX_LENGTH
        and re.fullmatch(ORGANIZATION_NAME_PATTERN, organization_name) is not None
    )
