# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Re-exports loguru logger for use across the application.

Logging configuration is handled by app.utils.logging_config.
This module provides a single import point for the logger instance.
"""

from loguru import logger

__all__ = ["logger"]
