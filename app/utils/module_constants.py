# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Shared constants for Secure AI Foundations module processing

This module defines constants used across multiple components to avoid duplication
and ensure consistency.
"""

# Patterns for non-deployable internal modules that should be excluded
# These are CDK constructs, helper libraries, and utility packages that are not
# actual deployable Secure AI Foundations modules
INTERNAL_MODULE_EXCLUDE_PATTERNS = [
    "-l3-construct",  # Internal L3 CDK constructs
    "-construct",  # Base CDK constructs
    "/construct",  # Base @aws-mdaa/construct package
    "/config",  # Configuration utility package
    "/app",  # Application utility package
    "/testing",  # Testing utility package
    "/iam-role-helper",  # IAM role helper library
    "/naming",  # Naming utility library
    "/lambda-constructs",  # Lambda construct helpers
    "-helpers",  # Shared helper libraries (e.g. s3-helpers) - no deployable config
    "-shared",  # Shared support libraries (e.g. dataops-shared, sm-shared) - no deployable config
]


def is_internal_module(module_name: str) -> bool:
    """
    Check if a module name matches internal module patterns

    Args:
        module_name: Module name to check

    Returns:
        True if the module is an internal/non-deployable module
    """
    return any(pattern in module_name for pattern in INTERNAL_MODULE_EXCLUDE_PATTERNS)
