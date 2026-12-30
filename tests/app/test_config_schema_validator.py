# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Tests for the in-process JSON Schema config validator
(``app/validation/config_schema_validator.py``).

Cases a/b/c use tiny inline schemas + configs written to a temporary fake repo.
Case (d) and the functional check use the REAL Secure AI Foundations repo's ``datalake`` schema
and ``basic_datalake`` starter kit when available.
"""

import json
import os
from pathlib import Path

import pytest
import yaml

from app.validation.config_schema_validator import (
    SEVERITY_PENDING,
    SEVERITY_VIOLATION,
    ConfigValidationReport,
    SchemaFinding,
    validate_config_file,
)

# Real Secure AI Foundations repo (verified ground truth per task background).
# Set MDAA_REPO_LOCATION to a local aws/secure-ai-foundations checkout to run real-repo tests.
REAL_REPO = Path(os.environ.get("MDAA_REPO_LOCATION") or "/nonexistent")
REAL_DATALAKE_KIT = REAL_REPO / "starter_kits" / "basic_datalake"

_TINY_SCHEMA = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "additionalProperties": False,
    "required": ["name", "count"],
    "properties": {
        "name": {"type": "string"},
        "count": {"type": "integer"},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
}


def _make_fake_repo(tmp_path: Path, module_short: str, schema: dict) -> Path:
    """Create a minimal repo with schemas/@aws-mdaa/<short>.json."""
    schema_dir = tmp_path / "repo" / "schemas" / "@aws-mdaa"
    schema_dir.mkdir(parents=True, exist_ok=True)
    (schema_dir / f"{module_short}.json").write_text(json.dumps(schema), encoding="utf-8")
    return tmp_path / "repo"


def _make_config(tmp_path: Path, module_short: str, module_config: dict) -> Path:
    """Write a main mdaa.yaml + a referenced module config file, return mdaa.yaml path."""
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / f"{module_short}.yaml").write_text(yaml.safe_dump(module_config), encoding="utf-8")
    main = {
        "organization": "acme",
        "domains": {
            "shared": {
                "environments": {
                    "dev": {
                        "account": "default",
                        "modules": {
                            module_short: {
                                "module_path": f"@aws-mdaa/{module_short}",
                                "module_configs": [f"./{module_short}.yaml"],
                            }
                        },
                    }
                }
            }
        },
    }
    main_path = cfg_dir / "mdaa.yaml"
    main_path.write_text(yaml.safe_dump(main), encoding="utf-8")
    return main_path


# --------------------------------------------------------------------------- #
# (a) valid concrete config passes
# --------------------------------------------------------------------------- #
def test_valid_concrete_config_passes(tmp_path):
    repo = _make_fake_repo(tmp_path, "testmod", _TINY_SCHEMA)
    main = _make_config(tmp_path, "testmod", {"name": "hello", "count": 5, "tags": ["a", "b"]})

    report = validate_config_file(main, repo)

    assert isinstance(report, ConfigValidationReport)
    assert report.error is None
    assert report.violations == []
    assert report.pending == []
    assert report.is_valid
    assert len(report.modules) == 1
    assert report.modules[0].schema_path is not None


# --------------------------------------------------------------------------- #
# (b) wrong-typed concrete value is caught
# --------------------------------------------------------------------------- #
def test_wrong_typed_concrete_value_is_caught(tmp_path):
    repo = _make_fake_repo(tmp_path, "testmod", _TINY_SCHEMA)
    main = _make_config(tmp_path, "testmod", {"name": "hello", "count": "not-an-int"})

    report = validate_config_file(main, repo)

    assert not report.is_valid
    assert len(report.violations) == 1
    finding = report.violations[0]
    assert finding.severity == SEVERITY_VIOLATION
    assert finding.field_path == "count"
    assert "not" in finding.message.lower() or "integer" in finding.message.lower()
    assert report.pending == []


# --------------------------------------------------------------------------- #
# (c) unknown property under additionalProperties:false is caught
# --------------------------------------------------------------------------- #
def test_unknown_property_is_caught(tmp_path):
    repo = _make_fake_repo(tmp_path, "testmod", _TINY_SCHEMA)
    main = _make_config(tmp_path, "testmod", {"name": "hello", "count": 5, "surprise": "boo"})

    report = validate_config_file(main, repo)

    assert not report.is_valid
    assert len(report.violations) == 1
    assert "surprise" in report.violations[0].message
    assert report.pending == []


# --------------------------------------------------------------------------- #
# (d.i) placeholder-heavy config against the tiny schema: pending, no violations
# --------------------------------------------------------------------------- #
def test_placeholders_yield_pending_not_violations(tmp_path):
    repo = _make_fake_repo(tmp_path, "testmod", _TINY_SCHEMA)
    # name is a placeholder, count is an angle-bracket placeholder (would be a
    # type error if not neutralized), tags is an empty sentinel.
    main = _make_config(
        tmp_path,
        "testmod",
        {"name": "${ORG_NAME}", "count": "<COUNT>", "tags": []},
    )

    report = validate_config_file(main, repo)

    assert report.violations == [], f"unexpected violations: {report.violations}"
    assert report.is_valid
    # name, count, tags all pending.
    pending_paths = {f.field_path for f in report.pending}
    assert {"name", "count", "tags"} <= pending_paths
    assert all(f.severity == SEVERITY_PENDING for f in report.pending)


# --------------------------------------------------------------------------- #
# (d.ii) placeholder-heavy config against the REAL datalake schema
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(
    not (REAL_REPO / "schemas" / "@aws-mdaa" / "datalake.json").exists(),
    reason="real Secure AI Foundations repo not available",
)
def test_real_datalake_all_placeholders_no_false_violations(tmp_path):
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    # datalake requires roles, accessPolicies, buckets — supply them as empty
    # sentinels / placeholders (pending), which must NOT be flagged as missing.
    (cfg_dir / "datalake.yaml").write_text(
        yaml.safe_dump(
            {
                "roles": {"DataAdminRole": [{"id": "${ADMIN_ROLE_ID}"}]},
                "accessPolicies": {},
                "buckets": {},
            }
        ),
        encoding="utf-8",
    )
    main = {
        "organization": "acme",
        "domains": {
            "shared": {
                "environments": {
                    "dev": {
                        "modules": {
                            "datalake": {
                                "module_path": "@aws-mdaa/datalake",
                                "module_configs": ["./datalake.yaml"],
                            }
                        }
                    }
                }
            }
        },
    }
    main_path = cfg_dir / "mdaa.yaml"
    main_path.write_text(yaml.safe_dump(main), encoding="utf-8")

    report = validate_config_file(main_path, REAL_REPO)

    assert report.violations == [], f"unexpected violations: {report.violations}"
    assert report.is_valid
    assert len(report.pending) >= 3  # roles.<..>.id, accessPolicies, buckets


# --------------------------------------------------------------------------- #
# Functional: real basic_datalake kit — a concrete valid module + an
# intentionally broken one; validator distinguishes violation vs pending.
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(
    not (REAL_DATALAKE_KIT / "datalake" / "datalake.yaml").exists(),
    reason="real basic_datalake starter kit not available",
)
def test_real_datalake_kit_distinguishes_violation_and_pending(tmp_path):
    cfg_dir = tmp_path / "config"
    (cfg_dir / "datalake").mkdir(parents=True)

    # 1. Concrete, valid config copied verbatim from the real starter kit.
    good_src = (REAL_DATALAKE_KIT / "datalake" / "datalake.yaml").read_text(encoding="utf-8")
    (cfg_dir / "datalake" / "datalake.yaml").write_text(good_src, encoding="utf-8")

    # 2. A second datalake config that mixes a placeholder (pending) with a real
    #    structural error (unknown top-level property under additionalProperties:false).
    broken = yaml.safe_load(good_src)
    broken["roles"]["DataAdminRole"] = [{"id": "${ADMIN_ROLE_ID}"}]  # pending placeholder
    broken["totally_unknown_field"] = "oops"  # genuine violation
    (cfg_dir / "datalake" / "broken.yaml").write_text(yaml.safe_dump(broken), encoding="utf-8")

    main = {
        "organization": "acme",
        "domains": {
            "shared": {
                "environments": {
                    "dev": {
                        "modules": {
                            "datalake-good": {
                                "module_path": "@aws-mdaa/datalake",
                                "module_configs": ["./datalake/datalake.yaml"],
                            },
                            "datalake-broken": {
                                "module_path": "@aws-mdaa/datalake",
                                "module_configs": ["./datalake/broken.yaml"],
                            },
                        }
                    }
                }
            }
        },
    }
    main_path = cfg_dir / "mdaa.yaml"
    main_path.write_text(yaml.safe_dump(main), encoding="utf-8")

    report = validate_config_file(main_path, REAL_REPO)

    by_module = {m.module: m for m in report.modules}
    good = by_module["datalake-good"]
    bad = by_module["datalake-broken"]

    # The verbatim kit config is clean.
    assert good.is_valid, f"kit config unexpectedly failed: {good.violations}"
    assert good.violations == []

    # The broken one: exactly the unknown field is a violation; the placeholder
    # is pending, not a violation.
    assert not bad.is_valid
    assert any("totally_unknown_field" in v.message for v in bad.violations)
    assert any(f.severity == SEVERITY_PENDING for f in bad.pending)
    assert not any("ADMIN_ROLE_ID" in v.message for v in bad.violations)


# --------------------------------------------------------------------------- #
# Robustness: graceful handling of bad input
# --------------------------------------------------------------------------- #
def test_missing_config_file_reports_error(tmp_path):
    report = validate_config_file(tmp_path / "nope.yaml", tmp_path)
    assert report.error is not None
    assert not report.is_valid


def test_bad_yaml_reports_error(tmp_path):
    bad = tmp_path / "mdaa.yaml"
    bad.write_text("key: [unclosed\n", encoding="utf-8")
    report = validate_config_file(bad, tmp_path)
    assert report.error is not None


def test_module_without_schema_records_info(tmp_path):
    repo = tmp_path / "repo"
    (repo / "schemas" / "@aws-mdaa").mkdir(parents=True)
    main = _make_config(tmp_path, "no-such-module", {"anything": 1})
    report = validate_config_file(main, repo)
    assert report.violations == []
    assert any("No schema available" in f.message for f in report.info)


def test_missing_referenced_config_file_is_violation(tmp_path):
    repo = _make_fake_repo(tmp_path, "testmod", _TINY_SCHEMA)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    main = {
        "domains": {
            "shared": {
                "environments": {
                    "dev": {
                        "modules": {
                            "testmod": {
                                "module_path": "@aws-mdaa/testmod",
                                "module_configs": ["./missing.yaml"],
                            }
                        }
                    }
                }
            }
        }
    }
    main_path = cfg_dir / "mdaa.yaml"
    main_path.write_text(yaml.safe_dump(main), encoding="utf-8")
    report = validate_config_file(main_path, repo)
    assert not report.is_valid
    assert any("not found" in v.message.lower() for v in report.violations)


def test_finding_to_dict_roundtrip():
    f = SchemaFinding("m", "@aws-mdaa/m", "a.b", "msg", SEVERITY_VIOLATION)
    d = f.to_dict()
    assert d["module"] == "m"
    assert d["field_path"] == "a.b"
    assert d["severity"] == SEVERITY_VIOLATION
