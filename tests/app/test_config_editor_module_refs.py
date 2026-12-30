# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""
Tests that ConfigEditor only loads module_configs references inside the config directory.
"""

import os
from pathlib import Path
from unittest import mock

import pytest
import yaml

from app.engines.config_editor import ConfigEditor

MODULE = "@aws-mdaa/test-module"


def _editor():
    """Build a ConfigEditor without its heavy __init__ dependencies."""
    return ConfigEditor.__new__(ConfigEditor)


def _layout(tmp_path):
    """Create <tmp>/cfg (config dir) and <tmp>/outside/secret.yaml (out-of-tree file)."""
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "secret.yaml"
    secret.write_text(yaml.safe_dump({"secret_key": "leaked"}))  # pragma: allowlist secret
    return cfg, secret


def _config(refs, inline=None):
    entry = {"module_path": MODULE, "module_configs": refs}
    if inline is not None:
        entry["module_configs_inline"] = inline
    return {"modules": {"test-module": entry}}


def test_traversal_ref_not_read(tmp_path):
    """A '../' traversal reference must not be loaded into the merged config."""
    cfg, _ = _layout(tmp_path)
    merged = _editor()._extract_module_config(_config(["../outside/secret.yaml"]), MODULE, cfg)
    assert merged == {}
    assert "secret_key" not in merged


def test_absolute_ref_not_read(tmp_path):
    """An absolute reference (which makes pathlib discard the base) must be rejected."""
    cfg, secret = _layout(tmp_path)
    merged = _editor()._extract_module_config(_config([str(secret.resolve())]), MODULE, cfg)
    assert "secret_key" not in merged


def test_escaping_symlink_not_followed(tmp_path):
    """A symlink inside config_dir pointing outside must not be followed."""
    cfg, secret = _layout(tmp_path)
    link = cfg / "link.yaml"
    try:
        os.symlink(secret, link)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not supported on this platform")
    merged = _editor()._extract_module_config(_config(["./link.yaml"]), MODULE, cfg)
    assert "secret_key" not in merged


def test_sibling_prefix_dir_rejected(tmp_path):
    """A sibling dir sharing the config dir's name prefix (cfg vs cfg_evil) is outside."""
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    evil = tmp_path / "cfg_evil"
    evil.mkdir()
    # pragma: allowlist nextline secret
    (evil / "x.yaml").write_text(yaml.safe_dump({"secret_key": "leaked"}))
    merged = _editor()._extract_module_config(_config(["../cfg_evil/x.yaml"]), MODULE, cfg)
    assert "secret_key" not in merged


def test_outside_file_never_read(tmp_path):
    """read_text must never be invoked on a path outside config_dir."""
    cfg, secret = _layout(tmp_path)
    real_read_text = Path.read_text
    read_paths = []

    def _spy(self, *args, **kwargs):
        read_paths.append(Path(self).resolve())
        return real_read_text(self, *args, **kwargs)

    with mock.patch.object(Path, "read_text", _spy):
        _editor()._extract_module_config(
            _config(["../outside/secret.yaml", str(secret)]), MODULE, cfg
        )
    assert secret.resolve() not in read_paths


def test_legit_ref_and_inline_still_merged(tmp_path):
    """Legitimate in-directory module_configs files and inline values still merge."""
    cfg, _ = _layout(tmp_path)
    (cfg / "module_configs").mkdir()
    (cfg / "module_configs" / "test-module.yaml").write_text(
        yaml.safe_dump({"bucket": "b1", "role": "r1"})
    )
    merged = _editor()._extract_module_config(
        _config(["./module_configs/test-module.yaml"], inline={"inline_k": 1}), MODULE, cfg
    )
    assert merged == {"inline_k": 1, "bucket": "b1", "role": "r1"}


def test_internal_dotdot_staying_inside_allowed(tmp_path):
    """A '..' that still resolves inside config_dir is permitted."""
    cfg, _ = _layout(tmp_path)
    (cfg / "sub").mkdir()
    (cfg / "module_configs").mkdir()
    (cfg / "module_configs" / "m.yaml").write_text(yaml.safe_dump({"ok": True}))
    merged = _editor()._extract_module_config(
        _config(["sub/../module_configs/m.yaml"]), MODULE, cfg
    )
    assert merged == {"ok": True}


def test_mixed_refs_only_contained_loaded(tmp_path):
    """With malicious and legitimate refs mixed, only the contained ones are loaded."""
    cfg, secret = _layout(tmp_path)
    (cfg / "good.yaml").write_text(yaml.safe_dump({"good": 1}))
    merged = _editor()._extract_module_config(
        _config(["../outside/secret.yaml", "good.yaml", str(secret)]), MODULE, cfg
    )
    assert merged == {"good": 1}


def test_empty_and_missing_refs(tmp_path):
    """Empty / absent module_configs and nonexistent in-dir files yield an empty merge."""
    cfg, _ = _layout(tmp_path)
    editor = _editor()
    assert editor._extract_module_config(_config([]), MODULE, cfg) == {}
    assert editor._extract_module_config(_config(None), MODULE, cfg) == {}
    assert editor._extract_module_config(_config(["does_not_exist.yaml"]), MODULE, cfg) == {}


def test_unknown_module_returns_none(tmp_path):
    """No matching module entry returns None."""
    cfg, _ = _layout(tmp_path)
    assert _editor()._extract_module_config({"modules": {}}, MODULE, cfg) is None


def test_check_completeness_ignores_outside_ref(tmp_path):
    """check_completeness must not satisfy required fields from an out-of-tree file."""
    cfg, secret = _layout(tmp_path)
    main = cfg / "mdaa.yaml"
    main.write_text(yaml.safe_dump(_config(["../outside/secret.yaml", str(secret)])))
    editor = _editor()
    editor.module_index = mock.MagicMock()
    editor.module_index.get_module.return_value = object()
    editor.schema_manager = mock.MagicMock()
    editor.schema_manager.get_schema.return_value = mock.MagicMock(required_fields=["secret_key"])
    editor.placeholder_detector = mock.MagicMock()
    editor.placeholder_detector.detect_in_content.return_value = []

    report = editor.check_completeness(str(main))
    assert report.missing_required_fields == {MODULE: ["secret_key"]}
    assert report.is_complete is False
