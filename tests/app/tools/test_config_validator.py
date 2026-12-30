# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Tests for app.tools.config_validator's honest valid/deployable verdict.

A missing repo_location, or a repo_location that cannot resolve a schema for
any referenced module, must never yield ``deployable=True`` — no module was
actually schema-checked, so there is nothing backing that claim.
"""

import pytest

from app.tools.config_validator import validate_config

_VALID_YAML = """\
organization: test-org
environment: dev
modules:
  unknown-module:
    module_path: "@aws-mdaa/does-not-exist"
    module_config_data:
      foo: bar
"""


@pytest.mark.asyncio
async def test_no_repo_location_is_not_reported_deployable(tmp_path, monkeypatch):
    """Structure-only validation (no repo_location) may still say valid, but
    must never claim deployable — nothing was schema-checked."""
    monkeypatch.setenv("MDAA_ALLOWED_CONFIG_DIRS", str(tmp_path))
    config_file = tmp_path / "mdaa.yaml"
    config_file.write_text(_VALID_YAML)

    result = await validate_config(str(config_file), repo_location="")

    assert result["deployable"] is False
    assert result["any_module_schema_checked"] is False
    assert not (result["valid"] and result["deployable"])


@pytest.mark.asyncio
async def test_bogus_repo_location_unknown_module_is_not_deployable(tmp_path, monkeypatch):
    """A non-empty but bogus repo_location, with a module whose schema cannot
    be resolved, must also fail closed rather than reporting deployable."""
    monkeypatch.setenv("MDAA_ALLOWED_CONFIG_DIRS", str(tmp_path))
    config_file = tmp_path / "mdaa.yaml"
    config_file.write_text(_VALID_YAML)
    bogus_repo = tmp_path / "does-not-exist-repo"

    result = await validate_config(str(config_file), repo_location=str(bogus_repo))

    assert result["any_module_schema_checked"] is False
    assert not (result["valid"] and result["deployable"])


@pytest.mark.asyncio
async def test_real_module_with_schema_can_be_deployable(tmp_path, monkeypatch):
    """Sanity check: when a module's schema genuinely resolves and validates,
    the fix doesn't block legitimate deployable configs. Disables the synth
    gold-check (irrelevant to this schema-level fix, and this toy fixture
    config is not a complete Secure AI Foundations config `npx @aws-mdaa/cli synth` would accept)."""
    monkeypatch.setenv("MDAA_ALLOWED_CONFIG_DIRS", str(tmp_path))
    monkeypatch.setattr("app.tools.config_validator._synth_toolchain_available", lambda: False)
    repo = tmp_path / "repo"
    schema_dir = repo / "schemas" / "@aws-mdaa"
    schema_dir.mkdir(parents=True)
    (schema_dir / "my-module.json").write_text('{"type": "object"}')

    config_file = tmp_path / "mdaa.yaml"
    config_file.write_text(
        """\
organization: test-org
environment: dev
modules:
  my-module:
    module_path: "@aws-mdaa/my-module"
    module_config_data:
      foo: bar
"""
    )

    result = await validate_config(str(config_file), repo_location=str(repo))

    assert result["any_module_schema_checked"] is True
    assert result["errors"] == []
    assert result["deployable"] is True
