# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
MCP tool wrappers for editing an existing mdaa.yaml.

Three deterministic tools:
- add_module_to_config: resolve deps, generate schema-based config, merge
- remove_module_from_config: delete a module (refuses if dependents exist)
- check_config_completeness: missing required fields + unresolved placeholders
"""

from pathlib import Path
from typing import Any

from loguru import logger

from app.engines.config_editor import ConfigEditor
from app.utils.utils import get_allowed_config_dirs, resolve_within_base
from ingestion.module_index import get_module_index
from ingestion.schema_manager import get_schema_manager


def _validate_config_path(config_path: str) -> Path | dict[str, Any]:
    """Contain an untrusted config_path to the generated-config output base.

    add/remove/check accept config_path directly from MCP tool arguments and pass
    it to filesystem read/modify operations. Restrict it to the generated_config
    area so a malicious path (absolute or '../' traversal) cannot read or edit
    arbitrary YAML files elsewhere on the host (CWE-22).

    Returns the RESOLVED (symlink/'..'-expanded) Path on success — callers must
    pass this resolved value into the engine, not the original config_path
    string, so the path that was authorized is identical to the path opened/
    written (otherwise a symlink swap between check and use could divert the
    engine's file I/O outside the allowed base; CWE-367/CWE-706).
    """
    try:
        return resolve_within_base(config_path, get_allowed_config_dirs())
    except ValueError as e:
        return {
            "status": "error",
            "config_path": config_path,
            "errors": [f"config_path is not permitted: {e}"],
        }


def _editor() -> tuple[ConfigEditor | None, dict[str, Any] | None]:
    module_index = get_module_index()
    schema_manager = get_schema_manager()
    if not module_index or not module_index.is_initialized():
        return None, {
            "status": "error",
            "message": "Module index not initialized. Restart with --repo-location.",
        }
    if not schema_manager or not schema_manager.is_initialized():
        return None, {
            "status": "error",
            "message": "Schema manager not initialized. Restart with --repo-location.",
        }
    return ConfigEditor(module_index, schema_manager), None


def add_module_to_config(
    config_path: str,
    module: str,
    options: dict[str, Any] | None = None,
    include_dependencies: bool = True,
) -> dict[str, Any]:
    safe_path = _validate_config_path(config_path)
    if isinstance(safe_path, dict):
        return safe_path
    editor, err = _editor()
    if err:
        return err
    assert editor is not None
    result = editor.add_module(
        config_path=str(safe_path),
        module=module,
        options=options or {},
        include_dependencies=include_dependencies,
    )
    logger.info(f"add_module_to_config: success={result.success} added={result.added_modules}")
    return {
        "status": "success" if result.success else "error",
        "config_path": result.config_path,
        "added_modules": result.added_modules,
        "skipped_modules": result.skipped_modules,
        "placeholders_needed": result.placeholders_needed,
        "diff": result.diff,
        "warnings": result.warnings,
        "errors": result.errors,
    }


def remove_module_from_config(config_path: str, module: str) -> dict[str, Any]:
    safe_path = _validate_config_path(config_path)
    if isinstance(safe_path, dict):
        return safe_path
    editor, err = _editor()
    if err:
        return err
    assert editor is not None
    result = editor.remove_module(config_path=str(safe_path), module=module)
    logger.info(
        f"remove_module_from_config: success={result.success} removed={result.removed_modules}"
    )
    return {
        "status": "success" if result.success else "error",
        "config_path": result.config_path,
        "removed_modules": result.removed_modules,
        "diff": result.diff,
        "errors": result.errors,
    }


def check_config_completeness(config_path: str) -> dict[str, Any]:
    safe_path = _validate_config_path(config_path)
    if isinstance(safe_path, dict):
        return safe_path
    editor, err = _editor()
    if err:
        return err
    assert editor is not None
    report = editor.check_completeness(config_path=str(safe_path))
    return {
        "status": "success",
        "config_path": report.config_path,
        "is_complete": report.is_complete,
        "missing_required_fields": report.missing_required_fields,
        "unresolved_placeholders": report.unresolved_placeholders,
        "unknown_modules": report.unknown_modules,
        "warnings": report.warnings,
    }
