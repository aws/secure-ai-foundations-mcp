# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Config Editor for Secure AI Foundations mdaa.yaml files.

Deterministic, schema-driven edits over an existing generated mdaa.yaml:
- Add a module (with transitive dependencies, schema-generated config)
- Remove a module (safely — refuses if other modules depend on it)
- Check completeness (missing required fields + unresolved placeholders)

No LLM calls. All primitives reused from existing engines.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from loguru import logger
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError as RuamelYAMLError

from app.engines.dependency_resolver import DependencyResolver
from app.engines.schema_config_generator import SchemaConfigGenerator
from app.utils.module_constants import is_internal_module
from app.validation.placeholder_resolver import PlaceholderDetector
from ingestion.module_index import ModuleIndex
from ingestion.schema_manager import SchemaManager


@dataclass
class EditResult:
    success: bool
    config_path: str
    diff: dict[str, Any] = field(default_factory=dict)
    added_modules: list[str] = field(default_factory=list)
    removed_modules: list[str] = field(default_factory=list)
    skipped_modules: list[str] = field(default_factory=list)
    placeholders_needed: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@dataclass
class CompletenessReport:
    config_path: str
    is_complete: bool
    missing_required_fields: dict[str, list[str]] = field(default_factory=dict)
    unresolved_placeholders: list[str] = field(default_factory=list)
    unknown_modules: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class ConfigEditor:
    """
    Edits an existing mdaa.yaml by composing the deterministic engines:
    ModuleIndex, SchemaManager, DependencyResolver, SchemaConfigGenerator.

    ``config_path`` on every method below must already be the RESOLVED path
    returned by the caller's ``resolve_within_base`` containment check (see
    app/tools/config_editor_tool.py) — never a raw, un-canonicalized string.
    This engine performs the actual file I/O, so if the authorized path and
    the path opened/written here diverge (e.g. a symlink swapped in between),
    the containment check and the backend operation decide on different
    identifiers (CWE-367/CWE-706).
    """

    def __init__(self, module_index: ModuleIndex, schema_manager: SchemaManager):
        self.module_index = module_index
        self.schema_manager = schema_manager
        self.dependency_resolver = DependencyResolver(module_index)
        self.schema_generator = SchemaConfigGenerator(schema_manager)
        self.placeholder_detector = PlaceholderDetector()

        # Round-trip YAML engine used to load AND write the user's mdaa.yaml.
        # Round-trip mode preserves comments, key ordering, quoting, and
        # formatting so editing a heavily-commented starter-kit config (via
        # add_module/remove_module) does not discard those user-facing guides.
        self._yaml = YAML()  # default is round-trip ("rt") mode
        self._yaml.preserve_quotes = True
        # Avoid ruamel re-wrapping long scalar lines (which would reformat the
        # file even where the user made no change).
        self._yaml.width = 4096
        self._yaml.indent(mapping=2, sequence=4, offset=2)

    def add_module(
        self,
        config_path: str,
        module: str,
        options: dict[str, Any] | None = None,
        include_dependencies: bool = True,
    ) -> EditResult:
        """
        Add a module to an existing mdaa.yaml.

        Resolves dependencies, generates schema-based config for each new module,
        and writes the result back. Idempotent — modules already present are
        reported as skipped, not re-added.
        """
        full_name = self._canonicalize(module)
        if not full_name:
            return EditResult(
                success=False,
                config_path=config_path,
                errors=[f"Module '{module}' not found in index."],
            )

        config_file = Path(config_path)
        if not config_file.exists():
            return EditResult(
                success=False,
                config_path=config_path,
                errors=[f"Config file not found: {config_path}"],
            )

        try:
            with open(config_file) as f:
                config = self._yaml.load(f) or {}
        except RuamelYAMLError as e:
            return EditResult(success=False, config_path=config_path, errors=[f"Invalid YAML: {e}"])

        existing = self._list_existing_modules(config)

        if include_dependencies:
            dep_result = self.dependency_resolver.resolve_dependencies(
                [full_name], include_transitive=True
            )
            candidates = [m for m in dep_result.ordered_modules if not is_internal_module(m)]
            warnings = list(dep_result.warnings)
        else:
            candidates = [full_name]
            warnings = []

        added: list[str] = []
        skipped: list[str] = []
        errors: list[str] = []
        placeholders_needed: set[str] = set()
        domain = self._pick_domain_for(config, full_name)

        for mod_name in candidates:
            if mod_name in existing:
                skipped.append(mod_name)
                continue

            user_vals = options if mod_name == full_name and options else {}
            module_cfg = self.schema_generator.generate_module_config(
                mod_name, user_values=user_vals, include_optional=False
            )
            if module_cfg.validation_errors:
                errors.extend(f"{mod_name}: {e}" for e in module_cfg.validation_errors)
                continue

            self._insert_module(config, domain, mod_name, module_cfg.config, config_file.parent)
            added.append(mod_name)
            placeholders_needed.update(module_cfg.placeholders_used)

        if errors:
            return EditResult(
                success=False,
                config_path=config_path,
                added_modules=added,
                skipped_modules=skipped,
                errors=errors,
                warnings=warnings,
            )

        self._write(config_file, config)
        logger.info(
            f"add_module: wrote {len(added)} new module(s) to {config_path}, "
            f"skipped {len(skipped)} already-present"
        )

        return EditResult(
            success=True,
            config_path=config_path,
            diff={"added": added, "skipped": skipped, "domain": domain},
            added_modules=added,
            skipped_modules=skipped,
            placeholders_needed=sorted(placeholders_needed),
            warnings=warnings,
        )

    def remove_module(self, config_path: str, module: str) -> EditResult:
        """
        Remove a module from an mdaa.yaml.

        Refuses to remove if other modules in the config depend on it
        (would leave dangling references). Reports the blockers.
        """
        full_name = self._canonicalize(module)
        if not full_name:
            return EditResult(
                success=False,
                config_path=config_path,
                errors=[f"Module '{module}' not found in index."],
            )

        config_file = Path(config_path)
        if not config_file.exists():
            return EditResult(
                success=False,
                config_path=config_path,
                errors=[f"Config file not found: {config_path}"],
            )

        with open(config_file) as f:
            config = self._yaml.load(f) or {}

        existing = self._list_existing_modules(config)
        if full_name not in existing:
            return EditResult(
                success=False,
                config_path=config_path,
                errors=[f"Module '{full_name}' is not present in the config."],
            )

        dependents: list[str] = []
        for present in existing:
            if present == full_name:
                continue
            module_meta = self.module_index.get_module(present)
            if module_meta and full_name in module_meta.dependencies:
                dependents.append(present)

        if dependents:
            return EditResult(
                success=False,
                config_path=config_path,
                errors=[
                    f"Cannot remove '{full_name}': depended on by {', '.join(dependents)}. "
                    "Remove those first or keep this module."
                ],
            )

        self._delete_module(config, full_name)
        self._write(config_file, config)
        logger.info(f"remove_module: removed {full_name} from {config_path}")

        return EditResult(
            success=True,
            config_path=config_path,
            diff={"removed": [full_name]},
            removed_modules=[full_name],
        )

    def check_completeness(self, config_path: str) -> CompletenessReport:
        """
        Inspect an mdaa.yaml (and its referenced module_configs) for:
        - Unknown modules (not in the index)
        - Missing required fields per module schema
        - Unresolved placeholders (${VAR} or <var>) across all referenced files
        """
        config_file = Path(config_path)
        if not config_file.exists():
            return CompletenessReport(
                config_path=config_path,
                is_complete=False,
                warnings=[f"Config file not found: {config_path}"],
            )

        with open(config_file) as f:
            main_text = f.read()
        config = yaml.safe_load(main_text) or {}

        modules = self._list_existing_modules(config)

        unknown: list[str] = []
        missing_required: dict[str, list[str]] = {}

        for mod_name in modules:
            if not self.module_index.get_module(mod_name):
                unknown.append(mod_name)
                continue

            schema = self.schema_manager.get_schema(mod_name)
            if not schema or not schema.required_fields:
                continue

            module_cfg = self._extract_module_config(config, mod_name, config_file.parent)
            missing = [f for f in schema.required_fields if f not in (module_cfg or {})]
            if missing:
                missing_required[mod_name] = missing

        placeholders: set[str] = set()
        placeholders.update(
            p.original_text for p in self.placeholder_detector.detect_in_content(main_text)
        )
        for referenced in self._iter_referenced_files(config, config_file.parent):
            try:
                text = referenced.read_text()
            except OSError as e:
                logger.debug(f"Could not read {referenced}: {e}")
                continue
            placeholders.update(
                p.original_text for p in self.placeholder_detector.detect_in_content(text)
            )

        is_complete = not (unknown or missing_required or placeholders)
        return CompletenessReport(
            config_path=config_path,
            is_complete=is_complete,
            missing_required_fields=missing_required,
            unresolved_placeholders=sorted(placeholders),
            unknown_modules=unknown,
        )

    def _canonicalize(self, module: str) -> str | None:
        candidate = module if module.startswith("@aws-mdaa/") else f"@aws-mdaa/{module}"
        if self.module_index.get_module(candidate):
            return candidate
        return None

    def _list_existing_modules(self, config: dict[str, Any]) -> list[str]:
        found: list[str] = []
        if "modules" in config and isinstance(config["modules"], dict):
            for entry in config["modules"].values():
                path = entry.get("module_path") if isinstance(entry, dict) else None
                if path:
                    found.append(path)
        domains = config.get("domains") or {}
        if isinstance(domains, dict):
            for domain in domains.values():
                envs = (domain or {}).get("environments") or {}
                for env in envs.values():
                    for entry in (env or {}).get("modules", {}).values():
                        path = entry.get("module_path") if isinstance(entry, dict) else None
                        if path:
                            found.append(path)
        return found

    def _pick_domain_for(self, config: dict[str, Any], module_name: str) -> str:
        """Return the domain name to insert into. Prefers existing 'shared', else first."""
        domains = config.get("domains") or {}
        if isinstance(domains, dict) and domains:
            if "shared" in domains:
                return "shared"
            return next(iter(domains.keys()))
        return ""

    def _insert_module(
        self,
        config: dict[str, Any],
        domain: str,
        module_name: str,
        module_cfg: dict[str, Any],
        config_dir: Path,
    ) -> None:
        short = module_name.replace("@aws-mdaa/", "")
        entry: dict[str, Any] = {"module_path": module_name}
        if module_cfg:
            # Secure AI Foundations reads per-module config from files referenced by the
            # `module_configs` list (see infra/mdaa.yaml). Write the generated
            # config to a sibling file and reference it, rather than inlining
            # under a non-standard key the framework ignores.
            rel_path = self._write_module_config_file(config_dir, short, module_cfg)
            entry["module_configs"] = [rel_path]

        if domain and "domains" in config:
            env_key = next(iter(config["domains"][domain]["environments"].keys()))
            config["domains"][domain]["environments"][env_key]["modules"][short] = entry
            return

        config.setdefault("modules", {})
        config["modules"][short] = entry

    def _write_module_config_file(
        self, config_dir: Path, short: str, module_cfg: dict[str, Any]
    ) -> str:
        """Write a module's config to ``<config_dir>/module_configs/<short>.yaml``.

        Returns the path to reference from the main mdaa.yaml, relative to the
        config directory (e.g. ``./module_configs/athena-workgroup.yaml``).
        """
        module_dir = config_dir / "module_configs"
        module_dir.mkdir(parents=True, exist_ok=True)
        out_path = module_dir / f"{short}.yaml"
        with open(out_path, "w", encoding="utf-8") as f:
            yaml.dump(module_cfg, f, default_flow_style=False, sort_keys=False, allow_unicode=True)
        return f"./module_configs/{short}.yaml"

    def _delete_module(self, config: dict[str, Any], module_name: str) -> None:
        if "modules" in config and isinstance(config["modules"], dict):
            to_drop = [
                k
                for k, v in config["modules"].items()
                if isinstance(v, dict) and v.get("module_path") == module_name
            ]
            for k in to_drop:
                del config["modules"][k]

        domains = config.get("domains") or {}
        for domain in domains.values():
            envs = (domain or {}).get("environments") or {}
            for env in envs.values():
                mods = (env or {}).get("modules", {})
                to_drop = [
                    k
                    for k, v in mods.items()
                    if isinstance(v, dict) and v.get("module_path") == module_name
                ]
                for k in to_drop:
                    del mods[k]

    def _extract_module_config(
        self, config: dict[str, Any], module_name: str, config_dir: Path
    ) -> dict[str, Any] | None:
        """
        Pull the merged module config: inline values + contents of any
        module_configs files referenced from the mdaa.yaml.
        """
        entries = self._find_module_entries(config, module_name)
        if not entries:
            return None

        # module_configs references are untrusted; contain them to
        # config_dir (reject absolute paths, traversal and escaping symlinks).
        base = config_dir.resolve()
        merged: dict[str, Any] = {}
        for entry in entries:
            inline = entry.get("module_configs_inline") or {}
            if isinstance(inline, dict):
                merged.update(inline)
            for ref in entry.get("module_configs") or []:
                ref_path = (config_dir / ref).resolve()
                if not ref_path.is_relative_to(base):
                    logger.warning(
                        f"Ignoring module_configs reference outside config dir: {ref_path}"
                    )
                    continue
                if not ref_path.exists():
                    continue
                try:
                    loaded = yaml.safe_load(ref_path.read_text()) or {}
                except yaml.YAMLError:
                    continue
                if isinstance(loaded, dict):
                    merged.update(loaded)
        return merged

    def _find_module_entries(
        self, config: dict[str, Any], module_name: str
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if isinstance(config.get("modules"), dict):
            for v in config["modules"].values():
                if isinstance(v, dict) and v.get("module_path") == module_name:
                    out.append(v)
        for domain in (config.get("domains") or {}).values():
            for env in ((domain or {}).get("environments") or {}).values():
                for v in ((env or {}).get("modules") or {}).values():
                    if isinstance(v, dict) and v.get("module_path") == module_name:
                        out.append(v)
        return out

    def _iter_referenced_files(self, config: dict[str, Any], config_dir: Path):
        def _walk(node):
            if isinstance(node, dict):
                for k, v in node.items():
                    if k == "module_configs" and isinstance(v, list):
                        for ref in v:
                            if isinstance(ref, str):
                                yield (config_dir / ref).resolve()
                    else:
                        yield from _walk(v)
            elif isinstance(node, list):
                for item in node:
                    yield from _walk(item)

        # A module_configs entry is untrusted (caller-influenced YAML),
        # so contain every reference to config_dir -- an absolute path or a
        # '../../..' traversal must not read files outside the config's own
        # directory (CWE-22).
        base = config_dir.resolve()
        for path in _walk(config):
            if not path.is_relative_to(base):
                logger.warning(f"Ignoring module_configs reference outside config dir: {path}")
                continue
            if path.exists():
                yield path

    def _write(self, config_file: Path, config: dict[str, Any]) -> None:
        # Round-trip dump: preserves comments, key order, and formatting carried
        # on the object loaded by self._yaml.load (see __init__). Newly inserted
        # plain dicts (module entries) are emitted as standard YAML blocks.
        with open(config_file, "w", encoding="utf-8") as f:
            self._yaml.dump(config, f)
