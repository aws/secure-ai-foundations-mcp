# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Path-traversal containment tests.

Untrusted, model/client-controlled ``config_path`` inputs reach the filesystem
(and the ``npx @aws-mdaa/cli synth`` subprocess) in the diagnose/validate/edit
tools. ``resolve_within_base`` is the shared guard; these tests lock its behavior
and confirm the diagnose tool rejects an out-of-base path before opening it.
"""

import os

import pytest

from app.tools.config_diagnoser import diagnose_config
from app.utils.utils import resolve_within_base


class TestResolveWithinBase:
    def test_path_inside_base_is_allowed(self, tmp_path):
        base = tmp_path / "out"
        base.mkdir()
        target = base / "mdaa.yaml"
        target.write_text("x")
        resolved = resolve_within_base(str(target), [str(base)])
        assert resolved == target.resolve()

    def test_dotdot_traversal_rejected(self, tmp_path):
        base = tmp_path / "out"
        base.mkdir()
        escape = str(base / ".." / ".." / "etc" / "passwd")
        with pytest.raises(ValueError):
            resolve_within_base(escape, [str(base)])

    def test_absolute_outside_path_rejected(self, tmp_path):
        base = tmp_path / "out"
        base.mkdir()
        with pytest.raises(ValueError):
            resolve_within_base("/etc/passwd", [str(base)])

    def test_symlink_escape_rejected(self, tmp_path):
        base = tmp_path / "out"
        base.mkdir()
        secret = tmp_path / "secret.yaml"
        secret.write_text("secret")
        link = base / "link.yaml"
        link.symlink_to(secret)  # symlink lives inside base but points outside
        with pytest.raises(ValueError):
            resolve_within_base(str(link), [str(base)])


class TestDiagnoseConfigContainment:
    def test_out_of_base_config_path_rejected(self, tmp_path, monkeypatch):
        """diagnose_config must refuse an out-of-allowlist path before reading it."""
        allowed = tmp_path / "out"
        allowed.mkdir()
        monkeypatch.setenv("MDAA_OUTPUT_DIR", str(allowed))
        monkeypatch.delenv("MDAA_ALLOWED_CONFIG_DIRS", raising=False)

        outside = tmp_path / "elsewhere" / "evil.yaml"
        outside.parent.mkdir()
        outside.write_text("modules: {}")

        result = diagnose_config(config_path=str(outside))
        assert result["status"] == "error"
        assert "not permitted" in result["message"]

    def test_traversal_config_path_rejected(self, tmp_path, monkeypatch):
        allowed = tmp_path / "out"
        allowed.mkdir()
        monkeypatch.setenv("MDAA_OUTPUT_DIR", str(allowed))
        monkeypatch.delenv("MDAA_ALLOWED_CONFIG_DIRS", raising=False)

        traversal = os.path.join(str(allowed), "..", "..", "etc", "passwd")
        result = diagnose_config(config_path=traversal)
        assert result["status"] == "error"
        assert "not permitted" in result["message"]
