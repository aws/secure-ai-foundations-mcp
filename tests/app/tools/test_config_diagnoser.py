# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Tests for app.tools.config_diagnoser error classification and safe config reading."""

import pytest

import app.tools.config_diagnoser as diagnoser
from app.tools.config_diagnoser import _parse_errors, diagnose_config


# --------------------------------------------------------------------------- #
# "required property" errors classify as missing_required_field
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("message", "expected_field"),
    [
        # MDAA-CLI phrasing
        ("Error: config missing required property 'roles'", "roles"),
        # jsonschema phrasing (contains "required" but neither "missing"/"must have")
        ("'organization' is a required property", "organization"),
    ],
)
def test_required_property_classified_with_field(message, expected_field):
    findings = _parse_errors(message, {})
    assert findings, "expected at least one finding"
    finding = findings[0]
    assert finding["category"] == "missing_required_field"
    assert finding["field"] == expected_field


# --------------------------------------------------------------------------- #
# Non-UTF-8 config is handled gracefully (no uncaught exception)
# --------------------------------------------------------------------------- #
def test_diagnose_config_handles_non_utf8_config(tmp_path, monkeypatch):
    config_file = tmp_path / "mdaa.yaml"
    # Write a non-UTF-8 byte (0xff is invalid as UTF-8).
    config_file.write_bytes(b"organization: \xff\ndomains: {}\n")
    # Allowlist the tmp config location so path-containment permits it.
    monkeypatch.setenv("MDAA_ALLOWED_CONFIG_DIRS", str(tmp_path))

    # Force the synth path: toolchain "available" and synth "fails" so the code
    # proceeds to read the config for classification context.
    monkeypatch.setattr(diagnoser, "_synth_toolchain_available", lambda: True)
    monkeypatch.setattr(
        diagnoser,
        "_run_synth",
        lambda config_file, timeout: {
            "passed": False,
            "exit_code": 1,
            "output": "Error: something failed",
        },
    )

    # Must not raise despite the undecodable byte.
    result = diagnose_config(config_path=str(config_file))
    assert result["status"] == "success"
    assert result["passed"] is False
    assert "findings" in result
