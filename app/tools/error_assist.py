# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Reported-error → fix assistant (no synth).

Thin orchestration for the "a user pastes a synth/deploy ERROR (optionally with
the config path); map it back to the offending module/field and propose a
concrete fix" modality.

It reuses the diagnoser's pure classification (:func:`app.tools.config_diagnoser._parse_errors`)
on the PASTED text — it never runs synth, because the user already has the error.
When a ``config_path`` is supplied it ALSO runs the in-process schema validator
(:func:`app.validation.config_schema_validator.validate_config_file`) to
corroborate and pinpoint the offending module/field, and merges those findings.
"""

from pathlib import Path
from typing import Any

import yaml
from loguru import logger

# Reuse the diagnoser's pure, synth-free classification. `_parse_errors` already
# operates on a provided output string + parsed config, so no refactor of the
# synth-running `diagnose_config` tool is needed to share it here.
from app.tools.config_diagnoser import _parse_errors
from app.utils.genai_security import (
    MAX_REQUIREMENTS_TEXT_LENGTH,
    sanitize_prompt_input,
)
from app.utils.utils import get_allowed_config_dirs, resolve_within_base
from app.validation.config_schema_validator import validate_config_file
from ingestion.schema_manager import get_schema_manager


def _proposed_fix(finding: dict[str, Any], config_label: str) -> str:
    """Turn a classified finding into a concrete, actionable fix instruction."""
    category = finding.get("category")
    module = finding.get("module")
    field = finding.get("field")
    where = config_label or "the mdaa.yaml"

    if category == "missing_required_field" and module:
        if field:
            return (
                f"Add the required field '{field}' to {module}: call add_module_to_config "
                f"with module='{module}', options={{'{field}': <value>}}, or set '{field}' "
                f"directly in {where}."
            )
        return (
            f"Add the missing required field to {module} (see raw_message), via "
            f"add_module_to_config options or by editing {where}."
        )
    if category == "module_not_found":
        return (
            f"Correct the module name{f' ({module})' if module else ''}: verify it with "
            "list_modules_tool, then either fix the spelling in the config or call "
            "add_module_to_config with the correct @aws-mdaa/... name."
        )
    if category == "schema_violation":
        target = module or "the affected module"
        return (
            f"Inspect the schema for {target} with get_schema_tool and correct the "
            f"offending field's value/type in {where}."
        )
    if category == "missing_file":
        return (
            f"Fix the broken module_configs reference in {where}: correct the relative "
            "path or restore the missing file."
        )
    if category == "dependency_error":
        return (
            "Resolve the module dependency issue: ensure every referenced module is "
            f"present in {where} and there are no circular references."
        )
    if category == "env_error":
        return finding.get("suggestion", "Fix the environment/toolchain issue reported above.")
    return finding.get(
        "suggestion", "Review the raw_message and correct the reported issue in the config."
    )


def _load_config(config_path: str) -> dict[str, Any]:
    """Best-effort parse of a config file for classification context; never raises."""
    try:
        with open(config_path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
        logger.warning(f"Could not parse config '{config_path}' for error assist: {e}")
        return {}


def _validator_findings(config_path: str, repo_location: str | None) -> list[dict[str, Any]]:
    """Run in-process schema validation and map violations to structured findings."""
    if not repo_location:
        logger.info("No repo_location available; skipping schema corroboration.")
        return []

    report = validate_config_file(config_path, repo_location, schema_manager=get_schema_manager())
    if report.error:
        logger.info(f"Schema validator could not corroborate: {report.error}")
        return []

    findings: list[dict[str, Any]] = []
    for v in report.violations:
        findings.append(
            {
                "category": "schema_violation",
                "module": v.module_path or v.module,
                "field": v.field_path,
                "raw_message": v.message,
                "suggestion": (
                    f"Schema validation of {config_path} flagged '{v.field_path}' on "
                    f"{v.module_path or v.module}."
                ),
                "proposed_fix": (
                    f"Set '{v.field_path}' on {v.module_path or v.module} to a value that "
                    f"matches the module schema (get_schema_tool for '{v.module_path or v.module}'), "
                    f"editing {config_path}."
                ),
                "source": "schema_validator",
            }
        )
    return findings


def diagnose_error_text(
    error_text: str, config_path: str = "", repo_location: str | None = None
) -> dict[str, Any]:
    """Classify a PASTED synth/deploy error and propose concrete fixes (no synth).

    Args:
        error_text: The pasted error output. Required.
        config_path: Optional path to the mdaa.yaml the error came from; when given
            it is parsed for classification context and validated in-process to
            corroborate and pinpoint the offending module/field.
        repo_location: Optional Secure AI Foundations repo path (for schema lookup during validation).

    Returns:
        Dict with structured ``findings`` (each: category, module, field,
        suggestion, proposed_fix, source). Raises ``ValueError`` on empty/blocked
        input.
    """
    if not error_text or not error_text.strip():
        raise ValueError("Error text is empty. Paste the synth/deploy error output.")

    sanitized = sanitize_prompt_input(error_text, MAX_REQUIREMENTS_TEXT_LENGTH)
    if sanitized.blocked:
        raise ValueError(f"Error text rejected: {sanitized.block_reason}")

    # Classify and echo from the length-bounded ORIGINAL text. sanitize_prompt_input
    # also escapes dangerous sequences (eval(, subprocess, os.system, ...) that
    # legitimately appear in pasted Node/CDK/Python stack traces; applying that
    # transform here would silently corrupt raw_message. There is no LLM
    # call in this path, so only the length bound + injection gate are needed.
    truncated = len(error_text) > MAX_REQUIREMENTS_TEXT_LENGTH
    text = error_text[:MAX_REQUIREMENTS_TEXT_LENGTH] if truncated else error_text
    sanitization_warnings = (
        [f"Input truncated from {len(error_text)} to {MAX_REQUIREMENTS_TEXT_LENGTH} characters"]
        if truncated
        else []
    )
    logger.info(
        f"Diagnosing pasted error text ({len(text)} chars)"
        + (f" against config {config_path}" if config_path else "")
    )

    # Containment: config_path is untrusted tool input that gets opened and
    # schema-validated. Restrict it to the generated-config output base (+
    # MDAA_ALLOWED_CONFIG_DIRS); an out-of-bounds path is ignored (text-only
    # classification) rather than allowing arbitrary host file reads (CWE-22).
    config_allowed = True
    safe_config_path: Path | None = None
    if config_path:
        try:
            safe_config_path = resolve_within_base(config_path, get_allowed_config_dirs())
        except ValueError as e:
            config_allowed = False
            logger.warning(
                f"config_path '{config_path}' is outside allowed directories; "
                f"classifying text only: {e}"
            )

    config: dict[str, Any] = {}
    # Use the resolved path (not the raw config_path) for every actual file
    # access below, so the path that was authorized by resolve_within_base is
    # the exact path checked/opened — otherwise a symlink or '..' component
    # could make the authorization decision and the actual file access
    # diverge (CWE-367/CWE-706/CWE-22).
    config_exists = config_allowed and safe_config_path is not None and safe_config_path.exists()
    if config_path and config_allowed and not config_exists:
        logger.warning(f"config_path '{config_path}' does not exist; classifying text only.")
    elif config_exists and safe_config_path is not None:
        config = _load_config(str(safe_config_path))

    # 1. Classify the pasted error text (reused pure classifier, no synth).
    findings: list[dict[str, Any]] = _parse_errors(text, config)
    config_label = config_path or "the mdaa.yaml"
    for finding in findings:
        finding["source"] = "error_text"
        finding["proposed_fix"] = _proposed_fix(finding, config_label)

    # 2. Corroborate with the in-process schema validator when a config is given.
    validator_findings: list[dict[str, Any]] = []
    if config_exists and safe_config_path is not None:
        try:
            validator_findings = _validator_findings(str(safe_config_path), repo_location)
        except Exception as e:  # noqa: BLE001 - corroboration must never crash the tool
            logger.warning(f"Schema corroboration failed: {e}")

    merged = findings + validator_findings

    return {
        "status": "success",
        "input_modality": "error_text",
        "config_path": config_path or None,
        "config_validated": config_exists,
        "sanitization": {
            "was_modified": truncated,
            "warnings": sanitization_warnings,
        },
        "findings": merged,
        "finding_count": len(merged),
        "message": (
            "No issues could be classified from the pasted text."
            if not merged
            else f"Classified {len(merged)} issue(s) from the pasted error"
            + (" and schema validation." if validator_findings else " text.")
        ),
    }
