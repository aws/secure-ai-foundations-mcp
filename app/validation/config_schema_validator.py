# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
In-process JSON Schema validator for Secure AI Foundations module configurations.

Unlike ``config_validator.py`` (which shells out to ``cdk synth``) and the
shallow top-level parsing in ``ingestion/schema_manager.py``, this module loads
each module's *full* JSON Schema (``<repo>/schemas/@aws-mdaa/<short>.json``) and
validates the module's merged config against it using the ``jsonschema`` library.

The Secure AI Foundations schema files are self-contained: every ``$ref`` is internal to the
document (``#/definitions/...``), so a standard validator resolves them with no
external resolver.

Generated configs routinely contain *pending* values the user has not filled in
yet: string placeholders (``${VAR}`` / ``<YOUR_X>``) and empty typed sentinels
(``[]`` / ``{}``) standing in for fields awaiting real values. These must NOT be
reported as schema violations. The validator pre-processes the config to
neutralize pending leaves, records them separately, and only reports genuine
structural problems (unknown properties under ``additionalProperties: false``,
wrong types on concrete values, invalid enums, and required keys that are not
represented at all).
"""

from __future__ import annotations

import copy
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

# jsonschema is a direct dependency (see pyproject.toml). Import lazily-friendly
# names so the module still imports even if a future refactor swaps the backend.
from jsonschema import Draft7Validator, Draft202012Validator
from jsonschema.exceptions import ValidationError
from jsonschema.protocols import Validator
from jsonschema.validators import validator_for
from loguru import logger

# --------------------------------------------------------------------------- #
# Severities
# --------------------------------------------------------------------------- #
SEVERITY_VIOLATION = "violation"
SEVERITY_PENDING = "pending"
SEVERITY_INFO = "info"

# Pending-value kinds (recorded on the finding message for clarity).
_KIND_PLACEHOLDER = "pending_placeholder"
_KIND_EMPTY_SENTINEL = "pending_empty"

# Placeholder detection patterns (aligned with app/validation/placeholder_resolver.py).
_DOLLAR_BRACE_PATTERN = re.compile(r"\$\{[^}]*\}")
_ANGLE_BRACKET_PATTERN = re.compile(r"<[^>]+>")

# Extract the offending property name out of a jsonschema "required" message,
# e.g. "'organization' is a required property".
_REQUIRED_PROP_PATTERN = re.compile(r"^'([^']+)' is a required property")

# Sentinel used while neutralizing the config to mark a leaf that should be
# dropped before validation (it is pending, not a real value).
_DROP = object()


# --------------------------------------------------------------------------- #
# Data model
# --------------------------------------------------------------------------- #
@dataclass
class SchemaFinding:
    """A single finding produced while validating one module's config."""

    module: str
    """The module key as it appears in mdaa.yaml (e.g. ``datalake``)."""
    module_path: str
    """The Secure AI Foundations module path (e.g. ``@aws-mdaa/datalake``)."""
    field_path: str
    """Dotted / indexed path to the field, relative to the module config root."""
    message: str
    severity: str
    """One of ``violation``, ``pending``, ``info``."""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ModuleValidationResult:
    """Validation outcome for a single module in the config."""

    module: str
    module_path: str
    schema_path: str | None = None
    violations: list[SchemaFinding] = field(default_factory=list)
    pending: list[SchemaFinding] = field(default_factory=list)
    info: list[SchemaFinding] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return not self.violations

    def to_dict(self) -> dict[str, Any]:
        return {
            "module": self.module,
            "module_path": self.module_path,
            "schema_path": self.schema_path,
            "is_valid": self.is_valid,
            "violations": [f.to_dict() for f in self.violations],
            "pending": [f.to_dict() for f in self.pending],
            "info": [f.to_dict() for f in self.info],
        }


@dataclass
class ConfigValidationReport:
    """Aggregate report across every module referenced in the main config."""

    config_path: str
    modules: list[ModuleValidationResult] = field(default_factory=list)
    violations: list[SchemaFinding] = field(default_factory=list)
    pending: list[SchemaFinding] = field(default_factory=list)
    info: list[SchemaFinding] = field(default_factory=list)
    error: str | None = None
    """Set when the whole config could not be processed (bad YAML, no modules...)."""

    @property
    def is_valid(self) -> bool:
        return self.error is None and not self.violations

    def to_dict(self) -> dict[str, Any]:
        return {
            "config_path": self.config_path,
            "is_valid": self.is_valid,
            "error": self.error,
            "violations": [f.to_dict() for f in self.violations],
            "pending": [f.to_dict() for f in self.pending],
            "info": [f.to_dict() for f in self.info],
            "modules": [m.to_dict() for m in self.modules],
        }


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def validate_config_file(
    config_path: str | Path,
    repo_location: str | Path,
    schema_manager: Any | None = None,
) -> ConfigValidationReport:
    """Validate a main ``mdaa.yaml`` (and its referenced module configs).

    Args:
        config_path: Path to the main ``mdaa.yaml`` file.
        repo_location: Path to the Secure AI Foundations repo (contains ``schemas/@aws-mdaa/``).
        schema_manager: Optional ``SchemaManager`` instance; if it tracks a
            ``schema_path`` for a module that path is reused, otherwise the
            schema file is located by convention.

    Returns:
        A :class:`ConfigValidationReport`. Never raises.
    """
    config_file = Path(config_path)
    report = ConfigValidationReport(config_path=str(config_file))

    if not config_file.exists():
        report.error = f"Configuration file not found: {config_file}"
        logger.warning(report.error)
        return report

    try:
        with open(config_file, encoding="utf-8") as f:
            config = yaml.safe_load(f)
    except yaml.YAMLError as e:
        report.error = f"Invalid YAML in {config_file}: {e}"
        logger.warning(report.error)
        return report
    except Exception as e:  # pragma: no cover - unexpected IO error
        report.error = f"Failed to read {config_file}: {e}"
        logger.warning(report.error)
        return report

    if not isinstance(config, dict):
        report.error = f"Configuration is not a mapping: {config_file}"
        logger.warning(report.error)
        return report

    return validate_parsed_config(
        config,
        base_dir=config_file.parent,
        repo_location=repo_location,
        schema_manager=schema_manager,
        config_path=str(config_file),
    )


def validate_parsed_config(
    config: dict[str, Any],
    base_dir: str | Path,
    repo_location: str | Path,
    schema_manager: Any | None = None,
    config_path: str = "",
) -> ConfigValidationReport:
    """Validate an already-parsed main config plus its base directory.

    Args:
        config: The parsed main ``mdaa.yaml`` mapping.
        base_dir: Directory the ``module_configs`` file paths are relative to
            (normally the directory containing the main ``mdaa.yaml``).
        repo_location: Path to the Secure AI Foundations repo.
        schema_manager: Optional ``SchemaManager`` instance.
        config_path: Optional label for the report.

    Returns:
        A :class:`ConfigValidationReport`. Never raises.
    """
    base = Path(base_dir)
    repo = Path(repo_location)
    report = ConfigValidationReport(config_path=config_path or str(base / "mdaa.yaml"))

    try:
        modules = list(_iter_modules(config))
    except Exception as e:  # pragma: no cover - defensive
        report.error = f"Failed to enumerate modules: {e}"
        logger.warning(report.error)
        return report

    if not modules:
        report.error = "No modules found in configuration."
        logger.info(report.error)
        return report

    for module_key, entry in modules:
        try:
            result = _validate_module(module_key, entry, base, repo, schema_manager)
        except Exception as e:  # pragma: no cover - defensive, never escape
            logger.warning(f"Unexpected error validating module '{module_key}': {e}")
            result = ModuleValidationResult(
                module=module_key,
                module_path=str(entry.get("module_path", "")) if isinstance(entry, dict) else "",
            )
            result.info.append(
                SchemaFinding(
                    module=module_key,
                    module_path=result.module_path,
                    field_path="(root)",
                    message=f"Skipped validation due to internal error: {e}",
                    severity=SEVERITY_INFO,
                )
            )
        report.modules.append(result)
        report.violations.extend(result.violations)
        report.pending.extend(result.pending)
        report.info.extend(result.info)

    logger.info(
        f"Schema validation complete for {report.config_path}: "
        f"{len(report.violations)} violation(s), {len(report.pending)} pending, "
        f"{len(report.info)} info across {len(report.modules)} module(s)."
    )
    return report


# --------------------------------------------------------------------------- #
# Module iteration
# --------------------------------------------------------------------------- #
def _iter_modules(config: dict[str, Any]):
    """Yield ``(module_key, entry_dict)`` for every module in the config.

    Supports both the flat top-level ``modules`` map and the nested
    ``domains -> environments -> modules`` layout used by generated configs.
    """
    top = config.get("modules")
    if isinstance(top, dict):
        for key, entry in top.items():
            if isinstance(entry, dict):
                yield key, entry

    domains = config.get("domains")
    if isinstance(domains, dict):
        for domain in domains.values():
            if not isinstance(domain, dict):
                continue
            envs = domain.get("environments")
            if not isinstance(envs, dict):
                continue
            for env in envs.values():
                if not isinstance(env, dict):
                    continue
                mods = env.get("modules")
                if not isinstance(mods, dict):
                    continue
                for key, entry in mods.items():
                    if isinstance(entry, dict):
                        yield key, entry


# --------------------------------------------------------------------------- #
# Per-module validation
# --------------------------------------------------------------------------- #
def _validate_module(
    module_key: str,
    entry: dict[str, Any],
    base_dir: Path,
    repo: Path,
    schema_manager: Any | None,
) -> ModuleValidationResult:
    module_path = str(entry.get("module_path", "") or "")
    result = ModuleValidationResult(module=module_key, module_path=module_path)

    if not module_path:
        result.info.append(
            _info(module_key, module_path, "Module entry has no 'module_path'; skipped.")
        )
        return result

    # 1. Resolve the raw JSON Schema file.
    schema_path = _resolve_schema_path(module_path, repo, schema_manager)
    if schema_path is None or not schema_path.exists():
        result.info.append(
            _info(
                module_key,
                module_path,
                f"No schema available for '{module_path}'; skipped schema validation.",
            )
        )
        return result
    result.schema_path = str(schema_path)

    try:
        with open(schema_path, encoding="utf-8") as f:
            schema = json.load(f)
    except Exception as e:
        result.info.append(
            _info(module_key, module_path, f"Could not read schema {schema_path}: {e}")
        )
        return result

    # 2. Load and merge the module's config (inline + referenced files).
    merged, had_source = _load_module_config(module_key, entry, base_dir, result)
    if not had_source:
        result.info.append(
            _info(
                module_key,
                module_path,
                "No config provided for module (deploys with schema/module defaults); "
                "skipped schema validation.",
            )
        )
        return result

    # 3. Neutralize pending values, then validate the cleaned structure.
    pending_paths: set[tuple[Any, ...]] = set()
    cleaned = _neutralize(merged, (), module_key, module_path, result.pending, pending_paths)
    if cleaned is _DROP:
        cleaned = {}

    _run_schema_validation(module_key, module_path, schema, cleaned, pending_paths, result)
    return result


def _resolve_schema_path(module_path: str, repo: Path, schema_manager: Any | None) -> Path | None:
    """Locate the raw JSON Schema file for a module.

    Prefers a ``schema_path`` tracked by the ``SchemaManager`` if available,
    otherwise falls back to the ``<repo>/schemas/@aws-mdaa/<short>.json``
    convention.
    """
    if schema_manager is not None:
        try:
            meta = schema_manager.get_schema(module_path)
            if meta is not None and getattr(meta, "schema_path", None):
                candidate = Path(meta.schema_path)
                if candidate.exists():
                    return candidate
        except Exception as e:  # pragma: no cover - defensive
            logger.debug(f"SchemaManager lookup failed for {module_path}: {e}")

    short = module_path.replace("@aws-mdaa/", "").strip("/")
    return repo / "schemas" / "@aws-mdaa" / f"{short}.json"


def _load_module_config(
    module_key: str,
    entry: dict[str, Any],
    base_dir: Path,
    result: ModuleValidationResult,
) -> tuple[dict[str, Any], bool]:
    """Merge the module's inline config with each referenced config file.

    Returns ``(merged_config, had_any_source)``. Missing / unreadable referenced
    files are recorded as violations. ``had_any_source`` is False when the
    module declares neither inline data nor any config file.
    """
    merged: dict[str, Any] = {}
    had_source = False
    module_path = result.module_path

    inline = entry.get("module_config_data")
    if isinstance(inline, dict):
        had_source = True
        merged.update(copy.deepcopy(inline))

    configs = entry.get("module_configs")
    if isinstance(configs, list):
        # module_configs entries are untrusted (caller-influenced YAML);
        # contain every reference to base_dir so an absolute path, '../'
        # traversal or escaping symlink cannot read files outside it (CWE-22).
        base = Path(base_dir).resolve()
        for ref in configs:
            if not isinstance(ref, str):
                continue
            had_source = True
            cfg_file = (base_dir / ref).resolve()
            if not cfg_file.is_relative_to(base):
                logger.warning(f"Ignoring module_configs reference outside config dir: {ref}")
                result.violations.append(
                    _violation(
                        module_key,
                        module_path,
                        "(file)",
                        f"Referenced config file is outside the config directory: {ref}",
                    )
                )
                continue
            if not cfg_file.exists():
                result.violations.append(
                    _violation(
                        module_key,
                        module_path,
                        "(file)",
                        f"Referenced config file not found: {ref}",
                    )
                )
                continue
            try:
                with open(cfg_file, encoding="utf-8") as f:
                    loaded = yaml.safe_load(f)
            except yaml.YAMLError as e:
                result.violations.append(
                    _violation(module_key, module_path, "(file)", f"Invalid YAML in {ref}: {e}")
                )
                continue
            except Exception as e:  # pragma: no cover - unexpected IO error
                result.violations.append(
                    _violation(module_key, module_path, "(file)", f"Failed to read {ref}: {e}")
                )
                continue
            if isinstance(loaded, dict):
                merged.update(loaded)
            elif loaded is not None:
                result.violations.append(
                    _violation(
                        module_key,
                        module_path,
                        "(file)",
                        f"Config file {ref} is not a mapping (got {type(loaded).__name__}).",
                    )
                )

    return merged, had_source


# --------------------------------------------------------------------------- #
# Placeholder / sentinel neutralization
# --------------------------------------------------------------------------- #
def _is_placeholder_string(value: str) -> bool:
    """True if the string contains an unresolved placeholder token.

    Covers pure placeholders (``${VAR}`` / ``<YOUR_X>``) as well as strings that
    embed one (e.g. ``arn:aws:iam::${ACCOUNT}:role/x``); in both cases the value
    is awaiting resolution and must not be checked for type/pattern/enum.
    """
    return bool(_DOLLAR_BRACE_PATTERN.search(value) or _ANGLE_BRACKET_PATTERN.search(value))


def _neutralize(
    node: Any,
    path: tuple[Any, ...],
    module_key: str,
    module_path: str,
    pending: list[SchemaFinding],
    pending_paths: set[tuple[Any, ...]],
) -> Any:
    """Recursively strip pending leaves, recording them as pending findings.

    Returns the cleaned node, or the ``_DROP`` sentinel if the whole node is
    pending (a placeholder string, or an empty ``[]`` / ``{}`` sentinel).
    """
    if isinstance(node, str):
        if _is_placeholder_string(node):
            _record_pending(
                module_key,
                module_path,
                path,
                pending,
                pending_paths,
                _KIND_PLACEHOLDER,
                f"Unresolved placeholder '{node}' — value pending.",
            )
            return _DROP
        return node

    if isinstance(node, dict):
        if not node:
            _record_pending(
                module_key,
                module_path,
                path,
                pending,
                pending_paths,
                _KIND_EMPTY_SENTINEL,
                "Empty object '{}' — value pending.",
            )
            return _DROP
        cleaned: dict[str, Any] = {}
        for key, value in node.items():
            child = _neutralize(
                value, path + (key,), module_key, module_path, pending, pending_paths
            )
            if child is not _DROP:
                cleaned[key] = child
        if not cleaned:
            # Every key was pending; treat the whole object as pending so it does
            # not trigger required/property violations against an empty shell.
            _record_pending(
                module_key,
                module_path,
                path,
                pending,
                pending_paths,
                _KIND_EMPTY_SENTINEL,
                "Object holds only pending values.",
            )
            return _DROP
        return cleaned

    if isinstance(node, list):
        if not node:
            _record_pending(
                module_key,
                module_path,
                path,
                pending,
                pending_paths,
                _KIND_EMPTY_SENTINEL,
                "Empty array '[]' — value pending.",
            )
            return _DROP
        cleaned_list: list[Any] = []
        for idx, item in enumerate(node):
            child = _neutralize(
                item, path + (idx,), module_key, module_path, pending, pending_paths
            )
            if child is not _DROP:
                cleaned_list.append(child)
        if not cleaned_list:
            # Every element was pending; treat the whole array as pending.
            _record_pending(
                module_key,
                module_path,
                path,
                pending,
                pending_paths,
                _KIND_EMPTY_SENTINEL,
                "Array holds only pending values.",
            )
            return _DROP
        return cleaned_list

    # int / float / bool / None: concrete, keep as-is.
    return node


def _record_pending(
    module_key: str,
    module_path: str,
    path: tuple[Any, ...],
    pending: list[SchemaFinding],
    pending_paths: set[tuple[Any, ...]],
    kind: str,
    message: str,
) -> None:
    pending_paths.add(path)
    pending.append(
        SchemaFinding(
            module=module_key,
            module_path=module_path,
            field_path=_format_path(path),
            message=f"[{kind}] {message}",
            severity=SEVERITY_PENDING,
        )
    )


# --------------------------------------------------------------------------- #
# Schema validation
# --------------------------------------------------------------------------- #
def _select_validator(schema: dict[str, Any]) -> Validator:
    """Instantiate a validator, honoring the schema's ``$schema`` draft.

    Defaults to Draft 2020-12; falls back to Draft 7 when the schema declares it
    or when the schema is not valid under 2020-12.
    """
    dollar = str(schema.get("$schema", ""))
    if "draft-07" in dollar or "draft7" in dollar:
        return Draft7Validator(schema)
    if "2020-12" in dollar:
        return Draft202012Validator(schema)

    cls = validator_for(schema, default=Draft202012Validator)
    try:
        cls.check_schema(schema)
        return cls(schema)
    except Exception:
        logger.debug("Schema not valid under detected/default draft; falling back to Draft7.")
        return Draft7Validator(schema)


def _run_schema_validation(
    module_key: str,
    module_path: str,
    schema: dict[str, Any],
    cleaned: dict[str, Any],
    pending_paths: set[tuple[Any, ...]],
    result: ModuleValidationResult,
) -> None:
    try:
        validator = _select_validator(schema)
        errors = list(validator.iter_errors(cleaned))
    except Exception as e:
        # As a last resort, retry with Draft7 before giving up.
        try:
            errors = list(Draft7Validator(schema).iter_errors(cleaned))
        except Exception:
            result.info.append(
                _info(module_key, module_path, f"Could not run schema validation: {e}")
            )
            return

    seen: set[tuple[str, str]] = set()
    for err in errors:
        if _is_pending_required_error(err, pending_paths):
            continue
        field_path = _format_path(tuple(err.absolute_path))
        message = _clean_message(err)
        dedupe_key = (field_path, message)
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        result.violations.append(_violation(module_key, module_path, field_path, message))


def _is_pending_required_error(err: ValidationError, pending_paths: set[tuple[Any, ...]]) -> bool:
    """True if a "required" error refers to a key we dropped as pending.

    When an empty sentinel or placeholder stood in for a required field we
    already removed it (and recorded it as pending), so jsonschema then reports
    the parent object as missing that property. That is not a real violation.
    """
    if err.validator != "required":
        return False
    match = _REQUIRED_PROP_PATTERN.match(err.message)
    if not match:
        return False
    missing = match.group(1)
    parent = tuple(err.absolute_path)
    return (parent + (missing,)) in pending_paths


def _clean_message(err: ValidationError) -> str:
    """Produce a concise, readable message from a jsonschema error."""
    msg = err.message
    # jsonschema embeds the full instance/definition dump for some validators
    # (e.g. anyOf/oneOf); keep the message readable by trimming very long ones.
    if len(msg) > 500:
        msg = msg[:500] + " ..."
    return msg


def _format_path(parts: tuple[Any, ...]) -> str:
    """Format a path of keys/indices as ``a.b[0].c`` (``(root)`` if empty)."""
    out = ""
    for part in parts:
        if isinstance(part, int):
            out += f"[{part}]"
        else:
            out += ("." if out else "") + str(part)
    return out or "(root)"


# --------------------------------------------------------------------------- #
# Finding helpers
# --------------------------------------------------------------------------- #
def _violation(module: str, module_path: str, field_path: str, message: str) -> SchemaFinding:
    return SchemaFinding(
        module=module,
        module_path=module_path,
        field_path=field_path,
        message=message,
        severity=SEVERITY_VIOLATION,
    )


def _info(module: str, module_path: str, message: str) -> SchemaFinding:
    return SchemaFinding(
        module=module,
        module_path=module_path,
        field_path="(root)",
        message=message,
        severity=SEVERITY_INFO,
    )
