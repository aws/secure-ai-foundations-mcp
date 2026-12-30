# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Tests for ConfigEditor path containment.
"""

from unittest.mock import Mock

from app.engines.config_editor import ConfigEditor


def _editor() -> ConfigEditor:
    return ConfigEditor(module_index=Mock(), schema_manager=Mock())


def test_iter_referenced_files_yields_in_bounds_reference(tmp_path):
    """A module_configs reference that stays inside the config directory is
    yielded normally."""
    config_dir = tmp_path / "generated_config" / "my-config"
    config_dir.mkdir(parents=True)
    in_bounds = config_dir / "athena-workgroup.yaml"
    in_bounds.write_text("workgroupName: test\n")

    config = {"modules": {"athena-workgroup": {"module_configs": ["athena-workgroup.yaml"]}}}

    editor = _editor()
    referenced = list(editor._iter_referenced_files(config, config_dir))
    assert referenced == [in_bounds.resolve()]


def test_iter_referenced_files_rejects_traversal_outside_config_dir(tmp_path):
    """A '../../..' module_configs reference escaping the config directory
    must be ignored, not yielded (CWE-22)."""
    config_dir = tmp_path / "generated_config" / "my-config"
    config_dir.mkdir(parents=True)

    secret = tmp_path / "secret.yaml"
    secret.write_text("password: super-secret\n")

    config = {"modules": {"evil": {"module_configs": ["../../secret.yaml"]}}}

    editor = _editor()
    referenced = list(editor._iter_referenced_files(config, config_dir))
    assert referenced == []


def test_iter_referenced_files_rejects_absolute_path_outside_config_dir(tmp_path):
    """An absolute-path module_configs reference outside the config directory
    must be ignored."""
    config_dir = tmp_path / "generated_config" / "my-config"
    config_dir.mkdir(parents=True)

    secret = tmp_path / "secret.yaml"
    secret.write_text("password: super-secret\n")

    config = {"modules": {"evil": {"module_configs": [str(secret)]}}}

    editor = _editor()
    referenced = list(editor._iter_referenced_files(config, config_dir))
    assert referenced == []
