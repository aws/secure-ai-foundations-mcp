# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Configuration Validator Tool for Secure AI Foundations Configuration Server

This module provides a HYBRID validator for Secure AI Foundations configurations:

1. A fast structure pre-check (valid YAML + organization field).
2. An ALWAYS-ON, in-process JSON-Schema validation gate
   (``app.validation.config_schema_validator``). This runs everywhere — no
   Node, no CLI, and no network egress required — so it is the primary,
   always-available validation.
3. A best-effort CDK synth "gold" check via ``npx @aws-mdaa/cli synth``. This
   only runs when the toolchain is actually present (e.g. a local dev box);
   in constrained deployments (AgentCore) it is reported as skipped/unavailable
   rather than as a failure.

The result is honest about what actually ran: unresolved placeholders surface
as "needs user input" (not deployable yet) rather than as schema violations,
and a missing synth toolchain is never reported as a validation failure.
"""

import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import yaml
from loguru import logger

from app.utils.metrics_tracker import ErrorCategory, get_metrics_tracker
from app.utils.utils import (
    get_allowed_config_dirs,
    get_output_base_dir,
    resolve_within_base,
)
from app.validation.config_schema_validator import (
    ConfigValidationReport,
    validate_config_file,
)

# Placeholder tokens (${VAR} / <YOUR_X>) mark values awaiting user input. A
# placeholder is "not yet deployable", not "invalid" — mirrors the detection in
# app/validation/config_schema_validator.py.
_PLACEHOLDER_PATTERN = re.compile(r"\$\{[^}]*\}|<[^>]+>")


# the synth CLI is executed from the registry, so it MUST be a pinned,
# immutable version (mirrors MDAA_CLI_VERSION in the Makefile) rather than a
# mutable tag, and must not be shadowed by a node_modules in the caller's cwd.
DEFAULT_MDAA_CLI_VERSION = "1.9.0"
_CLI_VERSION_PATTERN = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")


def get_mdaa_cli_spec() -> str:
    """Pinned ``@aws-mdaa/cli@<version>`` npx package spec.

    The version comes from ``MDAA_CLI_VERSION`` (same variable the Makefile
    uses) and must be an exact semver; anything else (tags like ``latest``,
    ranges, URLs) is rejected and the pinned default is used instead.
    """
    version = os.environ.get("MDAA_CLI_VERSION", "").strip()
    if not version or not _CLI_VERSION_PATTERN.match(version):
        if version:
            logger.warning("Ignoring invalid MDAA_CLI_VERSION; using pinned default")
        version = DEFAULT_MDAA_CLI_VERSION
    return f"@aws-mdaa/cli@{version}"


def synth_env() -> dict[str, str]:
    """Environment for synth/npx subprocesses: lifecycle scripts disabled."""
    env = dict(os.environ)
    env["npm_config_ignore_scripts"] = "true"
    env["NPM_CONFIG_IGNORE_SCRIPTS"] = "true"
    return env


def synth_command(config_path: str) -> list[str]:
    """npx argv for synth: pinned spec, ``--no-install`` so nothing is fetched/shadowed."""
    return ["npx", "--no-install", get_mdaa_cli_spec(), "synth", "-c", config_path]


@contextmanager
def synth_workdir() -> Iterator[str]:
    """Server-owned, private (0700) temp directory used as the synth cwd.

    Running from an empty server-created directory means a ``node_modules`` or
    ``.npmrc`` planted in the process cwd (or next to user content) cannot
    shadow the pinned CLI.
    """
    with tempfile.TemporaryDirectory(prefix="mdaa-synth-") as tmp:
        os.chmod(tmp, 0o700)
        yield tmp


def _looks_like_placeholder(value: str) -> bool:
    return bool(_PLACEHOLDER_PATTERN.search(value))


async def validate_config(config_path: str = "", repo_location: str = "") -> dict[str, Any]:
    """
    Validate a Secure AI Foundations configuration using hybrid, honest validation.

    Runs, in order:
    1. A fast structure pre-check (valid YAML + organization field).
    2. ALWAYS: in-process JSON-Schema validation of every referenced module
       config (no external toolchain required — this is the primary gate).
    3. WHEN AVAILABLE: ``npx @aws-mdaa/cli synth`` as the authoritative "gold"
       check. If the toolchain is not present it is reported as skipped, NOT as
       a failure.

    IMPORTANT - Input Requirements:
    - This tool validates the MAIN mdaa.yaml configuration file ONLY
    - DO NOT pass module config files (e.g., roles.yaml, lakeformation-settings.yaml)
    - Module config files are referenced by the main mdaa.yaml and validated automatically

    Supported Configuration Structures:
    1. Simple structure: organization, environment, modules at root level
    2. Domain structure: organization, domains with nested environments and modules

    Args:
        config_path: Optional path to the MAIN mdaa.yaml configuration file.
                    - Absolute path: /full/path/to/mdaa.yaml
                    - Relative path: path/to/mdaa.yaml (from workspace root)
                    - Empty string: Auto-detects most recent config in generated_config/
        repo_location: Path to the Secure AI Foundations repository (contains ``schemas/@aws-mdaa/``).
                    Required for in-process schema validation. If empty, schema
                    validation is skipped (reported as such) and only the
                    structure pre-check + optional synth run.

    Returns:
        Dictionary containing:
        - valid: bool — (no structure errors) AND (no schema violations) AND
                 (synth passed OR synth unavailable).
        - deployable: bool — valid AND no unresolved placeholders / pending values.
        - needs_user_input: bool — True when unresolved placeholders / pending
                 values remain (structurally fine but not yet deployable).
        - errors: List of hard error messages (empty if valid).
        - warnings: List of warnings (includes pending / needs-input notes).
        - details: Human-readable summary of what actually ran.
        - config_path: Path to the validated configuration file.
        - validation_available: bool — whether in-process schema validation ran.
        - synth_available: bool — whether the CDK synth toolchain was present.
        - schema_validation: dict — in-process report summary (violations +
                 pending counts and the finding lists).
        - synth: dict — synth outcome ({ran, passed, ...}).
    """
    # Start metrics tracking
    metrics = get_metrics_tracker()
    timer_id = f"validation_{config_path or 'auto'}"
    metrics.start_timer(timer_id)

    logger.info("Starting configuration validation (hybrid: structure + schema + optional synth)")
    logger.debug(f"Config path provided: {config_path if config_path else 'None (auto-detect)'}")

    try:
        # Determine config path
        if not config_path:
            config_path = _find_most_recent_config()
            if not config_path:
                error_msg = "No configuration found in generated_config directory"
                logger.error(error_msg)
                duration_ms = metrics.stop_timer(timer_id)
                metrics.record_validation(
                    success=False,
                    duration_ms=duration_ms,
                    error_category=ErrorCategory.FILE_IO_ERROR,
                    error_message=error_msg,
                )
                return _result(
                    valid=False,
                    errors=[error_msg],
                    details="No configuration file found",
                    config_path="generated_config/*/mdaa.yaml",
                )
            logger.info(f"No config path provided, using most recent: {config_path}")

        # Containment: config_path is untrusted tool input. Restrict it to the
        # generated-config output base (+ MDAA_ALLOWED_CONFIG_DIRS) so a model
        # cannot read arbitrary files off the host via absolute/'..' paths (CWE-22).
        try:
            config_file = resolve_within_base(config_path, get_allowed_config_dirs())
        except ValueError as e:
            logger.error(f"config_path outside allowed directories: {e}")
            duration_ms = metrics.stop_timer(timer_id)
            metrics.record_validation(
                success=False,
                duration_ms=duration_ms,
                error_category=ErrorCategory.FILE_IO_ERROR,
                error_message=str(e),
            )
            return _result(
                valid=False,
                errors=[f"config_path is not permitted: {e}"],
                details="Configuration path is outside the allowed directories",
                config_path=config_path,
            )

        # Check if file exists
        if not config_file.exists():
            error_msg = f"Configuration file not found: {config_path}"
            logger.error(error_msg)
            duration_ms = metrics.stop_timer(timer_id)
            metrics.record_validation(
                success=False,
                duration_ms=duration_ms,
                error_category=ErrorCategory.FILE_IO_ERROR,
                error_message=error_msg,
            )
            return _result(
                valid=False,
                errors=[error_msg],
                details="Configuration file does not exist",
                config_path=config_path,
            )

        logger.info(f"Validating configuration file: {config_path}")

        errors: list[str] = []
        warnings: list[str] = []
        needs_user_input = False

        # 1. Fast structure pre-check.
        structure_result = _validate_structure(config_file)
        errors.extend(structure_result["errors"])
        warnings.extend(structure_result["warnings"])
        if structure_result["needs_user_input"]:
            needs_user_input = True
        if structure_result["errors"]:
            logger.error(f"Structure validation errors: {structure_result['errors']}")
        if structure_result["warnings"]:
            logger.warning(f"Structure validation warnings: {structure_result['warnings']}")

        # 2. ALWAYS-ON in-process JSON-Schema validation (primary gate).
        schema_report: ConfigValidationReport | None = None
        schema_ran = False
        if repo_location:
            try:
                schema_report = validate_config_file(config_file, repo_location)
                schema_ran = schema_report.error is None
                for v in schema_report.violations:
                    errors.append(f"[schema] {v.module} ({v.field_path}): {v.message}")
                if schema_report.pending:
                    needs_user_input = True
                    warnings.append(
                        f"{len(schema_report.pending)} value(s) pending user input before "
                        "deployment (see schema_validation.pending)."
                    )
                if schema_report.error:
                    warnings.append(
                        f"In-process schema validation could not run: {schema_report.error}"
                    )
                logger.info(
                    f"Schema validation: {len(schema_report.violations)} violation(s), "
                    f"{len(schema_report.pending)} pending"
                )
            except Exception as e:  # pragma: no cover - defensive; validator never raises
                warnings.append(f"In-process schema validation errored: {e}")
                logger.warning(f"In-process schema validation errored: {e}")
        else:
            warnings.append(
                "Schema validation skipped: no repo_location available (structure pre-check only)."
            )
            logger.warning("Schema validation skipped: repo_location not available")

        schema_summary = _schema_summary(schema_report, ran=schema_ran)

        # 3. Best-effort CDK synth gold check — only when the toolchain is present.
        synth_available = _synth_toolchain_available()
        synth_summary: dict[str, Any] = {"ran": False, "passed": None, "available": synth_available}
        if synth_available and not errors:
            logger.info(
                "Synth toolchain detected — running `npx @aws-mdaa/cli synth` as gold check. "
                "This may take several minutes for complex configurations."
            )
            synth_result = _run_mdaa_cli_synth(config_file)
            synth_summary = {
                "ran": True,
                "passed": synth_result["valid"],
                "available": True,
                "details": synth_result["details"],
                "errors": synth_result["errors"],
                "warnings": synth_result["warnings"],
            }
            if not synth_result["valid"]:
                errors.extend(synth_result["errors"])
            warnings.extend(synth_result["warnings"])
        elif synth_available:
            logger.info("Synth toolchain available but skipped (structure/schema errors present).")
            synth_summary["skipped_reason"] = "structure or schema errors present"
        else:
            logger.info(
                "Synth toolchain (npx @aws-mdaa/cli) not available in this environment; "
                "reporting synth as skipped, not failed."
            )
            synth_summary["skipped_reason"] = "toolchain unavailable"

        # Compute honest verdict.
        synth_ok = (not synth_summary["ran"]) or bool(synth_summary["passed"])
        valid = (not errors) and synth_ok
        # A missing repo_location, a schema-level error, or every
        # referenced module lacking a resolvable schema each previously fell
        # through as a warning/info entry only, so `valid`/`deployable` could
        # both come back True with no module ever actually schema-checked —
        # an unconditional pass dressed up as a real validation run. Require
        # at least one module to have had a schema resolved and checked
        # before this config can be reported deployable.
        any_module_schema_checked = bool(
            schema_report is not None
            and schema_report.error is None
            and any(m.schema_path for m in schema_report.modules)
        )
        deployable = valid and not needs_user_input and any_module_schema_checked

        details = _build_details(
            valid=valid,
            deployable=deployable,
            needs_user_input=needs_user_input,
            schema_ran=schema_ran,
            synth_summary=synth_summary,
            any_module_schema_checked=any_module_schema_checked,
        )

        # Record metrics.
        duration_ms = metrics.stop_timer(timer_id)
        error_category = None
        error_message = None
        if not valid:
            if structure_result["errors"]:
                error_category = ErrorCategory.VALIDATION_ERROR
            elif schema_report is not None and schema_report.violations:
                error_category = ErrorCategory.SCHEMA_ERROR
            elif synth_summary["ran"] and not synth_summary["passed"]:
                error_category = ErrorCategory.CDK_SYNTH_ERROR
            else:
                error_category = ErrorCategory.VALIDATION_ERROR
            error_message = "; ".join(errors[:3])
        metrics.record_validation(
            success=valid,
            duration_ms=duration_ms,
            error_category=error_category,
            error_message=error_message,
        )

        if valid:
            logger.info(f"✓ Configuration valid (deployable={deployable})")
        else:
            logger.error(f"✗ Configuration invalid: {errors[:3]}")

        return _result(
            valid=valid,
            errors=errors,
            warnings=warnings,
            details=details,
            config_path=str(config_path),
            deployable=deployable,
            needs_user_input=needs_user_input,
            validation_available=schema_ran,
            synth_available=synth_available,
            schema_validation=schema_summary,
            synth=synth_summary,
            any_module_schema_checked=any_module_schema_checked,
        )

    except Exception as e:
        error_msg = f"Validation failed with exception: {str(e)}"
        logger.error(error_msg, exc_info=True)
        duration_ms = metrics.stop_timer(timer_id)
        metrics.record_validation(
            success=False,
            duration_ms=duration_ms,
            error_category=ErrorCategory.UNKNOWN_ERROR,
            error_message=str(e),
        )
        return _result(
            valid=False,
            errors=[error_msg],
            details="Validation process encountered an error",
            config_path=config_path if config_path else "unknown",
        )


def _result(
    valid: bool,
    errors: list[str] | None = None,
    warnings: list[str] | None = None,
    details: str = "",
    config_path: str = "",
    deployable: bool = False,
    needs_user_input: bool = False,
    validation_available: bool = False,
    synth_available: bool = False,
    schema_validation: dict[str, Any] | None = None,
    synth: dict[str, Any] | None = None,
    any_module_schema_checked: bool = True,
) -> dict[str, Any]:
    """Assemble the hybrid validation result dict with all keys populated."""
    return {
        "valid": valid,
        "deployable": deployable,
        "needs_user_input": needs_user_input,
        "errors": errors or [],
        "warnings": warnings or [],
        "details": details,
        "config_path": config_path,
        "validation_available": validation_available,
        "synth_available": synth_available,
        "schema_validation": schema_validation or _schema_summary(None, ran=False),
        "synth": synth or {"ran": False, "passed": None, "available": synth_available},
        # True only when at least one referenced module actually had
        # its schema resolved and checked (not merely skipped). `deployable`
        # already incorporates this; exposed separately so callers can see
        # *why* a VALID config isn't deployable.
        "any_module_schema_checked": any_module_schema_checked,
    }


def _schema_summary(report: ConfigValidationReport | None, ran: bool) -> dict[str, Any]:
    """Summarize an in-process schema report (counts + finding lists)."""
    if report is None:
        return {
            "ran": ran,
            "error": None,
            "violations_count": 0,
            "pending_count": 0,
            "violations": [],
            "pending": [],
            "info": [],
        }
    return {
        "ran": ran,
        "error": report.error,
        "violations_count": len(report.violations),
        "pending_count": len(report.pending),
        "violations": [f.to_dict() for f in report.violations],
        "pending": [f.to_dict() for f in report.pending],
        "info": [f.to_dict() for f in report.info],
    }


def _build_details(
    valid: bool,
    deployable: bool,
    needs_user_input: bool,
    schema_ran: bool,
    synth_summary: dict[str, Any],
    any_module_schema_checked: bool = True,
) -> str:
    """Human-readable, honest one-line summary of what actually ran."""
    parts: list[str] = []
    if schema_ran and not any_module_schema_checked:
        parts.append("in-process schema validation ran but no module had a resolvable schema")
    else:
        parts.append(
            "in-process schema validation ran" if schema_ran else "schema validation skipped"
        )
    if synth_summary["ran"]:
        parts.append("synth passed" if synth_summary["passed"] else "synth failed")
    elif synth_summary.get("available"):
        parts.append("synth available but not run")
    else:
        parts.append("synth unavailable (skipped, not a failure)")

    if not valid:
        verdict = "INVALID — see errors"
    elif needs_user_input:
        verdict = "VALID but NOT yet deployable — unresolved placeholders need user input"
    elif deployable:
        verdict = "VALID and deployable"
    elif not any_module_schema_checked:
        verdict = "VALID but NOT deployable — no module was actually schema-checked"
    else:
        verdict = "VALID"
    return f"{verdict} ({'; '.join(parts)})."


def _synth_toolchain_available() -> bool:
    """Return True if the Secure AI Foundations CDK synth toolchain is present, without blocking.

    Requires ``npx`` on PATH and a fast, no-download capability probe of
    ``@aws-mdaa/cli`` (``--no-install`` prevents any network fetch, so a missing
    CLI fails fast instead of triggering a multi-minute install).
    """
    if not shutil.which("npx"):
        return False
    try:
        with synth_workdir() as workdir:
            result = subprocess.run(
                ["npx", "--no-install", get_mdaa_cli_spec(), "--version"],
                capture_output=True,
                text=True,
                timeout=20,
                cwd=workdir,
                env=synth_env(),
            )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return False
    except Exception as e:  # pragma: no cover - defensive
        logger.debug(f"Synth toolchain probe failed: {e}")
        return False


def _find_most_recent_config() -> str:
    """
    Find the most recently modified config file in generated_config subfolders.

    Returns:
        Path to most recent config file, or empty string if none found
    """
    try:
        generated_config_dir = Path(get_output_base_dir())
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
    Validate basic structure and required fields (fast pre-check).

    Checks that the file is valid YAML and has an organization field. A
    placeholder organization name (e.g. ``<YOUR_ORG_NAME>``) is NOT a hard
    error — it is reported as needs-user-input, since it is structurally fine
    but not yet deployable. The in-process schema validator and (when present)
    CDK synth handle full validation.

    Args:
        config_file: Path to configuration file

    Returns:
        Dictionary with ``valid``, ``errors``, ``warnings``, ``needs_user_input``.
    """
    errors: list[str] = []
    warnings: list[str] = []
    needs_user_input = False

    logger.info(f"Validating structure of: {config_file}")

    try:
        # Parse YAML
        with open(config_file) as f:
            config = yaml.safe_load(f)

        if not config:
            errors.append("Configuration file is empty")
            logger.error("Configuration file is empty")
            return {
                "valid": False,
                "errors": errors,
                "warnings": warnings,
                "needs_user_input": needs_user_input,
            }

        # Check organization field (required for all Secure AI Foundations configs)
        if "organization" not in config:
            errors.append("Missing required field: 'organization'")
            logger.error("Missing required field: 'organization'")
        else:
            org_name = config["organization"]
            if not isinstance(org_name, str):
                errors.append("Field 'organization' must be a string")
                logger.error("Field 'organization' must be a string")
            elif _looks_like_placeholder(org_name):
                needs_user_input = True
                warnings.append(
                    f"Organization name '{org_name}' is an unresolved placeholder — "
                    "set a globally unique name before deployment."
                )
                logger.info(f"Organization name is a placeholder ('{org_name}'); needs user input")
            elif not _is_valid_organization_name(org_name):
                error_msg = (
                    f"Invalid organization name: '{org_name}'. "
                    "Must be lowercase, alphanumeric with hyphens, max 20 characters, "
                    "cannot start or end with hyphen"
                )
                errors.append(error_msg)
                logger.error(error_msg)

        if errors:
            logger.error(f"Structure validation failed with {len(errors)} error(s)")
        else:
            logger.info("✓ Structure pre-check passed")

    except yaml.YAMLError as e:
        error_msg = f"Invalid YAML syntax: {str(e)}"
        errors.append(error_msg)
        logger.error(error_msg)
    except Exception as e:
        error_msg = f"Failed to parse configuration: {str(e)}"
        errors.append(error_msg)
        logger.error(error_msg, exc_info=True)

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "needs_user_input": needs_user_input,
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


