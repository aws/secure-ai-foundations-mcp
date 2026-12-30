# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Custom Configuration Builder Tool for Secure AI Foundations Configuration Server

This module provides a tool for generating Secure AI Foundations configurations from scratch
based on user requirements and selected modules (not from starter kits).
"""

from datetime import datetime
from pathlib import Path
from typing import Any

from loguru import logger

from app.engines.custom_config_builder import CustomConfigBuilder
from app.utils.utils import resolve_within_base
from ingestion.module_index import get_module_index
from ingestion.schema_manager import get_schema_manager


async def generate_custom_config(
    required_modules: list[str],
    organization: str,
    environment: str = "dev",
    user_values: dict[str, str] | None = None,
    region: str = "default",
    account_id: str = "default",
    output_dir: str = "generated_config",
) -> dict[str, Any]:
    """
    Generate Secure AI Foundations configuration from scratch based on selected modules.

    This function builds a complete mdaa.yaml configuration by:
    1. Resolving module dependencies
    2. Generating configurations from schemas
    3. Resolving placeholders (using any real user-supplied values)
    4. Creating deployment-ready configuration

    Args:
        required_modules: List of Secure AI Foundations module names (e.g., ["@aws-mdaa/s3-bucket", "@aws-mdaa/glue-catalog"])
        organization: Globally unique organization name
        environment: Environment name (dev, staging, prod)
        user_values: Optional flat mapping of real, user-supplied values for
            external infrastructure placeholders (e.g. {"vpc_id": "vpc-...",
            "subnet_id": "subnet-...", "kms_key_arn": "arn:aws:kms:..."}). Keys
            are matched case/format-insensitively against detected placeholders.
        region: AWS region (``default`` = use the environment default, valid Secure AI Foundations)
        account_id: AWS account ID (``default`` = use the environment default)
        output_dir: Directory to save generated configuration

    Returns:
        Dictionary with status, paths, and instructions
    """
    logger.info(f"Generating custom configuration for organization '{organization}'")
    logger.info(f"Required modules: {required_modules}")

    try:
        # Get initialized components
        module_index = get_module_index()
        schema_manager = get_schema_manager()

        if not module_index or not module_index.is_initialized():
            return {
                "status": "error",
                "message": "Module index not initialized. Please restart the MCP server.",
            }

        if not schema_manager or not schema_manager.is_initialized():
            return {
                "status": "error",
                "message": "Schema manager not initialized. Please restart the MCP server.",
            }

        # Non-destructive generation: write each run into a fresh, timestamped
        # subdirectory under output_dir (e.g. generated_config/custom-acme-dev-
        # 20260903-140501/). This never clobbers prior generations or user edits,
        # and the layout matches the validator/diagnoser auto-detection glob
        # (generated_config/*/mdaa.yaml). A collision guard keeps runs within the
        # same second unique. Mirrors the starter-kit path (config_generator).
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        base_output = Path(output_dir) / f"custom-{organization}-{environment}-{timestamp}"
        run_output = base_output
        collision = 1
        while run_output.exists():
            run_output = Path(f"{base_output}-{collision}")
            collision += 1

        # Containment: organization/environment are interpolated into the
        # subdirectory name from untrusted tool arguments and are not otherwise
        # validated here. Confirm the final directory stays within the declared
        # output_dir so a '..' segment cannot redirect writes outside it (CWE-22).
        try:
            resolve_within_base(run_output, [output_dir])
        except ValueError as e:
            return {
                "status": "error",
                "message": f"Refusing to write outside output directory: {e}",
            }
        logger.info(f"Writing generated custom config to fresh directory: {run_output}")

        # Initialize custom config builder
        builder = CustomConfigBuilder(
            module_index=module_index, schema_manager=schema_manager, output_dir=str(run_output)
        )

        # Build configuration. The flat user_values are real external-infra
        # values threaded into placeholder resolution.
        result = builder.build_configuration(
            required_modules=required_modules,
            organization=organization,
            environment=environment,
            region=region,
            account_id=account_id,
            placeholder_values=user_values or {},
        )

        if not result.success:
            return {
                "status": "error",
                "message": f"Configuration generation failed: {', '.join(result.errors)}",
                "errors": result.errors,
                "warnings": result.warnings,
            }

        # Build success response
        message = "✅ Successfully generated custom configuration!\n\n"
        message += f"Modules included: {len(result.modules_included)}\n"
        message += f"Dependencies resolved: {len(result.dependency_resolution.ordered_modules)}\n"
        message += f"Placeholders resolved: {result.placeholders_resolved}\n"

        if result.required_user_inputs:
            message += (
                f"\n⚠️  {len(result.required_user_inputs)} real value(s) must be provided "
                "before this config can be deployed. These are EXTERNAL AWS resources "
                "that must actually exist - they were intentionally NOT auto-generated:\n"
            )
            for req in result.required_user_inputs:
                message += f"   - {req['placeholder']} ({req['type']}): {req['description']}\n"
            message += (
                "\nRe-run generate_custom_config with these values in user_values, "
                'e.g. user_values={"vpc_id": "vpc-0abc...", "subnet_id": "subnet-0abc..."}\n'
            )
        elif result.unresolved_placeholders:
            message += f"\n⚠️  {len(result.unresolved_placeholders)} placeholder(s) still need to be filled:\n"
            for placeholder in result.unresolved_placeholders:
                message += f"   - {placeholder}\n"
        else:
            message += (
                "\n📋 Next Step: Validation\n"
                "The configuration will be validated using Secure AI Foundations CLI synth, which:\n"
                "  • Downloads and verifies Secure AI Foundations modules\n"
                "  • Resolves dependencies\n"
                "  • Synthesizes CloudFormation templates\n"
                "  • Validates against Secure AI Foundations schema\n\n"
                "⚠️  Requirements:\n"
                "  • Docker must be running (required by Secure AI Foundations CLI)\n"
                "  • Node.js v20.x installed\n"
                "  • This process may take 3-5 minutes for complex configurations"
            )

        return {
            "status": "success",
            "message": message,
            "config_path": result.config_path,
            "modules_included": result.modules_included,
            "dependencies_resolved": (
                result.dependency_resolution.ordered_modules if result.dependency_resolution else []
            ),
            "placeholders_resolved": result.placeholders_resolved,
            "unresolved_placeholders": result.unresolved_placeholders,
            "required_user_inputs": result.required_user_inputs,
            "needs_user_input": bool(result.required_user_inputs),
            "warnings": result.warnings,
            "organization": organization,
            "environment": environment,
        }

    except Exception as e:
        error_msg = f"Custom configuration generation failed: {str(e)}"
        logger.error(error_msg, exc_info=True)
        return {"status": "error", "message": error_msg}
