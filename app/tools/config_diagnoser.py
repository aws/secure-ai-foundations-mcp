# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Diagnose a failing mdaa.yaml.

Runs Secure AI Foundations CLI synth, parses the error output, and maps each error to the
offending module / field using the SchemaManager. Pairs with validate_config
(binary pass/fail) and check_config_completeness (pre-synth static checks).
"""

import contextlib
import os
import re
import signal
import subprocess
from pathlib import Path
from typing import Any

import yaml
from loguru import logger

from app.tools.config_validator import (
    _synth_toolchain_available,
    synth_command,
    synth_env,
    synth_workdir,
)
from app.utils.utils import (
    get_allowed_config_dirs,
    get_output_base_dir,
    resolve_within_base,
)
from ingestion.module_index import get_module_index
from ingestion.schema_manager import get_schema_manager

_MODULE_REF_PATTERN = re.compile(r"@aws-mdaa/[a-z0-9\-]+")
_FIELD_PATTERN = re.compile(
    r"(?:property|field|key|required)\s+['\"]?([a-zA-Z_][a-zA-Z0-9_]*)['\"]?",
    re.IGNORECASE,
)
_LINE_PATTERN = re.compile(r"(?:line|at line)\s+(\d+)", re.IGNORECASE)

# Field-name extraction, most-specific first. The plain _FIELD_PATTERN can capture
# the noun "property" out of "required property 'roles'"; these quoted-identifier
# patterns pull the ACTUAL field name for the common phrasings (both the Secure AI Foundations CLI's
# "missing required property 'X'" and jsonschema's "'X' is a required property").
_QUOTED_REQUIRED_FIELD_PATTERNS = [
    re.compile(
        r"required\s+(?:property|field|key)\s+['\"]([a-zA-Z_][a-zA-Z0-9_]*)['\"]",
        re.IGNORECASE,
    ),
    re.compile(
        r"['\"]([a-zA-Z_][a-zA-Z0-9_]*)['\"]\s+is\s+a\s+required\s+property",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:property|field|key)\s+['\"]([a-zA-Z_][a-zA-Z0-9_]*)['\"]",
        re.IGNORECASE,
    ),
]


def _extract_field_name(block: str) -> str | None:
    """Extract the offending field name from an error block.

    Prefers an explicitly quoted property/field name over the looser
    ``_FIELD_PATTERN`` (which can otherwise capture the noun "property").
    """
    for pattern in _QUOTED_REQUIRED_FIELD_PATTERNS:
        match = pattern.search(block)
        if match:
            return match.group(1)
    fallback = _FIELD_PATTERN.search(block)
    return fallback.group(1) if fallback else None


def diagnose_config(config_path: str = "", timeout: int = 300) -> dict[str, Any]:
    """
    Synth the config and return structured findings per error.

    Each finding: {category, raw_message, module?, field?, suggestion, line?}.
    Categories: module_not_found, missing_required_field, schema_violation,
    dependency_error, env_error, unknown.
    """
    target = _resolve_config_path(config_path)
    if not target:
        return {
            "status": "error",
            "message": "No configuration found. Pass config_path or generate one first.",
        }

    # Containment: config_path is untrusted tool input and is opened AND passed to
    # the `npx @aws-mdaa/cli synth` subprocess. Restrict it to the generated-config
    # output base (+ MDAA_ALLOWED_CONFIG_DIRS) so a model cannot target arbitrary
    # host files via absolute/'..' paths (CWE-22).
    try:
        config_file = resolve_within_base(target, get_allowed_config_dirs())
    except ValueError as e:
        logger.error(f"config_path outside allowed directories: {e}")
        return {"status": "error", "message": f"config_path is not permitted: {e}"}

    if not config_file.exists():
        return {"status": "error", "message": f"Config file not found: {config_file}"}

    logger.info(f"Diagnosing config at {config_file}")

    # Be honest about the toolchain: synth can only diagnose real CDK errors when
    # Node 20 + @aws-mdaa/cli are present. In constrained environments (e.g.
    # AgentCore) the toolchain is absent — report that clearly rather than
    # surfacing a generic synth "failure" finding. Mirrors validate_config.
    if not _synth_toolchain_available():
        logger.info(
            "Synth toolchain (npx @aws-mdaa/cli) not available; reporting synth as "
            "unavailable rather than a failure."
        )
        return {
            "status": "success",
            "config_path": str(config_file),
            "passed": None,
            "synth_available": False,
            "findings": [],
            "message": (
                "Synth toolchain unavailable — install Node 20 + @aws-mdaa/cli to run "
                "Secure AI Foundations CLI synth diagnostics. Static checks (validate_config, "
                "check_config_completeness) still apply."
            ),
        }

    synth_result = _run_synth(config_file, timeout=timeout)

    if synth_result["passed"]:
        return {
            "status": "success",
            "config_path": str(config_file),
            "passed": True,
            "synth_available": True,
            "findings": [],
            "message": "Secure AI Foundations CLI synth passed — no issues detected.",
        }

    try:
        with open(config_file, encoding="utf-8") as f:
            config = yaml.safe_load(f) or {}
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        # Synth has already run; config here is only for classification context, so
        # degrade to {} on an unreadable/non-UTF-8/malformed file rather than
        # propagating.
        config = {}

    findings = _parse_errors(synth_result["output"], config)

    return {
        "status": "success",
        "config_path": str(config_file),
        "passed": False,
        "synth_available": True,
        "exit_code": synth_result["exit_code"],
        "findings": findings,
        "raw_output_tail": synth_result["output"][-2000:],
    }


def _resolve_config_path(config_path: str) -> str:
    if config_path:
        return config_path
    generated = Path(get_output_base_dir())
    if not generated.exists():
        return ""
    candidates = list(generated.glob("*/mdaa.yaml")) + list(generated.glob("mdaa.yaml"))
    if not candidates:
        return ""
    return str(max(candidates, key=lambda p: p.stat().st_mtime))


_MAX_SYNTH_OUTPUT_CHARS = 1_000_000  # 1 MB cap on captured synth output


def _run_synth(config_file: Path, timeout: int) -> dict[str, Any]:
    # Run synth in its own process group so a timeout can kill the
    # whole tree (node/cdk grandchildren), not just the direct `npx` child.
    # subprocess.run(timeout=...) only ever terminates the child it spawned,
    # leaving any descendants it forked running after this function returns.
    try:
        with synth_workdir() as workdir:
            return _run_synth_in(config_file, timeout, workdir)
    except FileNotFoundError:
        return {
            "passed": False,
            "exit_code": -1,
            "output": "npx or @aws-mdaa/cli not found. Install Node.js and Secure AI Foundations CLI.",
        }


def _run_synth_in(config_file: Path, timeout: int, workdir: str) -> dict[str, Any]:
    proc = subprocess.Popen(
        synth_command(str(config_file.absolute())),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
        cwd=workdir,
        env=synth_env(),
    )
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        with contextlib.suppress(Exception):
            proc.communicate(timeout=5)
        return {
            "passed": False,
            "exit_code": -2,
            "output": f"Secure AI Foundations CLI synth timed out after {timeout}s.",
        }
    combined = (stderr or "") + "\n" + (stdout or "")
    combined = combined.strip()[:_MAX_SYNTH_OUTPUT_CHARS]
    return {
        "passed": proc.returncode == 0,
        "exit_code": proc.returncode,
        "output": combined,
    }


def _parse_errors(output: str, config: dict[str, Any]) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    schema_manager = get_schema_manager()
    module_index = get_module_index()

    blocks = [b.strip() for b in re.split(r"\n(?=Error|error:|ERROR)", output) if b.strip()]
    if not blocks:
        blocks = [output.strip()]

    for block in blocks:
        finding = _classify(block, schema_manager, module_index, config)
        if finding:
            findings.append(finding)

    return findings[:20]


def _classify(
    block: str, schema_manager, module_index, config: dict[str, Any]
) -> dict[str, Any] | None:
    lowered = block.lower()

    module_ref = None
    match = _MODULE_REF_PATTERN.search(block)
    if match:
        module_ref = match.group(0)

    line_no = None
    line_match = _LINE_PATTERN.search(block)
    if line_match:
        line_no = int(line_match.group(1))

    finding: dict[str, Any] = {
        "raw_message": block[:500],
    }
    if module_ref:
        finding["module"] = module_ref
    if line_no:
        finding["line"] = line_no

    if "cannot find module" in lowered or "module not found" in lowered:
        finding["category"] = "module_not_found"
        finding["suggestion"] = (
            f"Module {module_ref or 'referenced'} is not installed or misspelled. "
            "Run `npm install` or verify the module name in the index."
        )
        return finding

    if "node v" in lowered and "tested with" in lowered:
        finding["category"] = "env_error"
        finding["suggestion"] = "Switch to Node.js v20.x (Secure AI Foundations requires it)."
        return finding

    if "cloud assembly schema version mismatch" in lowered:
        finding["category"] = "env_error"
        finding["suggestion"] = "Upgrade CDK CLI: `npm install -g aws-cdk@latest`."
        return finding

    if "enoent" in lowered or "no such file" in lowered:
        finding["category"] = "missing_file"
        finding["suggestion"] = (
            "A file referenced in module_configs does not exist. "
            "Check relative paths from the main mdaa.yaml."
        )
        return finding

    # Match both the Secure AI Foundations CLI phrasing ("missing required property 'X'") and the
    # jsonschema phrasing ("'X' is a required property"). The latter contains
    # "required" but neither "missing" nor "must have", so it must be gated
    # explicitly or it falls through to category="unknown".
    if "required" in lowered and (
        "missing" in lowered or "must have" in lowered or "is a required property" in lowered
    ):
        field_name = _extract_field_name(block)
        finding["category"] = "missing_required_field"
        if field_name:
            finding["field"] = field_name
        if module_ref and field_name and schema_manager:
            schema = schema_manager.get_schema(module_ref)
            if schema:
                desc = schema.field_descriptions.get(field_name, "")
                finding["suggestion"] = (
                    f"Add '{field_name}' to {module_ref} config"
                    + (f" — {desc}" if desc else "")
                    + ". Use add_module_to_config or edit the YAML directly."
                )
                return finding
        finding["suggestion"] = "Fill in the missing required field reported above."
        return finding

    if "schema" in lowered and ("violation" in lowered or "invalid" in lowered):
        finding["category"] = "schema_violation"
        finding["suggestion"] = (
            "A field value does not match the module schema. "
            "Use get_schema to inspect the expected types."
        )
        return finding

    if "circular" in lowered or "dependency" in lowered:
        finding["category"] = "dependency_error"
        finding["suggestion"] = "Dependency graph issue — review module references."
        return finding

    if not block.strip():
        return None

    finding["category"] = "unknown"
    finding["suggestion"] = (
        "Could not classify this error automatically. See raw_message for the CDK output."
    )
    return finding