def _run_mdaa_cli_synth(config_file: Path) -> dict[str, Any]:
    """
    Run Secure AI Foundations CLI synth to validate configuration.

    Args:
        config_file: Path to configuration file

    Returns:
        Dictionary with validation results
    """
    logger.info(f"Running Secure AI Foundations CLI synth validation for: {config_file}")

    try:
        # Run npx @aws-mdaa/cli synth -c <path to mdaa.yaml>
        config_path = str(config_file.absolute())
        logger.debug(f"Executing: npx --no-install {get_mdaa_cli_spec()} synth -c {config_path}")

        # Log informative message about what's happening
        logger.info(
            "Starting Secure AI Foundations CLI synth validation. This process will:\n"
            "  1. Download and install Secure AI Foundations modules if not cached\n"
            "  2. Resolve module dependencies\n"
            "  3. Synthesize CloudFormation templates\n"
            "  4. Validate configuration against Secure AI Foundations schema\n"
            "This may take several minutes for complex configurations with multiple domains and modules."
        )

        with synth_workdir() as workdir:
            result = subprocess.run(
                synth_command(config_path),
                capture_output=True,
                text=True,
                timeout=300,  # Increased to 5 minutes for complex configurations
                cwd=workdir,
                env=synth_env(),
            )

        if result.returncode == 0:
            logger.info("✓ Secure AI Foundations CLI synth validation passed")
            return {
                "valid": True,
                "errors": [],
                "warnings": [],
                "details": "Configuration validated successfully using Secure AI Foundations CLI synth",
            }
        else:
            # Parse stderr and stdout for errors
            error_output = result.stderr if result.stderr else result.stdout

            # Extract meaningful error messages
            errors = []

            # Check for common error patterns
            if "Cloud assembly schema version mismatch" in error_output:
                errors.append(
                    "CDK version mismatch: The installed CDK CLI is incompatible with the Secure AI Foundations modules. "
                    "Solution: Run 'npm install -g aws-cdk@latest' to upgrade CDK CLI."
                )

            if (
                "not been tested with node v" in error_output
                or "supported node releases are" in error_output
            ):
                errors.append(
                    "Node.js version incompatibility: Secure AI Foundations requires Node.js v20.x. "
                    "Solution: Switch to Node 20 using nvm or your Node version manager."
                )

            if (
                "pip's dependency resolver" in error_output
                or "dependency conflicts" in error_output
            ):
                errors.append(
                    "Python dependency conflicts detected. "
                    "Solution: Update conflicting packages or recreate your virtual environment."
                )

            if "Module not found" in error_output or "Cannot find module" in error_output:
                errors.append(
                    "Missing Secure AI Foundations module dependencies. "
                    "Solution: Ensure all referenced modules are installed and paths are correct."
                )

            if "ENOENT" in error_output or "no such file or directory" in error_output:
                errors.append(
                    "Missing configuration files: One or more module_configs files referenced in mdaa.yaml do not exist. "
                    "Solution: Ensure all files referenced in module_configs sections exist at the specified paths."
                )

            # If no specific patterns matched, include the full error
            if not errors:
                errors.append(
                    f"Secure AI Foundations CLI synth failed with error:\n{error_output.strip()}"
                )

            # Always include the full output for debugging
            full_error = f"Full error output:\n{error_output.strip()}"

            logger.error(f"✗ Secure AI Foundations CLI synth validation failed: {errors[0]}")

            return {
                "valid": False,
                "errors": errors + [full_error],
                "warnings": [],
                "details": "Secure AI Foundations CLI synth failed - see errors for details",
            }

    except FileNotFoundError:
        error_msg = (
            "npx or @aws-mdaa/cli not found. "
            "Solution: Ensure Node.js and npx are installed. "
            "Install Secure AI Foundations CLI with: npm install -g @aws-mdaa/cli"
        )
        logger.error(error_msg)
        return {
            "valid": False,
            "errors": [error_msg],
            "warnings": [],
            "details": "Secure AI Foundations CLI not available",
        }
    except subprocess.TimeoutExpired:
        error_msg = (
            "Secure AI Foundations CLI synth timed out after 300 seconds (5 minutes). "
            "This may indicate:\n"
            "  - Complex configuration with many modules taking longer than expected\n"
            "  - Network issues downloading Secure AI Foundations modules\n"
            "  - Circular dependencies in module references\n"
            "  - Missing or invalid module configuration files\n"
            "Solution: Check your configuration for:\n"
            "  1. All module_configs files exist at specified paths\n"
            "  2. No circular dependencies between modules\n"
            "  3. Valid module references (all start with @aws-mdaa/)\n"
            "  4. Network connectivity for downloading modules"
        )
        logger.error(error_msg)
        return {
            "valid": False,
            "errors": [error_msg],
            "warnings": [],
            "details": "Secure AI Foundations CLI synth timeout",
        }
    except Exception as e:
        error_msg = f"Secure AI Foundations CLI synth failed with unexpected error: {str(e)}"
        logger.error(error_msg, exc_info=True)
        return {
            "valid": False,
            "errors": [error_msg],
            "warnings": [],
            "details": "Secure AI Foundations CLI synth error",
        }
