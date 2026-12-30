# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Configuration Validator Tool for Secure AI Foundations Configuration Server

This module provides a tool for validating Secure AI Foundations configurations against the Secure AI Foundations schema
using CDK synth. It verifies that configurations are deployment-ready and identifies
any errors or issues before deployment.
"""

import subprocess
from pathlib import Path
from typing import Any

import yaml
from loguru import logger


async def validate_config(config_path: str = "") -> dict[str, Any]:
    """
    Validate Secure AI Foundations configuration against schema using CDK synth.

    This tool validates a Secure AI Foundations configuration file to ensure it's correct and
    deployment-ready. It uses AWS CDK synth to verify the configuration against
    the Secure AI Foundations schema and identifies any errors, warnings, or issues.

    Use this tool to:
    - Verify a generated configuration before deployment
    - Check if an existing configuration is valid
    - Identify configuration errors and get detailed error messages

    Args:
        config_path: Optional path to the configuration file to validate.
                    If not provided, validates the most recently generated config
                    in the default output directory (generated_config/mdaa-config.yaml)

    Returns:
        Dictionary containing:
        - valid: Boolean indicating if CDK synth succeeded
        - errors: List of error messages (empty if valid)
        - warnings: List of warning messages
        - details: Human-readable description of validation results
        - config_path: Path to the validated configuration file
    """
    logger.info("Starting configuration validation")

    try:
        # Determine config path
        if not config_path:
            # Look for most recent config in generated_config subfolders
            config_path = _find_most_recent_config()
            if not config_path:
                return {
                    "valid": False,
                    "errors": ["No configuration found in generated_config directory"],
                    "warnings": [],
                    "details": "No configuration file found",
                    "config_path": "generated_config/*/mdaa.yaml",
                }
            logger.info(f"No config path provided, using most recent: {config_path}")

        config_file = Path(config_path)

        # Check if file exists
        if not config_file.exists():
            error_msg = f"Configuration file not found: {config_path}"
            logger.error(error_msg)
            return {
                "valid": False,
                "errors": [error_msg],
                "warnings": [],
                "details": "Configuration file does not exist",
                "config_path": config_path,
            }

        logger.info(f"Validating configuration file: {config_path}")

        # Validate structure first
        structure_result = _validate_structure(config_file)
        if not structure_result["valid"]:
            structure_result["config_path"] = str(config_path)
            return structure_result

        # Run CDK synth validation
        validation_result = _run_cdk_synth(config_file)

        # Merge warnings from structure validation
        validation_result["warnings"].extend(structure_result["warnings"])
        validation_result["config_path"] = str(config_path)

        if validation_result["valid"]:
            logger.info("Configuration validation passed")
        else:
            logger.warning("Configuration validation failed")

        return validation_result

    except Exception as e:
        error_msg = f"Validation failed with exception: {str(e)}"
        logger.error(error_msg, exc_info=True)
        return {
            "valid": False,
            "errors": [error_msg],
            "warnings": [],
            "details": "Validation process encountered an error",
            "config_path": config_path if config_path else "unknown",
        }


def _find_most_recent_config() -> str:
    """
    Find the most recently modified config file in generated_config subfolders.

    Returns:
        Path to most recent config file, or empty string if none found
    """
    try:
        generated_config_dir = Path("generated_config")
        if not generated_config_dir.exists():
            return ""

        # Find all mdaa.yaml files in subfolders
        config_files = list(generated_config_dir.glob("*/mdaa.yaml"))

        if not config_files:
            return ""

        # Return the most recently modified one
        most_recent = max(config_files, key=lambda p: p.stat().st_mtime)
        return str(most_recent)

    except Exception as e:
        logger.warning(f"Error finding most recent config: {e}")
        return ""


def _validate_structure(config_file: Path) -> dict[str, Any]:
    """
    Validate basic structure and required fields.

    Args:
        config_file: Path to configuration file

    Returns:
        Dictionary with validation results
    """
    errors: list[str] = []
    warnings: list[str] = []

    try:
        # Parse YAML
        with open(config_file) as f:
            config = yaml.safe_load(f)

        if not config:
            errors.append("Configuration file is empty")
            return {"valid": False, "errors": errors, "warnings": warnings}

        # Check required fields
        if "organization" not in config:
            errors.append("Missing required field: 'organization'")
        else:
            org_name = config["organization"]
            if not isinstance(org_name, str):
                errors.append("Field 'organization' must be a string")
            elif not _is_valid_organization_name(org_name):
                errors.append(
                    f"Invalid organization name: '{org_name}'. "
                    "Must be lowercase, alphanumeric with hyphens, max 20 characters, "
                    "cannot start or end with hyphen"
                )

        if "environment" not in config:
            errors.append("Missing required field: 'environment'")

        # Check modules
        if "modules" not in config:
            errors.append("Configuration must have 'modules' field")
        elif not config["modules"]:
            errors.append("Configuration has empty 'modules' list")
        else:
            modules = config["modules"]
            if not isinstance(modules, list):
                errors.append("Field 'modules' must be a list")
            else:
                for i, module in enumerate(modules):
                    if not isinstance(module, dict):
                        continue

                    if "path" in module:
                        module_path = module["path"]
                        if not isinstance(module_path, str):
                            errors.append(f"Module path at index {i} must be a string")
                        elif not module_path.startswith("@aws-mdaa/"):
                            warnings.append(
                                f"Module '{module_path}' does not start with '@aws-mdaa/'"
                            )

        # Check region and prompt user
        if "region" in config:
            region = config["region"]
            warnings.append(
                f"Configuration uses region: {region}. "
                "Ensure this matches your default region. "
                "If you need to change the region, please inform the user."
            )

    except yaml.YAMLError as e:
        errors.append(f"Invalid YAML syntax: {str(e)}")
    except Exception as e:
        errors.append(f"Failed to parse configuration: {str(e)}")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
    }


def _is_valid_organization_name(org_name: str) -> bool:
    """
    Validate organization name format.

    Args:
        org_name: Organization name to validate

    Returns:
        True if valid, False otherwise
    """
    if not org_name or len(org_name) > 20:
        return False

    if org_name.startswith("-") or org_name.endswith("-"):
        return False

    for char in org_name:
        if not (char.islower() or char.isdigit() or char == "-"):
            return False

    return True


def _run_cdk_synth(config_file: Path) -> dict[str, Any]:
    """
    Run CDK synth to validate configuration.

    Args:
        config_file: Path to configuration file

    Returns:
        Dictionary with validation results
    """
    try:
        # Run cdk synth
        result = subprocess.run(
            ["cdk", "synth"],
            capture_output=True,
            text=True,
            timeout=60,
            cwd=config_file.parent,
        )

        if result.returncode == 0:
            return {
                "valid": True,
                "errors": [],
                "warnings": [],
                "details": "Configuration validated successfully using CDK synth",
            }
        else:
            # Parse stderr for errors
            error_output = result.stderr if result.stderr else result.stdout
            return {
                "valid": False,
                "errors": [error_output.strip()],
                "warnings": [],
                "details": "CDK synth failed",
            }

    except FileNotFoundError:
        return {
            "valid": False,
            "errors": ["CDK CLI not found. Please install AWS CDK."],
            "warnings": [],
            "details": "CDK CLI not available",
        }
    except subprocess.TimeoutExpired:
        return {
            "valid": False,
            "errors": ["CDK synth timed out after 60 seconds"],
            "warnings": [],
            "details": "CDK synth timeout",
        }
    except Exception as e:
        return {
            "valid": False,
            "errors": [f"CDK synth failed: {str(e)}"],
            "warnings": [],
            "details": "CDK synth error",
        }
